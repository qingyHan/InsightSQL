"""语义契约 lint 测试。

覆盖未知 expected name 诊断和 complex suite 范围过滤。"""

import json
from pathlib import Path

from evaluation.datasets.demo_environment import DEFAULT_SEMANTIC_CONFIG
from evaluation.datasets.semantic_contract_lint import lint_dataset_semantic_contract

from app.domain.understanding.semantic_signal_resolver import UnderstandingSemanticSignalResolver
from app.models.semantic_schemas import SemanticConfig


def test_default_evaluation_semantic_config_resolves_margin_rate_before_profit() -> None:
    bundle = UnderstandingSemanticSignalResolver().build_metric_signal_bundle(
        "2026年1月各品类毛利率对比",
        SemanticConfig.model_validate(DEFAULT_SEMANTIC_CONFIG),
    )

    assert bundle["metrics"] == ["毛利率"]
    assert bundle["metric_spans"] == [(10, 13)]


def test_semantic_contract_lint_reports_unknown_expected_names(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "valid",
                    "question": "各门店营收",
                    "expected": {
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                    },
                },
                {
                    "id": "invalid",
                    "question": "各门店库存金额",
                    "metadata": {"category": "join", "complexity": "L3"},
                    "expected": {
                        "metrics": ["库存金额"],
                        "dimensions": ["二级品类"],
                    },
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report = lint_dataset_semantic_contract(
        dataset_path,
        semantic_config={
            "metrics": [{"name": "营收"}, {"name": "库存量"}],
            "dimensions": [{"name": "门店"}, {"name": "一级品类"}],
        },
    )

    assert report["case_count"] == 2
    assert report["issue_count"] == 1
    assert report["issues"][0]["case_id"] == "invalid"
    assert report["issues"][0]["unknown_metrics"] == ["库存金额"]
    assert report["issues"][0]["unknown_dimensions"] == ["二级品类"]


def test_semantic_contract_lint_can_scope_to_complex_suite(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "simple",
                    "question": "各品类营收",
                    "metadata": {"category": "overview", "complexity": "L1"},
                    "expected": {
                        "metrics": ["营收"],
                        "dimensions": ["一级品类"],
                    },
                },
                {
                    "id": "join_001",
                    "question": "各门店营收和库存",
                    "metadata": {"category": "join", "complexity": "L3"},
                    "expected": {
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                    },
                },
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    report = lint_dataset_semantic_contract(
        dataset_path,
        semantic_config={
            "metrics": [{"name": "营收"}],
            "dimensions": [{"name": "门店"}, {"name": "一级品类"}],
        },
        complex_suite=True,
    )

    assert report["case_count"] == 1
    assert report["issue_count"] == 0
