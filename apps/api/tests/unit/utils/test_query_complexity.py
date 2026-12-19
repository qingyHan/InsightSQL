"""query_complexity 启发式打分单元测试。

`estimate_nl_complexity` 是 model router / SQL generator 的复杂度分流入口；
本测试覆盖各打分分支与 L1/L2/L3 段位划分。
"""

from __future__ import annotations

from app.utils.query_complexity import estimate_nl_complexity


def test_short_simple_question_lands_in_l1() -> None:
    """短问题 / 无 metric / 无 dimension / 无 filter / 普通词汇 → L1。"""
    result = estimate_nl_complexity("各门店销量")
    assert result["score"] == 0
    assert result["band"] == "L1"
    assert result["reasons"] == []


def test_long_question_adds_long_question_reason() -> None:
    """超过 48 字符触发 long_question。"""
    long_question = "请帮我看一下" * 10  # 60 chars
    result = estimate_nl_complexity(long_question)
    assert "long_question" in result["reasons"]
    assert result["score"] >= 1


def test_multi_metric_pushes_score_up() -> None:
    """metric_count > 1 触发 multi_metric。"""
    result = estimate_nl_complexity("各品类销量", metric_count=2)
    assert "multi_metric" in result["reasons"]


def test_multi_dimension_pushes_score_up() -> None:
    result = estimate_nl_complexity("各品类销量", dimension_count=3)
    assert "multi_dimension" in result["reasons"]


def test_filter_count_pushes_score_up() -> None:
    result = estimate_nl_complexity("各品类销量", filter_count=2)
    assert "has_filters" in result["reasons"]


def test_tough_lexicon_token_triggers_high_complexity() -> None:
    """``同比``、``环比``、``窗口函数`` 等 tough token 触发 tough_lexicon。"""
    for token in ("同比涨跌", "环比变化", "使用窗口函数", "子查询嵌套", "去重统计"):
        result = estimate_nl_complexity(token)
        assert "tough_lexicon" in result["reasons"], f"token {token!r} should trigger tough_lexicon"


def test_heavy_intent_adds_score() -> None:
    """intent reason / anomaly 触发 heavy_intent。"""
    assert "heavy_intent" in estimate_nl_complexity("销量为什么", intent="reason")["reasons"]
    assert "heavy_intent" in estimate_nl_complexity("销量异常", intent="anomaly")["reasons"]


def test_l2_band_at_score_two() -> None:
    """验证 score=2 会归入 L2。"""
    result = estimate_nl_complexity("各品类销量", metric_count=2, dimension_count=2)
    assert result["score"] == 2
    assert result["band"] == "L2"


def test_l3_band_at_score_four() -> None:
    """累积 ≥4 分 → L3。"""
    result = estimate_nl_complexity(
        "各门店窗口函数同比下钻销量分析",  # tough_lexicon (×1, only first match counted)
        metric_count=3,  # multi_metric
        dimension_count=2,  # multi_dimension
        filter_count=1,  # has_filters
    )
    assert result["score"] >= 4
    assert result["band"] == "L3"


def test_score_does_not_double_count_same_tough_token() -> None:
    """tough_lexicon 在多个 token 命中时仍只 +1（``any`` 短路）。"""
    # 包含两个 tough token，但 score 只 +1 来自 tough_lexicon 本身
    result = estimate_nl_complexity("同比环比对比")
    assert result["reasons"].count("tough_lexicon") == 1


def test_question_is_stripped_before_length_check() -> None:
    """前后空白被 strip，避免误判 long_question。"""
    short_with_padding = "  销量  "
    result = estimate_nl_complexity(short_with_padding)
    assert "long_question" not in result["reasons"]
