"""DiagBench 基准运行器：在 demo 企业 SQLite 环境上运行调查智能体并产出成绩报告。

流程：构建确定性 demo 数据库（seed=42）→ 逐场景把 public 视图交给调查智能体
（注入参数与标准答案保持隔离）→ 四维评分 → 汇总落盘
modeling/reports/diagbench-latest.{json,md}。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
for _candidate in (_ROOT, _ROOT / "apps" / "api"):
    if str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))

from tools.data.demo_enterprise.build_demo_enterprise_sqlite import (  # noqa: E402
    build_sqlite_database,
)
from tools.data.demo_enterprise.generate_demo_enterprise_seed import (  # noqa: E402
    generate_seed_bundle,
)

from app.application.investigation import (  # noqa: E402
    InvestigationQueryTool,
    InvestigationRunner,
    default_playbooks,
    select_playbook,
)
from app.domain.investigation.contracts import (  # noqa: E402
    InvestigationBudget,
    InvestigationQuestion,
)
from evaluation.diagbench.scenario_loader import (  # noqa: E402
    DiagBenchScenario,
    load_scenarios,
)
from evaluation.diagbench.scoring import (  # noqa: E402
    DiagBenchScorer,
    ScenarioScore,
    aggregate_scores,
)
from evaluation.diagbench.semantic_scope import build_diagbench_semantic_scope  # noqa: E402

_GENERATED_DIR = _ROOT / "runtime" / "demo_enterprise" / "generated"
_SQLITE_PATH = _GENERATED_DIR / "demo_enterprise_analytics.sqlite"
_SEED_MANIFEST = _GENERATED_DIR / "manifests" / "seed_manifest.json"
_DEFAULT_REPORT_JSON = _ROOT / "modeling" / "reports" / "diagbench-latest.json"
_DEFAULT_REPORT_MD = _ROOT / "modeling" / "reports" / "diagbench-latest.md"


class SqliteInvestigationExecutor:
    """SQLite 执行适配：参数绑定查询，返回行字典列表。"""

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path

    def execute(self, sql: str, bind_params: dict[str, Any]) -> list[dict[str, Any]]:
        connection = sqlite3.connect(str(self._database_path))
        try:
            connection.row_factory = sqlite3.Row
            cursor = connection.execute(sql, bind_params)
            return [dict(row) for row in cursor.fetchall()]
        finally:
            connection.close()


def ensure_demo_sqlite(*, force_rebuild: bool = False) -> Path:
    if force_rebuild or not _SEED_MANIFEST.exists():
        generate_seed_bundle(output_dir=_GENERATED_DIR)
    if force_rebuild or not _SQLITE_PATH.exists():
        build_sqlite_database(output_db=_SQLITE_PATH, force=True)
    return _SQLITE_PATH


def run_scenario(
    scenario: DiagBenchScenario,
    executor: SqliteInvestigationExecutor,
    scorer: DiagBenchScorer,
) -> tuple[ScenarioScore, dict[str, Any]]:
    playbooks = default_playbooks()
    playbook = select_playbook(scenario.public.question, playbooks)
    if playbook is None:
        playbook = playbooks[0]
    query_tool = InvestigationQueryTool(
        executor=executor,
        semantic=build_diagbench_semantic_scope(),
        budget=InvestigationBudget(max_queries=12, max_rows_per_query=500),
    )
    runner = InvestigationRunner(query_tool=query_tool)
    question = InvestigationQuestion(
        text=scenario.public.question,
        analysis_start=scenario.public.analysis_start,
        analysis_end=scenario.public.analysis_end,
    )
    report = runner.run(question, playbook)
    score = scorer.score(report, scenario.ground_truth)
    detail = {
        "scenario_id": scenario.public.scenario_id,
        "difficulty": scenario.public.difficulty,
        "question": scenario.public.question,
        "playbook_id": report.playbook_id,
        "claims": [
            {
                "claim_id": claim.claim_id,
                "statement": claim.statement,
                "evidence_ids": list(claim.evidence_ids),
                "confidence": claim.confidence,
            }
            for claim in report.claims
        ],
        "evidence": [
            {
                "evidence_id": record.evidence_id,
                "description": record.description,
                "finding": record.finding,
                "sql": record.sql,
                "bind_params": record.bind_params,
                "row_count": record.row_count,
                "metrics": record.metrics,
            }
            for record in report.evidence
        ],
        "narrative": report.narrative,
        "gate_violations": list(report.gate_violations),
        "query_count": report.query_count,
        "score": score.as_dict(),
    }
    return score, detail


def run_diagbench(
    *,
    manifest_path: Path | None = None,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    database_path = ensure_demo_sqlite(force_rebuild=force_rebuild)
    executor = SqliteInvestigationExecutor(database_path)
    scorer = DiagBenchScorer()
    scenarios = load_scenarios(manifest_path)
    scores: list[ScenarioScore] = []
    details: list[dict[str, Any]] = []
    for scenario in scenarios:
        score, detail = run_scenario(scenario, executor, scorer)
        scores.append(score)
        details.append(detail)
    payload = {
        "benchmark": "InsightSQL-DiagBench",
        "version": "0.1",
        "system_under_test": "reference_agent(playbook+deterministic_observer)",
        "protocol_note": "被测系统仅接收场景公开视图；注入参数与标准答案只进入评分器。",
        "summary": aggregate_scores(scores),
        "scenarios": details,
    }
    return payload


def render_markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    lines = [
        "# InsightSQL-DiagBench 成绩报告",
        "",
        f"- 被测系统: `{payload['system_under_test']}`",
        f"- 协议: {payload['protocol_note']}",
        "",
        "## 总分",
        "",
        f"- 场景数: `{summary['scenario_count']}`",
        f"- 诊断正确率: `{summary['diagnosis_accuracy']}`",
        f"- 平均证据完备率: `{summary['avg_evidence_completeness']}`",
        f"- 根因幻觉率: `{summary['overall_hallucination_rate']}`",
        f"- 平均查询次数: `{summary['avg_query_count']}`",
        "",
        "## 分场景成绩",
        "",
        "| 场景 | 难度 | 诊断正确 | 证据完备率 | 幻觉率 | 查询次数 |",
        "|---|---|---|---:|---:|---:|",
    ]
    for detail in payload["scenarios"]:
        score = detail["score"]
        lines.append(
            f"| `{detail['scenario_id']}` | {detail['difficulty']} "
            f"| {'✅' if score['diagnosis_correct'] else '❌'} "
            f"| {score['evidence_completeness']} | {score['hallucination_rate']} "
            f"| {score['query_count']} |"
        )
    lines.append("")
    lines.append("## 根因论断与证据链")
    lines.append("")
    for detail in payload["scenarios"]:
        lines.append(f"### `{detail['scenario_id']}`")
        lines.append("")
        lines.append(f"- 问题: {detail['question']}")
        if detail["claims"]:
            for claim in detail["claims"]:
                lines.append(
                    f"- 结论: {claim['statement']}（证据: {', '.join(claim['evidence_ids'])}）"
                )
        else:
            lines.append("- 结论: 无（证据不足时按门禁拒绝输出根因论断）")
        for record in detail["evidence"]:
            lines.append(f"  - 证据 `{record['evidence_id']}`: {record['finding']}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the InsightSQL-DiagBench benchmark.")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--output-json", default=str(_DEFAULT_REPORT_JSON))
    parser.add_argument("--output-md", default=str(_DEFAULT_REPORT_MD))
    parser.add_argument("--force-rebuild", action="store_true")
    args = parser.parse_args()

    payload = run_diagbench(
        manifest_path=Path(args.manifest) if args.manifest else None,
        force_rebuild=args.force_rebuild,
    )
    output_json = Path(args.output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    Path(args.output_md).write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
