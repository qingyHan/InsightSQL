"""评测 case 分类测试，覆盖 L1 样本识别与复杂样本排除规则。"""

from __future__ import annotations

from evaluation.metrics.case_classification import is_l1_case


def test_is_l1_case_accepts_explicit_l1_metadata() -> None:
    assert is_l1_case({"metadata": {"complexity": "L1"}}) is True


def test_is_l1_case_treats_unlabeled_non_complex_smoke_case_as_l1() -> None:
    assert (
        is_l1_case(
            {
                "id": "category_overview",
                "question": "最近30天各品类营收情况怎么样？",
                "expected": {"reference_sql": "SELECT category_name, SUM(amount) FROM sales GROUP BY category_name"},
            }
        )
        is True
    )


def test_is_l1_case_excludes_unlabeled_complex_cases() -> None:
    assert (
        is_l1_case(
            {
                "id": "join_001",
                "question": "最近30天各门店营收和库存对比",
                "expected": {"reference_sql": "SELECT * FROM sales JOIN inventory USING (sku_id)"},
            }
        )
        is False
    )
