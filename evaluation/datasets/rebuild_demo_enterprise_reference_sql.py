"""从评测期望 IR 走 Planning + SQL 编译器，重写 demo_enterprise_suite 的 reference_sql。

仅处理 ``expected.strategy == "single_sql"`` 的用例；``multi_step`` 仍保留原字段（需单独方案）。
依赖 ``demo_enterprise_analytics.sqlite`` 与 ``demo-enterprise-analytics.json`` 与套件一致。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
for candidate in (ROOT_DIR, API_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from app.infrastructure.db.external_database import (  # noqa: E402
    ExternalDatabaseService,  # noqa: E402 - environment setup required before project imports
)
from app.models.db import (  # noqa: E402
    DatasourceModel,  # noqa: E402 - environment setup required before project imports
)
from app.models.enums import (  # noqa: E402
    ExecutionErrorType,  # noqa: E402 - environment setup required before project imports
)
from app.models.query_contracts import (  # noqa: E402
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (  # noqa: E402
    SemanticConfig,
)
from evaluation.datasets.dataset_format import (  # noqa: E402
    load_evaluation_cases,  # noqa: E402 - environment setup required before project imports
)
from evaluation.datasets.enterprise_demo_environment import (  # noqa: E402 - environment setup required before project imports
    ensure_demo_enterprise_sqlite,
    load_demo_enterprise_semantic_config,
)
from evaluation.training.training_export import (  # noqa: E402
    TrainingDatasetExporter,  # noqa: E402 - environment setup required before project imports
)


def _enterprise_datasource(*, name: str) -> DatasourceModel:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=False)
    return DatasourceModel(
        name=name,
        db_type="sqlite",
        database_name=str(sqlite_path),
        options_json={"bootstrap": "demo_enterprise"},
    )


def _materialize_time_range_placeholders(sql: str, request: StructuredQueryRequest) -> str:
    """评测 `_execute_reference_sqlite` 不做参数绑定，需把编译器的时间占位符展开为字面量。"""
    tr = request.time_range
    if not tr or not isinstance(tr.get("start"), str) or not isinstance(tr.get("end"), str):
        return sql
    start, end = tr["start"], tr["end"]
    s = re.sub(r":t_range_start_\w+", f"'{start}'", sql)
    s = re.sub(r":t_range_end_\w+", f"'{end}'", s)
    return s


def _materialize_bind_params(sql: str, bind_params: dict[str, Any] | None) -> str:
    """将执行/修复阶段写入的命名参数展开为字面量（如 repair 扩大后的时间窗口）。"""
    if not bind_params:
        return sql
    s = sql
    for key, val in bind_params.items():
        if not isinstance(key, str):
            continue
        placeholder = f":{key}"
        if placeholder not in s:
            continue
        if isinstance(val, bool):
            s = s.replace(placeholder, "1" if val else "0")
        elif isinstance(val, (int, float)):
            s = s.replace(placeholder, str(val))
        elif isinstance(val, str):
            escaped = val.replace("'", "''")
            s = s.replace(placeholder, f"'{escaped}'")
        else:
            escaped = str(val).replace("'", "''")
            s = s.replace(placeholder, f"'{escaped}'")
    return s


def _collect_step_bind_params(draft: Any) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for step in getattr(draft, "steps", []) or []:
        params = getattr(step, "bind_params", None)
        if isinstance(params, dict):
            merged.update(params)
    return merged


def reference_sql_rebuild_locked(item: dict[str, Any]) -> bool:
    return bool(item.get("reference_sql_locked"))


def rebuild_reference_sql(
    dataset_path: Path,
    *,
    output_path: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    raw_text = dataset_path.read_text(encoding="utf-8").lstrip()
    preserve_object = raw_text.startswith("{")
    meta, cases = load_evaluation_cases(dataset_path)

    primary_ds = _enterprise_datasource(name="rebuild-ref-primary")
    snapshot = ExternalDatabaseService().inspect_schema(primary_ds)
    semantic_dict = load_demo_enterprise_semantic_config()

    def _repair_factory(_runtime: Path) -> DatasourceModel:
        return _enterprise_datasource(name="rebuild-ref-repair")

    exporter = TrainingDatasetExporter(
        schema_snapshot=snapshot,
        base_semantic_config=semantic_dict,
        repair_datasource_factory=_repair_factory,
    )

    stats = {
        "total": len(cases),
        "updated": 0,
        "skipped_multi": 0,
        "failed": 0,
        "execute_not_success": 0,
        "repair_applied": 0,
        "skipped_locked": 0,
    }

    for item in cases:
        if reference_sql_rebuild_locked(item):
            stats["skipped_locked"] += 1
            continue
        expected = item.get("expected") if isinstance(item.get("expected"), dict) else {}
        strategy = expected.get("strategy") or "single_sql"
        if strategy != "single_sql":
            stats["skipped_multi"] += 1
            continue
        question = str(item.get("question", ""))
        try:
            semantic = SemanticConfig.model_validate(exporter._case_semantic_config(item))
            request = exporter._build_target_ir(item, semantic)
            grounded = exporter.planning_service.ground_schema(
                question, request, snapshot, semantic
            )
            plan = exporter.planning_service.build_query_plan(question, request, grounded, semantic)
            draft = exporter.sql_generator_service.generate(
                request,
                plan,
                grounded,
                semantic,
                row_limit=200,
            )
            exec_res = exporter.execution_service.execute(primary_ds, semantic, draft)
            if (
                exec_res.status != "success"
                or exec_res.error_type == ExecutionErrorType.EMPTY_RESULT
            ):
                repaired_draft, repaired_result, attempts = exporter.repair_service.attempt_repair(
                    primary_ds,
                    semantic,
                    request,
                    plan,
                    grounded,
                    draft,
                    exec_res,
                    row_limit=200,
                )
                if repaired_draft and repaired_result and repaired_result.status == "success":
                    draft = repaired_draft
                    exec_res = repaired_result
                    stats["repair_applied"] += 1
            targets = exporter._collect_sql_targets(draft)
            sqls = [t["sql"] for t in targets if isinstance(t.get("sql"), str) and t["sql"].strip()]
            if not sqls:
                stats["failed"] += 1
                continue
            bind_params = _collect_step_bind_params(draft)
            primary_sql = _materialize_bind_params(sqls[0], bind_params)
            if ":t_range_" in primary_sql or re.search(r":\w+", primary_sql):
                primary_sql = _materialize_time_range_placeholders(primary_sql, request)
            item["reference_sql"] = primary_sql
            stats["updated"] += 1
            if exec_res.status != "success":
                stats["execute_not_success"] += 1
        except Exception:
            stats["failed"] += 1

    if not dry_run:
        out_path = output_path or dataset_path
        out_payload: dict[str, Any] | list[Any]
        if preserve_object:
            out_payload = {**meta, "cases": cases}
        else:
            out_payload = cases
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    stats["output_path"] = str(output_path or dataset_path) if not dry_run else None
    stats["dry_run"] = dry_run
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Rebuild reference_sql for demo enterprise evaluation cases."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_suite.json"
        ),
    )
    parser.add_argument("--output", default=None, help="默认覆盖 --dataset 指向的文件。")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写盘。")
    args = parser.parse_args()
    dataset_path = Path(args.dataset)
    output_path = Path(args.output) if args.output else dataset_path
    result = rebuild_reference_sql(
        dataset_path, output_path=output_path, dry_run=bool(args.dry_run)
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
