"""LLM-assisted refinement of auto-generated SemanticConfig for Falcon databases.

Takes the heuristic-generated semantic configs from ``falcon_adapter.py`` and
uses a local or API LLM to:
1. Add Chinese display_name / synonyms for metrics and dimensions.
2. Correct misclassified columns (e.g. a numeric column that is really a flag).
3. Choose better default_entity_table based on business understanding.
4. Add business_terms mapping Chinese concepts to table/column names.

Usage::

    cd <repo-root>
    python -m evaluation.training.falcon_semantic_refiner \\
        --falcon-dir configs/evaluation/falcon \\
        --split dev
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
for candidate in (ROOT_DIR, API_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

os.environ.setdefault("INSIGHTSQL_APP_ENV", "test")
runtime_dir = Path(__file__).resolve().parents[1] / ".runtime"
runtime_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "INSIGHTSQL_SYSTEM_DATABASE_URL",
    f"sqlite:///{(runtime_dir / 'falcon-semantic-refine.db').as_posix()}",
)


_REFINE_SYSTEM_PROMPT = """\
你是一个数据库语义层专家。给定一个数据库的表结构和自动推断的语义配置，你需要：
1. 为每个 metric 补充 display_name（中文）和 synonyms（中文近义词列表）。
2. 为每个 dimension 补充 display_name（中文）和 synonyms（中文近义词列表）。
3. 如果某个 metric/dimension 分类明显错误（例如 flag/status 类数值字段不应作为 metric），指出并建议修正。
4. 选择最合适的 default_entity_table（业务主表）。
5. 添加 business_terms：将常见的中文业务概念映射到 target_type(metric/dimension) + target_name。

请以 JSON 格式返回完整的修正后 SemanticConfig，保持与输入相同的 schema 结构。"""


def _build_refine_prompt(
    db_id: str,
    tables_summary: str,
    current_config: dict,
) -> str:
    return f"""数据库 ID: {db_id}

## 表结构摘要
{tables_summary}

## 当前自动推断的语义配置
```json
{json.dumps(current_config, ensure_ascii=False, indent=2)}
```

请返回修正后的完整 SemanticConfig JSON（仅 JSON，不要其他文字）。"""


def _summarise_tables(dataset_payload: dict) -> str:
    """Build a compact text summary of tables for the LLM prompt."""
    env = dataset_payload.get("environment", {})
    sc = env.get("semantic_config", {})

    lines = [f"default_entity_table: {sc.get('default_entity_table', 'N/A')}"]
    lines.append(f"metrics count: {len(sc.get('metrics', []))}")
    lines.append(f"dimensions count: {len(sc.get('dimensions', []))}")
    lines.append("")

    # We don't have the raw tables.json here, but we can reconstruct from
    # metric source_table/expression and dimension source_table/column
    tables: dict[str, list[str]] = {}
    for m in sc.get("metrics", []):
        t = m.get("source_table", "?")
        tables.setdefault(t, []).append(f"  metric: {m['name']} = {m.get('expression', '?')}")
    for d in sc.get("dimensions", []):
        t = d.get("source_table", "?")
        tables.setdefault(t, []).append(f"  dimension: {d['name']} (col: {d.get('column', '?')})")

    for tname, entries in sorted(tables.items()):
        lines.append(f"TABLE {tname}:")
        lines.extend(entries)
        lines.append("")

    return "\n".join(lines)


def refine_one_dataset(
    dataset_path: Path,
    *,
    dry_run: bool = False,
) -> dict:
    """Refine semantic config for one Falcon dataset using LLM."""
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    db_id = payload.get("name", "").replace("falcon-dev-", "").replace("falcon-test-", "")
    env = payload.get("environment", {})
    current_config = env.get("semantic_config", {})

    tables_summary = _summarise_tables(payload)
    user_prompt = _build_refine_prompt(db_id, tables_summary, current_config)

    if dry_run:
        return {"db_id": db_id, "status": "dry_run", "prompt_length": len(user_prompt)}

    from app.infrastructure.llm.local import (
        LocalLLMService,  # noqa: E402 - environment setup required before project imports
    )

    llm = LocalLLMService()
    messages = [
        {"role": "system", "content": _REFINE_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]

    response = llm.chat_completion(messages=messages, temperature=0.1, max_tokens=4096)
    content = response.get("content", "")

    # Extract JSON from response
    import re  # noqa: E402 - environment setup required before project imports

    json_match = re.search(r"\{[\s\S]*\}", content)
    if json_match:
        try:
            refined = json.loads(json_match.group())
            env["semantic_config"] = refined
            payload["environment"] = env
            dataset_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return {
                "db_id": db_id,
                "status": "refined",
                "metric_count": len(refined.get("metrics", [])),
                "dimension_count": len(refined.get("dimensions", [])),
            }
        except json.JSONDecodeError:
            return {"db_id": db_id, "status": "parse_error", "raw_response": content[:500]}

    return {"db_id": db_id, "status": "no_json_found", "raw_response": content[:500]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Refine Falcon semantic configs with LLM.")
    parser.add_argument(
        "--falcon-dir",
        default=str(Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "falcon"),
    )
    parser.add_argument("--split", default="dev")
    parser.add_argument("--db-id", default=None, help="Refine only one specific db_id.")
    parser.add_argument("--dry-run", action="store_true", help="Show prompts without calling LLM.")
    args = parser.parse_args()

    falcon_dir = Path(args.falcon_dir)
    pattern = f"falcon_{args.split}_db{args.db_id or '*'}.json"
    dataset_files = sorted(falcon_dir.glob(pattern))

    if not dataset_files:
        print(f"No datasets found matching {falcon_dir / pattern}")
        return

    results = []
    for ds_path in dataset_files:
        print(f"Processing {ds_path.name}...", flush=True)
        result = refine_one_dataset(ds_path, dry_run=args.dry_run)
        results.append(result)
        print(f"  → {result.get('status')}")

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
