"""ranking 类前缀软匹配回归测试。

背景：API 评测中 5 个 ranking case (`ranking_001/005/009/011/025`) 因
``row_count_mismatch`` 失败。根因是 reference SQL 用 ``ORDER BY metric DESC LIMIT 200``
（列出完整排名），而系统对"哪个X最高"自然生成 ``LIMIT 1``（top 1 答案）。

覆盖：``ComparePolicy.allow_observed_prefix_of_expected`` 开启时，若 observed
是 expected 的有序前缀（即 ``observed == expected[:len(observed)]``），判 PASS。
"""

from __future__ import annotations

from evaluation.metrics.result_compare import ComparePolicy, compare_datasets

# ────────────────────────────────────────────────────────────────────
# Default policy — 不启用前缀匹配，保持严格行数校验
# ────────────────────────────────────────────────────────────────────


def test_row_count_mismatch_when_prefix_disabled() -> None:
    """默认 policy 关闭前缀匹配，行数不等直接 fail。"""
    matched, detail = compare_datasets(
        observed_rows=[{"门店": "A", "营收": 100}],
        observed_columns=["门店", "营收"],
        expected_rows=[
            {"门店": "A", "营收": 100},
            {"门店": "B", "营收": 90},
            {"门店": "C", "营收": 80},
        ],
        expected_columns=["门店", "营收"],
    )
    assert matched is False
    assert detail["reason"] == "row_count_mismatch"
    assert detail["observed"] == 1
    assert detail["expected"] == 3


# ────────────────────────────────────────────────────────────────────
# allow_observed_prefix_of_expected = True
# ────────────────────────────────────────────────────────────────────


def test_observed_prefix_passes_when_prefix_enabled() -> None:
    """observed 是 expected 的有序前缀（top 1 == ranking 第一名）→ PASS。"""
    matched, detail = compare_datasets(
        observed_rows=[{"门店": "A", "营收": 100}],
        observed_columns=["门店", "营收"],
        expected_rows=[
            {"门店": "A", "营收": 100},
            {"门店": "B", "营收": 90},
            {"门店": "C", "营收": 80},
        ],
        expected_columns=["门店", "营收"],
        policy=ComparePolicy(allow_observed_prefix_of_expected=True),
    )
    assert matched is True
    assert detail["reason"] == "matched_observed_prefix"
    assert detail["observed"] == 1
    assert detail["expected"] == 3


def test_observed_top3_prefix_passes() -> None:
    """observed 是 expected 的前 3 行（top 3 == ranking 前三名）→ PASS。"""
    matched, detail = compare_datasets(
        observed_rows=[
            {"门店": "A", "营收": 100},
            {"门店": "B", "营收": 90},
            {"门店": "C", "营收": 80},
        ],
        observed_columns=["门店", "营收"],
        expected_rows=[
            {"门店": "A", "营收": 100},
            {"门店": "B", "营收": 90},
            {"门店": "C", "营收": 80},
            {"门店": "D", "营收": 70},
            {"门店": "E", "营收": 60},
        ],
        expected_columns=["门店", "营收"],
        policy=ComparePolicy(allow_observed_prefix_of_expected=True),
    )
    assert matched is True
    assert detail["reason"] == "matched_observed_prefix"


def test_prefix_value_mismatch_still_fails() -> None:
    """observed 行数虽对得上 expected 前缀，但值不对仍然 fail（防止误判）。"""
    matched, detail = compare_datasets(
        observed_rows=[{"门店": "B", "营收": 90}],  # B != A 的 top 1
        observed_columns=["门店", "营收"],
        expected_rows=[
            {"门店": "A", "营收": 100},
            {"门店": "B", "营收": 90},
            {"门店": "C", "营收": 80},
        ],
        expected_columns=["门店", "营收"],
        policy=ComparePolicy(allow_observed_prefix_of_expected=True),
    )
    assert matched is False
    assert detail["reason"] == "row_value_mismatch_in_prefix"
    assert detail["row_index"] == 0


def test_observed_more_than_expected_does_not_use_prefix() -> None:
    """observed 行数 > expected 时不是前缀场景，仍走 row_count_mismatch（安全兜底）。"""
    matched, detail = compare_datasets(
        observed_rows=[
            {"门店": "A", "营收": 100},
            {"门店": "B", "营收": 90},
        ],
        observed_columns=["门店", "营收"],
        expected_rows=[{"门店": "A", "营收": 100}],
        expected_columns=["门店", "营收"],
        policy=ComparePolicy(allow_observed_prefix_of_expected=True),
    )
    assert matched is False
    assert detail["reason"] == "row_count_mismatch"


def test_empty_observed_does_not_use_prefix() -> None:
    """observed 空集合不能视作"前 0 行 PASS"，避免漏判。"""
    matched, detail = compare_datasets(
        observed_rows=[],
        observed_columns=["门店", "营收"],
        expected_rows=[{"门店": "A", "营收": 100}],
        expected_columns=["门店", "营收"],
        policy=ComparePolicy(allow_observed_prefix_of_expected=True),
    )
    assert matched is False
    assert detail["reason"] == "row_count_mismatch"


def test_equal_row_count_with_prefix_policy_falls_back_to_strict() -> None:
    """行数相等时不进入前缀分支，按原有严格逻辑判定。"""
    matched, detail = compare_datasets(
        observed_rows=[{"门店": "A", "营收": 100}],
        observed_columns=["门店", "营收"],
        expected_rows=[{"门店": "A", "营收": 100}],
        expected_columns=["门店", "营收"],
        policy=ComparePolicy(allow_observed_prefix_of_expected=True),
    )
    assert matched is True
    assert detail["reason"] == "matched"
