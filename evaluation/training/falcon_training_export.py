"""Export Falcon benchmark data as training JSONL for InsightSQL models.

Produces ``ir_sql.jsonl`` records from Falcon dev questions: each record
contains the natural-language question, a schema summary, and the reference
SQL as the training target.

Usage::

    cd <repo-root>
    python -m evaluation.training.falcon_training_export \\
        --falcon-dir configs/evaluation/falcon \\
        --output-dir modeling/exports/falcon
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def _build_schema_text(semantic_config: dict[str, Any]) -> str:
    """Build a compact schema representation from semantic config."""
    lines: list[str] = []
    tables: dict[str, list[str]] = {}
    for m in semantic_config.get("metrics", []):
        t = m.get("source_table", "?")
        tables.setdefault(t, []).append(f"  {m['name']}: {m.get('expression', '?')}")
    for d in semantic_config.get("dimensions", []):
        t = d.get("source_table", "?")
        tables.setdefault(t, []).append(f"  {d['name']}: {d.get('column', '?')}")
    for tname, entries in sorted(tables.items()):
        lines.append(f"TABLE {tname}:")
        lines.extend(entries)
    return "\n".join(lines)


def export_falcon_training(
    falcon_dir: Path,
    output_dir: Path,
    *,
    split: str = "dev",
) -> dict[str, Any]:
    """Export Falcon per-db datasets to training JSONL files."""
    output_dir.mkdir(parents=True, exist_ok=True)

    ir_sql_records: list[dict[str, Any]] = []
    nl_sql_records: list[dict[str, Any]] = []

    dataset_files = sorted(falcon_dir.glob(f"falcon_{split}_db*.json"))
    for ds_path in dataset_files:
        payload = json.loads(ds_path.read_text(encoding="utf-8"))
        sc = payload.get("environment", {}).get("semantic_config", {})
        schema_text = _build_schema_text(sc)
        db_id = payload.get("name", "").replace(f"falcon-{split}-", "")

        for case in payload.get("cases", []):
            ref_sql = case.get("reference_sql")
            if not ref_sql:
                continue

            question = case.get("question", "")
            meta = case.get("metadata", {})

            ir_sql_records.append(
                {
                    "question": question,
                    "schema_context": schema_text,
                    "target_sql": ref_sql,
                    "label_source": "falcon_benchmark",
                    "metadata": {
                        "falcon_question_id": meta.get("falcon_question_id"),
                        "falcon_db_id": db_id,
                        "split": split,
                    },
                }
            )

            nl_sql_records.append(
                {
                    "messages": [
                        {
                            "role": "system",
                            "content": "你是一个 SQL 专家。根据用户的自然语言问题和数据库 schema 生成正确的 SQL 查询。",
                        },
                        {
                            "role": "user",
                            "content": f"数据库 schema:\n{schema_text}\n\n问题: {question}",
                        },
                        {
                            "role": "assistant",
                            "content": ref_sql,
                        },
                    ],
                    "metadata": {
                        "source": "falcon_benchmark",
                        "falcon_question_id": meta.get("falcon_question_id"),
                        "falcon_db_id": db_id,
                    },
                }
            )

    ir_sql_path = output_dir / "falcon_ir_sql.jsonl"
    nl_sql_chat_path = output_dir / "falcon_nl_sql_chat.jsonl"

    with ir_sql_path.open("w", encoding="utf-8") as f:
        for rec in ir_sql_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with nl_sql_chat_path.open("w", encoding="utf-8") as f:
        for rec in nl_sql_records:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    return {
        "split": split,
        "ir_sql_records": len(ir_sql_records),
        "nl_sql_chat_records": len(nl_sql_records),
        "ir_sql_path": str(ir_sql_path),
        "nl_sql_chat_path": str(nl_sql_chat_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export Falcon data as training JSONL.")
    parser.add_argument(
        "--falcon-dir",
        default=str(Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "falcon"),
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "falcon"),
    )
    parser.add_argument("--split", default="dev")
    args = parser.parse_args()

    result = export_falcon_training(
        falcon_dir=Path(args.falcon_dir),
        output_dir=Path(args.output_dir),
        split=args.split,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
