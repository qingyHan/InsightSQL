from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

TIME_PHRASES = ["上个月", "最近30天", "今年"]
SHORT_TIME_PHRASES = ["上个月", "最近30天"]
METRICS = ["营收", "毛利"]
DIMENSIONS = ["门店", "品类", "渠道", "客户等级"]


def build_suite_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    cases.extend(_build_overview_cases())
    cases.extend(_build_ranking_cases())
    cases.extend(_build_anomaly_cases())
    cases.extend(_build_clarification_cases())
    cases.extend(_build_reason_cases())
    cases.extend(_build_aggregate_cases())
    cases.extend(_build_repair_cases())
    return cases


def build_calibration_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    regular_single_pool: list[dict[str, Any]] = []
    for time_phrase in TIME_PHRASES:
        for metric in METRICS:
            for dimension in DIMENSIONS:
                regular_single_pool.extend(
                    [
                        {
                            "question": f"{time_phrase}各{dimension}{metric}怎么样？",
                            "complexity": "L1",
                        },
                        {
                            "question": f"{time_phrase}{dimension}{metric}概览",
                            "complexity": "L1",
                        },
                        {
                            "question": f"{time_phrase}哪个{dimension}{metric}最高？",
                            "complexity": "L1",
                        },
                    ]
                )
    anomaly_single_pool: list[dict[str, Any]] = []
    for time_phrase in SHORT_TIME_PHRASES:
        for metric in ["营收"]:
            for dimension in ["门店", "品类", "渠道", "客户等级"]:
                anomaly_single_pool.append(
                    {
                        "question": f"{time_phrase}{dimension}{metric}异常在哪？",
                        "complexity": "L2",
                    }
                )

    single_pool = [*regular_single_pool[:17], *anomaly_single_pool[:8]]

    for item in single_pool[:25]:
        cases.append(
            {
                "id": f"calibration_single_{identifier:03d}",
                "question": item["question"],
                "expected_strategy": "single_sql",
                "metadata": {
                    "category": "calibration_single",
                    "complexity": item["complexity"],
                },
            }
        )
        identifier += 1

    multi_cases: list[dict[str, Any]] = []
    multi_identifier = 1
    for time_phrase in TIME_PHRASES:
        for metric in METRICS:
            for question in [
                f"{time_phrase}各门店{metric}为什么有差异？",
                f"{time_phrase}门店{metric}问题出在哪？",
                f"{time_phrase}各门店{metric}差异原因是什么？",
                f"{time_phrase}各门店{metric}差异主要由哪些品类贡献",
                f"{time_phrase}各门店{metric}构成里哪些品类贡献最大",
            ]:
                multi_cases.append(
                    {
                        "id": f"calibration_multi_{multi_identifier:03d}",
                        "question": question,
                        "expected_strategy": "multi_step",
                        "metadata": {
                            "category": "calibration_multi",
                            "complexity": "L4"
                            if "贡献" in question or "构成" in question
                            else "L3",
                        },
                    }
                )
                multi_identifier += 1
                if len(multi_cases) >= 25:
                    break
            if len(multi_cases) >= 25:
                break
        if len(multi_cases) >= 25:
            break

    return [*cases[:25], *multi_cases[:25]]


def build_manifest(
    suite_cases: list[dict[str, Any]],
    calibration_cases: list[dict[str, Any]],
    *,
    real_holdout_cases: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    def summarize(items: list[dict[str, Any]]) -> dict[str, Any]:
        category_counter = Counter(
            item.get("metadata", {}).get("category", "unknown") for item in items
        )
        complexity_counter = Counter(
            item.get("metadata", {}).get("complexity", "unknown") for item in items
        )
        return {
            "count": len(items),
            "categories": dict(sorted(category_counter.items())),
            "complexities": dict(sorted(complexity_counter.items())),
        }

    payload = {
        "suite": summarize(suite_cases),
        "calibration": summarize(calibration_cases),
    }
    if real_holdout_cases is not None:
        payload["real_shadow_holdout"] = summarize(real_holdout_cases)
    return payload


def write_default_outputs(repo_root: Path) -> dict[str, Path]:
    evaluation_dir = repo_root / "configs" / "evaluation"
    evaluation_dir.mkdir(parents=True, exist_ok=True)
    suite_cases = build_suite_cases()
    calibration_cases = build_calibration_cases()
    real_holdout_path = evaluation_dir / "real_shadow_holdout.json"
    real_holdout_cases: list[dict[str, Any]] | None = None
    if real_holdout_path.exists():
        payload = json.loads(real_holdout_path.read_text(encoding="utf-8"))
        if isinstance(payload, list):
            real_holdout_cases = payload
    manifest = build_manifest(suite_cases, calibration_cases, real_holdout_cases=real_holdout_cases)

    suite_path = evaluation_dir / "sme_suite.json"
    calibration_path = evaluation_dir / "decomposition_calibration.json"
    manifest_path = evaluation_dir / "dataset_manifest.json"

    suite_path.write_text(json.dumps(suite_cases, ensure_ascii=False, indent=2), encoding="utf-8")
    calibration_path.write_text(
        json.dumps(calibration_cases, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "suite": suite_path,
        "calibration": calibration_path,
        "manifest": manifest_path,
    }


def _build_overview_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    templates = [
        "{time_phrase}各{dimension}{metric}怎么样？",
        "{time_phrase}按{dimension}看{metric}",
        "{time_phrase}{dimension}{metric}概览",
    ]
    for time_phrase in TIME_PHRASES:
        for metric in METRICS:
            for dimension in DIMENSIONS:
                for template in templates:
                    question = template.format(
                        time_phrase=time_phrase, dimension=dimension, metric=metric
                    )
                    cases.append(
                        _case(
                            identifier=f"overview_{identifier:03d}",
                            question=question,
                            intent="overview",
                            metrics=[metric],
                            dimensions=[dimension],
                            strategy="single_sql",
                            category="overview",
                            complexity="L1",
                        )
                    )
                    identifier += 1
    return cases


def _build_ranking_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    templates = [
        "{time_phrase}哪个{dimension}{metric}最高？",
        "{time_phrase}{dimension}{metric}排名怎么样？",
    ]
    for time_phrase in SHORT_TIME_PHRASES:
        for metric in METRICS:
            for dimension in DIMENSIONS:
                for template in templates:
                    cases.append(
                        _case(
                            identifier=f"ranking_{identifier:03d}",
                            question=template.format(
                                time_phrase=time_phrase, dimension=dimension, metric=metric
                            ),
                            intent="ranking",
                            metrics=[metric],
                            dimensions=[dimension],
                            strategy="single_sql",
                            category="ranking",
                            complexity="L1",
                        )
                    )
                    identifier += 1
    return cases


def _build_anomaly_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    templates = [
        "{time_phrase}哪个{dimension}{metric}下滑最明显？",
        "{time_phrase}{dimension}{metric}异常在哪？",
    ]
    for time_phrase in SHORT_TIME_PHRASES:
        for metric in ["营收"]:
            for dimension in DIMENSIONS:
                for template in templates:
                    cases.append(
                        _case(
                            identifier=f"anomaly_{identifier:03d}",
                            question=template.format(
                                time_phrase=time_phrase, dimension=dimension, metric=metric
                            ),
                            intent="anomaly",
                            metrics=[metric],
                            dimensions=[dimension],
                            strategy="single_sql",
                            category="anomaly",
                            complexity="L2",
                        )
                    )
                    identifier += 1
    return cases


def _build_clarification_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    question_templates = [
        "利润为什么下降了？",
        "为什么利润下滑？",
        "利润问题出在哪？",
    ]
    for metric in ["毛利", "净利润"]:
        for question in question_templates:
            cases.append(
                _case(
                    identifier=f"clarify_{identifier:03d}",
                    question=question,
                    intent="reason",
                    metrics=[metric],
                    dimensions=[],
                    strategy="single_sql",
                    category="clarification",
                    complexity="L2",
                    requires_clarification=True,
                    clarification_answers={"metric": metric, "time_range": "上个月"},
                )
            )
            identifier += 1
    return cases


def _build_reason_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    templates = [
        "{time_phrase}各门店{metric}为什么有差异？",
        "{time_phrase}门店{metric}问题出在哪？",
        "{time_phrase}各门店{metric}差异原因是什么？",
    ]
    for time_phrase in SHORT_TIME_PHRASES:
        for metric in METRICS:
            for template in templates:
                cases.append(
                    _case(
                        identifier=f"reason_{identifier:03d}",
                        question=template.format(time_phrase=time_phrase, metric=metric),
                        intent="reason",
                        metrics=[metric],
                        dimensions=["门店"],
                        strategy="multi_step",
                        category="reason_multi_step",
                        complexity="L3",
                    )
                )
                identifier += 1
    return cases


def _build_aggregate_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    templates = [
        "{time_phrase}各门店{metric}差异主要由哪些品类贡献",
        "{time_phrase}各门店{metric}构成里哪些品类贡献最大",
    ]
    for time_phrase in SHORT_TIME_PHRASES:
        for metric in METRICS:
            for template in templates:
                cases.append(
                    _case(
                        identifier=f"aggregate_{identifier:03d}",
                        question=template.format(time_phrase=time_phrase, metric=metric),
                        intent="reason",
                        metrics=[metric],
                        dimensions=["门店", "品类"],
                        strategy="multi_step",
                        category="aggregate_share",
                        complexity="L4",
                    )
                )
                identifier += 1
    return cases


def _build_repair_cases() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    identifier = 1
    repair_setups = [
        {
            "semantic_overrides": {
                "metrics": {
                    "营收": {"expression": "SUM(order_amunt)"},
                }
            }
        },
        {
            "semantic_overrides": {
                "dimensions": {
                    "门店": {"column": "store_nam"},
                }
            }
        },
        {
            "semantic_overrides": {
                "metrics": {
                    "毛利": {"expression": "SUM(gross_proft)"},
                }
            }
        },
        {
            "semantic_overrides": {
                "dimensions": {
                    "品类": {"column": "category_nam"},
                }
            }
        },
    ]
    question_specs = [
        ("最近30天各门店营收情况怎么样？", "营收", ["门店"]),
        ("上个月各品类毛利怎么样？", "毛利", ["品类"]),
    ]
    for setup in repair_setups:
        for question, metric, dimensions in question_specs:
            cases.append(
                _case(
                    identifier=f"repair_{identifier:03d}",
                    question=question,
                    intent="overview",
                    metrics=[metric],
                    dimensions=dimensions,
                    strategy="single_sql",
                    category="repair",
                    complexity="L2",
                    setup=setup,
                )
            )
            identifier += 1
    return cases


def _case(
    *,
    identifier: str,
    question: str,
    intent: str,
    metrics: list[str],
    dimensions: list[str],
    strategy: str,
    category: str,
    complexity: str,
    requires_clarification: bool = False,
    clarification_answers: dict[str, str] | None = None,
    setup: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": identifier,
        "question": question,
        "execute": True,
        "expected": {
            "intent_type": intent,
            "metrics": metrics,
            "dimensions": dimensions,
            "requires_clarification": requires_clarification,
            "strategy": strategy,
        },
        "metadata": {
            "category": category,
            "complexity": complexity,
        },
    }
    if clarification_answers:
        payload["clarification_answers"] = clarification_answers
    if setup:
        payload["setup"] = setup
    return payload


def main() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    outputs = write_default_outputs(repo_root)
    print(
        json.dumps(
            {key: str(value) for key, value in outputs.items()}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
