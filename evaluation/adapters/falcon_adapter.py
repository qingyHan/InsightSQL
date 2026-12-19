"""Falcon benchmark → InsightSQL evaluation adapter.

Converts Falcon dev.json (Text-to-SQL benchmark, 309 Chinese questions across
16 SQLite databases) into per-database InsightSQL evaluation datasets that can
be consumed by ``evaluation.runners.run.EvaluationRunner``.

Usage::

    cd <repo-root>
    python -m evaluation.adapters.falcon_adapter \\
        --falcon-root datasets/falcon \\
        --output-dir configs/evaluation/falcon \\
        --split dev

Each output JSON has the form::

    {
        "name": "falcon-dev-{db_id}",
        "environment": {
            "datasource": { "db_type": "sqlite", "database_name": "..." },
            "semantic_config": { ... auto-generated ... }
        },
        "cases": [ ... ]
    }
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------
# Column-type heuristics for semantic-layer auto-generation
# ---------------------------------------------------------------------------

_NUMERIC_TYPES = {
    "integer",
    "int",
    "real",
    "float",
    "double",
    "numeric",
    "decimal",
    "bigint",
    "number",
}
_TEXT_TYPES = {"text", "varchar", "char", "string", "nvarchar", "nchar"}
_DATE_PATTERNS = re.compile(r"date|time|timestamp|created_at|updated_at|_dt$|_date$", re.IGNORECASE)
_ID_PATTERNS = re.compile(r"_id$|^id$|_key$|_code$|_no$", re.IGNORECASE)


def _is_numeric_type(col_type: str) -> bool:
    return col_type.strip().lower() in _NUMERIC_TYPES


def _is_text_type(col_type: str) -> bool:
    return col_type.strip().lower() in _TEXT_TYPES


def _looks_like_id(col_name: str) -> bool:
    return bool(_ID_PATTERNS.search(col_name))


def _looks_like_date(col_name: str) -> bool:
    return bool(_DATE_PATTERNS.search(col_name))


# ---------------------------------------------------------------------------
# SemanticConfig auto-builder
# ---------------------------------------------------------------------------


def build_semantic_config(
    tables_meta: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Build an InsightSQL ``SemanticConfig`` dict from a Falcon tables entry.

    Heuristic rules:
    - Numeric columns that are NOT id/key/rank → metrics  (SUM by default)
    - Text columns that are NOT id/key → dimensions
    - Columns matching date patterns → time_rules & metric ``default_time_column``
    - First table listed (or the largest by column count) is ``default_entity_table``
    """
    tables = tables_meta.get("tables", [])
    if not tables:
        return {"metrics": [], "dimensions": [], "default_entity_table": None}

    # Optionally probe row counts from SQLite to pick the main entity table
    row_counts: dict[str, int] = {}
    if db_path and db_path.exists():
        try:
            con = sqlite3.connect(str(db_path))
            for tbl in tables:
                tname = tbl["table_name"]
                try:
                    row_counts[tname] = con.execute(f"SELECT COUNT(*) FROM [{tname}]").fetchone()[0]
                except Exception:
                    row_counts[tname] = 0
            con.close()
        except Exception:
            pass

    # Pick default entity table: largest by row count, else by column count
    if row_counts:
        default_table = max(tables, key=lambda t: row_counts.get(t["table_name"], 0))["table_name"]
    else:
        default_table = max(tables, key=lambda t: len(t.get("columns", [])))["table_name"]

    metrics: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    time_columns: dict[str, str] = {}  # table -> time_col

    seen_metric_names: set[str] = set()
    seen_dim_names: set[str] = set()

    for tbl in tables:
        tname = tbl["table_name"]
        for col in tbl.get("columns", []):
            cname = col["column_name"]
            ctype = col.get("column_type", "text")

            if _looks_like_date(cname):
                time_columns[tname] = cname
                continue

            if _looks_like_id(cname):
                continue

            if _is_numeric_type(ctype):
                display = cname.replace("_", " ").strip()
                if display.lower() in seen_metric_names:
                    continue
                seen_metric_names.add(display.lower())
                metrics.append(
                    {
                        "name": display,
                        "expression": f"SUM({cname})",
                        "source_table": tname,
                        "display_name": display,
                        "synonyms": [],
                        "default_time_column": time_columns.get(tname),
                    }
                )
            elif _is_text_type(ctype):
                display = cname.replace("_", " ").strip()
                if display.lower() in seen_dim_names:
                    continue
                seen_dim_names.add(display.lower())
                dimensions.append(
                    {
                        "name": display,
                        "source_table": tname,
                        "column": cname,
                        "display_name": display,
                        "synonyms": [],
                    }
                )

    # Back-fill time columns for metrics that didn't get one
    for m in metrics:
        if not m.get("default_time_column") and m["source_table"] in time_columns:
            m["default_time_column"] = time_columns[m["source_table"]]

    return {
        "metrics": metrics,
        "dimensions": dimensions,
        "business_terms": [],
        "time_rules": [],
        "sensitive_fields": [],
        "drilldown_rules": [],
        "role_policies": [],
        "default_entity_table": default_table,
    }


# ---------------------------------------------------------------------------
# Falcon answer → InsightSQL expected_result
# ---------------------------------------------------------------------------


def _falcon_answer_to_expected_result(
    answer_blocks: list[dict[str, list[str]]],
) -> list[dict[str, Any]] | None:
    """Convert Falcon columnar answer format to InsightSQL row-oriented format."""
    if not answer_blocks:
        return None

    block = answer_blocks[0]
    if not block:
        return None

    columns = list(block.keys())
    n_rows = max(len(v) for v in block.values()) if block else 0
    rows: list[dict[str, Any]] = []
    for i in range(n_rows):
        row = {}
        for col in columns:
            vals = block[col]
            row[col] = vals[i] if i < len(vals) else None
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# SQL dialect normalisation (Falcon MaxCompute → SQLite)
# ---------------------------------------------------------------------------


def normalise_sql_for_sqlite(sql: str) -> str:
    """Best-effort normalisation of Falcon SQL to work on SQLite."""
    s = sql
    # CAST(... AS BIGINT) → CAST(... AS INTEGER)
    s = re.sub(r"CAST\s*\((.+?)\s+AS\s+BIGINT\s*\)", r"CAST(\1 AS INTEGER)", s, flags=re.IGNORECASE)
    # CAST(... AS DOUBLE) → CAST(... AS REAL)
    s = re.sub(r"CAST\s*\((.+?)\s+AS\s+DOUBLE\s*\)", r"CAST(\1 AS REAL)", s, flags=re.IGNORECASE)
    return s


# ---------------------------------------------------------------------------
# Main conversion
# ---------------------------------------------------------------------------


def convert_falcon_split(
    falcon_root: Path,
    split: str,
    output_dir: Path,
) -> dict[str, Any]:
    """Convert a Falcon split (dev/test) into per-db InsightSQL evaluation datasets.

    Returns a manifest dict with per-db statistics.
    """
    if split == "dev":
        data_dir = falcon_root / "dev_data"
        db_base = data_dir / "dev_databases"
    else:
        data_dir = falcon_root / "test_data"
        db_base = data_dir / "test_databases"

    questions_path = data_dir / f"{split}.json"
    tables_path = data_dir / "tables.json"

    questions: list[dict[str, Any]] = json.loads(questions_path.read_text(encoding="utf-8"))
    tables_list: list[dict[str, Any]] = json.loads(tables_path.read_text(encoding="utf-8"))

    tables_by_id: dict[str, dict[str, Any]] = {}
    for entry in tables_list:
        db_id = str(entry.get("db_id", "")).strip()
        if db_id:
            tables_by_id[db_id] = entry

    by_db: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for q in questions:
        by_db[str(q.get("db_id", ""))].append(q)

    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "split": split,
        "total_questions": len(questions),
        "databases": {},
    }

    for db_id in sorted(by_db.keys()):
        if not db_id:
            continue

        db_questions = by_db[db_id]
        db_path = db_base / db_id / f"{db_id}.sqlite"
        tables_meta = tables_by_id.get(db_id, {"tables": []})

        semantic_config = build_semantic_config(tables_meta, db_path=db_path)

        # Store a repo-relative path so generated datasets remain portable.
        try:
            rel_db_path = db_path.resolve().relative_to(ROOT_DIR).as_posix()
        except ValueError:
            rel_db_path = db_path.resolve().as_posix()

        cases: list[dict[str, Any]] = []
        for q in db_questions:
            sql_list = q.get("SQL", [])
            reference_sql = normalise_sql_for_sqlite(sql_list[0]) if sql_list else None
            answer_blocks = q.get("answer", [])
            is_order = str(q.get("is_order", "0")) == "1"

            expected_result = _falcon_answer_to_expected_result(answer_blocks)

            case: dict[str, Any] = {
                "question": q.get("question", ""),
                "execute": True,
                "expected": {},
                "metadata": {
                    "source": "falcon",
                    "falcon_question_id": q.get("question_id"),
                    "falcon_db_id": db_id,
                    "split": split,
                    "complexity": "falcon",
                    "category": "falcon_benchmark",
                },
            }

            if reference_sql:
                case["reference_sql"] = reference_sql

            if expected_result is not None:
                case["expected_result"] = expected_result
                case["expected_result_options"] = {
                    "ignore_row_order": not is_order,
                    "numeric_tolerance": 1e-4,
                }

            cases.append(case)

        dataset_payload: dict[str, Any] = {
            "name": f"falcon-{split}-{db_id}",
            "description": f"Falcon benchmark {split} split, database {db_id} ({len(cases)} questions)",
            "environment": {
                "datasource": {
                    "name": f"falcon-{db_id}",
                    "db_type": "sqlite",
                    "database_name": rel_db_path,
                },
                "semantic_config": semantic_config,
            },
            "cases": cases,
        }

        out_path = output_dir / f"falcon_{split}_db{db_id}.json"
        out_path.write_text(
            json.dumps(dataset_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        manifest["databases"][db_id] = {
            "case_count": len(cases),
            "has_reference_sql": sum(1 for c in cases if c.get("reference_sql")),
            "has_expected_result": sum(1 for c in cases if c.get("expected_result")),
            "metric_count": len(semantic_config.get("metrics", [])),
            "dimension_count": len(semantic_config.get("dimensions", [])),
            "default_entity_table": semantic_config.get("default_entity_table"),
            "dataset_file": out_path.name,
        }

    manifest_path = output_dir / f"falcon_{split}_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return manifest


# ---------------------------------------------------------------------------
# Runner: evaluate all Falcon per-db datasets
# ---------------------------------------------------------------------------


def run_falcon_evaluation(
    dataset_dir: Path,
    output_dir: Path,
    *,
    split: str = "dev",
    mode: str = "full",
) -> dict[str, Any]:
    """Run InsightSQL evaluation on all Falcon per-db datasets and aggregate."""
    from evaluation.runners.run import EvaluationRunner

    runner = EvaluationRunner()
    dataset_files = sorted(dataset_dir.glob(f"falcon_{split}_db*.json"))
    if not dataset_files:
        raise FileNotFoundError(f"No falcon datasets found in {dataset_dir}")

    db_reports: dict[str, Any] = {}
    aggregate = {
        "total_cases": 0,
        "execution_success": 0,
        "sql_result_evaluated": 0,
        "sql_result_matched": 0,
    }

    for ds_path in dataset_files:
        db_id = ds_path.stem.replace(f"falcon_{split}_db", "")
        report_path = output_dir / f"falcon_{split}_db{db_id}_report.json"

        try:
            report = runner.run(ds_path, output_path=report_path, mode=mode)
            summary = report.get("summary", {})
            case_count = report.get("case_count", 0)

            db_reports[db_id] = {
                "case_count": case_count,
                "execution_success_rate": summary.get("execution_success_rate", 0),
                "sql_result_match_rate": summary.get("sql_result_match_rate", 0),
                "end_to_end_accuracy": summary.get("end_to_end_accuracy", 0),
                "status": "ok",
            }

            aggregate["total_cases"] += case_count
            for c in report.get("cases", []):
                if c.get("execution_success"):
                    aggregate["execution_success"] += 1
                if c.get("sql_result_evaluated"):
                    aggregate["sql_result_evaluated"] += 1
                if c.get("sql_result_matched"):
                    aggregate["sql_result_matched"] += 1

        except Exception as exc:
            db_reports[db_id] = {"status": "error", "message": str(exc)}

    total = aggregate["total_cases"] or 1
    aggregate_summary = {
        "total_cases": aggregate["total_cases"],
        "execution_success_rate": round(aggregate["execution_success"] / total, 4),
        "sql_result_evaluated_count": aggregate["sql_result_evaluated"],
        "sql_result_matched_count": aggregate["sql_result_matched"],
        "sql_result_match_rate": round(
            aggregate["sql_result_matched"] / aggregate["sql_result_evaluated"], 4
        )
        if aggregate["sql_result_evaluated"]
        else 0.0,
    }

    payload = {
        "split": split,
        "mode": mode,
        "aggregate": aggregate_summary,
        "per_database": db_reports,
    }

    agg_path = output_dir / f"falcon_{split}_aggregate.json"
    agg_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert Falcon benchmark data into InsightSQL evaluation datasets.",
    )
    sub = parser.add_subparsers(dest="command")

    # -- convert --
    p_convert = sub.add_parser("convert", help="Convert Falcon JSON to per-db InsightSQL datasets.")
    p_convert.add_argument(
        "--falcon-root", default=str(ROOT_DIR / "datasets" / "falcon")
    )
    p_convert.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "falcon"),
    )
    p_convert.add_argument("--split", choices=["dev", "test"], default="dev")

    # -- evaluate --
    p_eval = sub.add_parser(
        "evaluate", help="Run InsightSQL evaluation on converted Falcon datasets."
    )
    p_eval.add_argument(
        "--dataset-dir",
        default=str(Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "falcon"),
    )
    p_eval.add_argument(
        "--output-dir", default=str(Path(__file__).resolve().parents[1] / "reports" / "falcon")
    )
    p_eval.add_argument("--split", choices=["dev", "test"], default="dev")
    p_eval.add_argument("--mode", default="full")

    args = parser.parse_args()

    if args.command == "convert":
        manifest = convert_falcon_split(
            falcon_root=Path(args.falcon_root),
            split=args.split,
            output_dir=Path(args.output_dir),
        )
        print(json.dumps(manifest, ensure_ascii=False, indent=2))

    elif args.command == "evaluate":
        report = run_falcon_evaluation(
            dataset_dir=Path(args.dataset_dir),
            output_dir=Path(args.output_dir),
            split=args.split,
            mode=args.mode,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
