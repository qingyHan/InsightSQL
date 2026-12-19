"""LLM-powered question augmentation for evaluation datasets.

Takes existing evaluation cases and generates paraphrased / colloquial /
ambiguous / multi-intent variants using a local or API LLM to improve
question diversity without changing the expected IR.

Usage::

    cd <repo-root>
    python -m evaluation.datasets.question_augmenter \\
        --dataset configs/evaluation/sme_suite.json \\
        --output configs/evaluation/sme_suite_augmented.json \\
        --variants-per-case 2 \\
        --max-cases 30
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
for candidate in (ROOT_DIR, API_DIR):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

runtime_dir = Path(__file__).resolve().parents[1] / ".runtime"
runtime_dir.mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "INSIGHTSQL_SYSTEM_DATABASE_URL",
    f"sqlite:///{(runtime_dir / 'augmenter.db').as_posix()}",
)
os.environ.setdefault("INSIGHTSQL_APP_ENV", "test")

_SYSTEM_PROMPT = """\
你是一个中文数据分析问题的改写专家。给定一个结构化的分析问题，你需要生成它的多种变体。

改写规则：
1. **口语化变体**：把正式用语改成日常口语，例如"各门店营收情况怎么样" → "每个店赚了多少钱啊"
2. **歧义变体**：使用模糊或可能产生歧义的表述，例如"营收" → "收入"/"流水"/"进账"
3. **省略变体**：省略部分信息，用语境暗示，例如"上个月按品类看毛利" → "上月利润按类别咋分的"
4. **多意图变体**：尝试把一个问题变成一个含多个子意图的问题（但保持核心指标和维度不变）
5. **保持语义等价**：改写后的问题必须与原始问题在 intent_type、metrics、dimensions 上保持一致

请返回 JSON 数组，每个元素是一个对象：
{"question": "改写后的问题", "variant_type": "口语化|歧义|省略|多意图"}

只返回 JSON 数组，不要其他文字。"""


def _build_augment_prompt(
    question: str,
    expected: dict[str, Any],
    n_variants: int,
) -> str:
    return f"""原始问题: {question}
期望解析:
- intent_type: {expected.get("intent_type", "?")}
- metrics: {expected.get("metrics", [])}
- dimensions: {expected.get("dimensions", [])}
- strategy: {expected.get("strategy", "?")}

请生成 {n_variants} 个改写变体。"""


def augment_cases(
    cases: list[dict[str, Any]],
    *,
    variants_per_case: int = 2,
    max_cases: int | None = None,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Generate augmented question variants for a subset of cases."""
    source_cases = cases[:max_cases] if max_cases else cases

    if dry_run:
        print(f"Dry run: would augment {len(source_cases)} cases × {variants_per_case} variants")
        return []

    import time  # noqa: E402 - environment setup required before project imports

    import httpx  # noqa: E402 - environment setup required before project imports

    from app.core.config import (
        get_settings,  # noqa: E402 - environment setup required before project imports
    )

    settings = get_settings()

    # Prefer the unified remote API for paraphrasing; fall back to local LLM if not configured.
    remote_api = settings.resolve_remote_api_profile()
    if remote_api is not None:
        base_url = remote_api.base_url
        model = remote_api.model
        api_key = remote_api.api_key or ""
    else:
        base_url = settings.local_llm_base_url or "http://127.0.0.1:8001/v1"
        model = os.environ.get("AUGMENT_MODEL", "qwen3.5-9b")
        api_key = settings.local_llm_api_key or ""

    client = httpx.Client(timeout=120.0)

    augmented: list[dict[str, Any]] = []
    for idx, case in enumerate(source_cases):
        question = case.get("question", "")
        expected = case.get("expected", {})

        if not question or not expected.get("metrics"):
            continue

        user_prompt = _build_augment_prompt(question, expected, variants_per_case)
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]

        try:
            content = ""
            for attempt in range(3):
                try:
                    resp = client.post(
                        f"{base_url}/chat/completions",
                        json={
                            "model": model,
                            "messages": messages,
                            "temperature": 0.7,
                            "max_tokens": 1024,
                        },
                        headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
                    )
                    resp.raise_for_status()
                    choices = resp.json().get("choices", [])
                    content = choices[0]["message"]["content"] if choices else ""
                    break
                except httpx.HTTPStatusError:
                    if attempt < 2:
                        time.sleep(2 * (attempt + 1))
                    else:
                        raise

            json_match = re.search(r"\[[\s\S]*\]", content)
            if json_match:
                variants = json.loads(json_match.group())
                for v in variants:
                    if isinstance(v, dict) and v.get("question"):
                        aug_case = {
                            "question": v["question"],
                            "execute": case.get("execute", True),
                            "expected": dict(expected),
                            "metadata": {
                                **case.get("metadata", {}),
                                "augmented_from": question,
                                "variant_type": v.get("variant_type", "unknown"),
                                "source": "llm_augmentation",
                            },
                        }
                        if case.get("reference_sql"):
                            aug_case["reference_sql"] = case["reference_sql"]
                        augmented.append(aug_case)

            print(
                f"  [{idx + 1}/{len(source_cases)}] {question[:40]}... → {len(variants) if json_match else 0} variants"
            )
        except Exception as exc:
            print(f"  [{idx + 1}/{len(source_cases)}] ERROR: {exc}")

    return augmented


def main() -> None:
    parser = argparse.ArgumentParser(description="Augment evaluation dataset questions using LLM.")
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--variants-per-case", type=int, default=2)
    parser.add_argument("--max-cases", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    dataset_path = Path(args.dataset)
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))

    if isinstance(payload, list):
        cases = payload
        is_list = True
        meta = {}
    else:
        cases = payload.get("cases", [])
        meta = {k: v for k, v in payload.items() if k != "cases"}
        is_list = False

    augmented = augment_cases(
        cases,
        variants_per_case=args.variants_per_case,
        max_cases=args.max_cases,
        dry_run=args.dry_run,
    )

    if args.dry_run:
        return

    combined = cases + augmented

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if is_list:
        out_payload = combined
    else:
        out_payload = {
            **meta,
            "cases": combined,
            "augmentation_info": {
                "original_count": len(cases),
                "augmented_count": len(augmented),
                "total_count": len(combined),
                "variants_per_case": args.variants_per_case,
                "max_cases": args.max_cases,
            },
        }

    output_path.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        json.dumps(
            {
                "original_cases": len(cases),
                "augmented_variants": len(augmented),
                "total_output": len(combined),
                "output_path": str(output_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
