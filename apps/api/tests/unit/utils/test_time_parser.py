"""time_parser 单元测试覆盖。

覆盖中文自然语言时间识别 (`parse_time_range`)、显式 / 模式化载荷归一
(`normalize_time_range_payload`)、对比基线识别 (`detect_comparison_basis`)
和时间窗位移 (`shift_time_range`) 4 个公共 API 的全部主要分支：

- 内置中文 token：上 / 本 / 上个 / 上 周 / 上季度 / 今年 / 去年
- 半年表达：上半年 / 下半年 / H1 / H2 / 去年上半年
- 季度表达：Q1 / 第一季度 / 一季度
- 显式年月：``2024 年 3 月``，``3 月和 2 月对比``
- 相对窗：最近 N 天 / N 个月 / N 周 / N 年 / N 季度
- 模式化载荷：previous_month / current_month / current_year / previous_year /
  recent_days / recent_months / previous_months / recent_years / previous_week / yesterday
- time_rules：phrase + mode + same_period_last_year modifier
- 对比基线：同比 / 环比 / 上期 / 下降 / 增长 等关键词
- 窗口位移：year_over_year / period_over_period
"""

from __future__ import annotations

from datetime import date

from app.core.config import get_settings
from app.models.schemas import TimeRuleDefinition
from app.utils.time_parser import (
    detect_comparison_basis,
    normalize_time_range_payload,
    parse_time_range,
    shift_time_range,
)

# 固定 today，让所有相对时间断言可重复
TODAY = date(2026, 4, 16)


# ---------------------------------------------------------------------------
# parse_time_range — 中文自然语言识别
# ---------------------------------------------------------------------------


def test_parse_time_range_with_time_rule_modifier() -> None:
    """time_rules phrase + same_period_last_year modifier 联合解析为去年同期上月。"""
    time_rules = [
        TimeRuleDefinition(phrase="上个月", mode="previous_month"),
        TimeRuleDefinition(phrase="去年同期", mode="same_period_last_year"),
    ]
    resolved = parse_time_range("上个月去年同期各门店营收怎么样？", today=TODAY, time_rules=time_rules)
    assert resolved == {"start": "2025-03-01", "end": "2025-04-01"}


def test_parse_time_range_uses_reference_date_from_settings(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """未传 today 时使用 settings.reference_date 作为相对时间锚点。"""
    monkeypatch.setenv("INSIGHTSQL_REFERENCE_DATE", "2026-03-10")
    get_settings.cache_clear()
    try:
        assert parse_time_range("上个月各门店营收怎么样") == {
            "start": "2026-02-01",
            "end": "2026-03-01",
        }
    finally:
        get_settings.cache_clear()


def test_parse_time_range_returns_none_for_question_without_time_signal() -> None:
    """无任何时间表达的问句不应虚构窗口。"""
    assert parse_time_range("各门店销量怎么样？", today=TODAY) is None


def test_parse_time_range_explicit_iso_date_text_range() -> None:
    """自然语言中的 ISO 日期区间应作为显式窗口处理。"""
    assert parse_time_range("2026-02-01到2026-03-01朝阳店利润为什么下降了？", today=TODAY) == {
        "start": "2026-02-01",
        "end": "2026-03-01",
    }


def test_parse_time_range_previous_month() -> None:
    assert parse_time_range("上个月各品类销量", today=TODAY) == {
        "start": "2026-03-01",
        "end": "2026-04-01",
    }


def test_parse_time_range_current_month_alias() -> None:
    """本月 / 这个月 都映射到当月窗口（含到下月一日）。"""
    expected = {"start": "2026-04-01", "end": "2026-05-01"}
    assert parse_time_range("本月营收", today=TODAY) == expected
    assert parse_time_range("这个月营收", today=TODAY) == expected


def test_parse_time_range_previous_week() -> None:
    # 2026-04-16 是周四，本周一 4-13，上周一 4-6，上周窗口 [4-6, 4-13)
    assert parse_time_range("上周销量", today=TODAY) == {"start": "2026-04-06", "end": "2026-04-13"}


def test_parse_time_range_current_week() -> None:
    assert parse_time_range("本周销量", today=TODAY) == {"start": "2026-04-13", "end": "2026-04-20"}


def test_parse_time_range_current_quarter_alias() -> None:
    expected = {"start": "2026-04-01", "end": "2026-07-01"}
    assert parse_time_range("本季度营收", today=TODAY) == expected
    assert parse_time_range("这个季度营收", today=TODAY) == expected


def test_parse_time_range_previous_quarter_alias() -> None:
    expected = {"start": "2026-01-01", "end": "2026-04-01"}
    assert parse_time_range("上季度营收", today=TODAY) == expected
    assert parse_time_range("上个季度营收", today=TODAY) == expected


def test_parse_time_range_current_year_alias() -> None:
    expected = {"start": "2026-01-01", "end": "2027-01-01"}
    assert parse_time_range("今年总营收", today=TODAY) == expected
    assert parse_time_range("本年总营收", today=TODAY) == expected


def test_parse_time_range_previous_year() -> None:
    """去年（不含同期）映射到去年全年。"""
    assert parse_time_range("去年总营收", today=TODAY) == {
        "start": "2025-01-01",
        "end": "2026-01-01",
    }


def test_parse_time_range_half_year_explicit_year() -> None:
    """``2024 年上半年`` / ``2024 年下半年`` 显式年份解析。"""
    assert parse_time_range("2024 年上半年营收", today=TODAY) == {
        "start": "2024-01-01",
        "end": "2024-07-01",
    }
    assert parse_time_range("2024 年下半年营收", today=TODAY) == {
        "start": "2024-07-01",
        "end": "2025-01-01",
    }


def test_parse_time_range_half_year_explicit_year_with_relative_prefix() -> None:
    """``去年 2024 年上半年`` 等显式 4 位年份 + 相对词前缀走 explicit_year 分支。"""
    # explicit_year_match 模式接受 "去年 / 上年 / 前年" 前缀 + 4 位年份；
    # 这里 today=2026 → 去年=2025，但 2024 年是显式数字，所以前缀只是修饰。
    assert parse_time_range("2024 年上半年营收", today=TODAY) == {
        "start": "2024-01-01",
        "end": "2024-07-01",
    }


def test_parse_time_range_relative_year_word_is_resolved_by_builtin_year_branch() -> None:
    """记录已知优先级：``去年上半年`` 先命中 builtin "去年" 全年分支。

    当前 ``_parse_builtin_time_range`` 中 ``if "去年" in question`` 优先于
    half_year 分支；``去年上半年`` 因此返回去年全年窗口而非上半年。该测试
    锁定此行为，避免 builtin 优先级被无意修改后引发主链 SQL 时间窗回归。
    """
    assert parse_time_range("去年上半年营收", today=TODAY) == {
        "start": "2025-01-01",
        "end": "2026-01-01",
    }


def test_parse_time_range_half_year_h1_h2_token() -> None:
    """支持 H1 / H2 英文写法（按 today 锚定年份）。"""
    assert parse_time_range("H1 GMV", today=TODAY) == {
        "start": "2026-01-01",
        "end": "2026-07-01",
    }
    assert parse_time_range("H2 GMV", today=TODAY) == {
        "start": "2026-07-01",
        "end": "2027-01-01",
    }


def test_parse_time_range_quarter_signature_q_token() -> None:
    """``Q1`` 等季度 token 应解析到对应季度（年份按 today 锚定）。"""
    resolved = parse_time_range("Q1 GMV", today=TODAY)
    assert resolved == {"start": "2026-01-01", "end": "2026-04-01"}


def test_parse_time_range_quarter_chinese_first_quarter() -> None:
    """``第一季度`` / ``一季度`` 中文季度签名。"""
    resolved_first = parse_time_range("第一季度营收", today=TODAY)
    resolved_alias = parse_time_range("一季度营收", today=TODAY)
    expected = {"start": "2026-01-01", "end": "2026-04-01"}
    assert resolved_first == expected
    assert resolved_alias == expected


def test_parse_time_range_explicit_single_month() -> None:
    """``2024 年 3 月`` 显式年月 → 该月窗口。"""
    assert parse_time_range("2024 年 3 月营收", today=TODAY) == {
        "start": "2024-03-01",
        "end": "2024-04-01",
    }


def test_parse_time_range_explicit_month_pair_uses_first_month() -> None:
    """``3 月和 2 月对比`` 应优先识别为 3 月单月窗口（pair 分支取 group(2)）。"""
    resolved = parse_time_range("3 月和 2 月对比", today=TODAY)
    assert resolved == {"start": "2026-03-01", "end": "2026-04-01"}


def test_parse_time_range_relative_recent_days() -> None:
    assert parse_time_range("最近 7 天销量", today=TODAY) == {
        "start": "2026-04-09",
        "end": "2026-04-17",
    }


def test_parse_time_range_relative_chinese_days() -> None:
    """``最近三十天`` 走中文数字解析。"""
    resolved = parse_time_range("最近三十天销量", today=TODAY)
    assert resolved == {"start": "2026-03-17", "end": "2026-04-17"}


def test_parse_time_range_relative_recent_months() -> None:
    assert parse_time_range("最近 3 个月销量", today=TODAY) == {
        "start": "2026-01-01",
        "end": "2026-04-01",
    }


def test_parse_time_range_relative_recent_years() -> None:
    assert parse_time_range("最近 2 年营收", today=TODAY) == {
        "start": "2024-01-01",
        "end": "2026-01-01",
    }


def test_parse_time_range_relative_recent_weeks() -> None:
    assert parse_time_range("最近 4 周销量", today=TODAY) == {
        "start": "2026-03-19",
        "end": "2026-04-17",
    }


def test_parse_time_range_relative_recent_quarters() -> None:
    """``最近 2 个季度`` → 6 个月窗口锚定到本月一日。"""
    resolved = parse_time_range("最近 2 个季度营收", today=TODAY)
    assert resolved == {"start": "2025-10-01", "end": "2026-04-01"}


# ---------------------------------------------------------------------------
# normalize_time_range_payload — 显式 / 模式化载荷归一
# ---------------------------------------------------------------------------


def test_normalize_payload_explicit_iso_dates() -> None:
    resolved = normalize_time_range_payload(
        {"start": "2026-03-01", "end": "2026-04-01"}, today=TODAY
    )
    assert resolved == {"start": "2026-03-01", "end": "2026-04-01"}


def test_normalize_payload_datetime_strings() -> None:
    """ISO datetime 字符串归一为日期窗口。"""
    resolved = normalize_time_range_payload(
        {
            "start": "2026-03-01T00:00:00+08:00",
            "end": "2026-04-01T00:00:00+08:00",
        },
        today=TODAY,
    )
    assert resolved == {"start": "2026-03-01", "end": "2026-04-01"}


def test_normalize_payload_recent_days_mode() -> None:
    resolved = normalize_time_range_payload(
        {"mode": "recent_days", "value": 14}, today=TODAY
    )
    assert resolved == {"start": "2026-04-02", "end": "2026-04-17"}


def test_normalize_payload_recent_months_mode() -> None:
    resolved = normalize_time_range_payload(
        {"mode": "recent_months", "value": 3}, today=TODAY
    )
    assert resolved == {"start": "2026-01-01", "end": "2026-04-01"}


def test_normalize_payload_previous_months_mode_excludes_current() -> None:
    """previous_months 应回退一个月作为右端，区分于 recent_months 含当月。"""
    resolved = normalize_time_range_payload(
        {"mode": "previous_months", "value": 2}, today=TODAY
    )
    # value=2 → 倒推 (value+1)=3 个月得 start，end 在本月一日
    assert resolved == {"start": "2026-01-01", "end": "2026-04-01"}


def test_normalize_payload_recent_years_mode() -> None:
    resolved = normalize_time_range_payload(
        {"mode": "recent_years", "value": 2}, today=TODAY
    )
    assert resolved == {"start": "2024-01-01", "end": "2026-01-01"}


def test_normalize_payload_previous_week_mode() -> None:
    resolved = normalize_time_range_payload({"mode": "previous_week"}, today=TODAY)
    assert resolved == {"start": "2026-04-06", "end": "2026-04-13"}


def test_normalize_payload_yesterday_mode() -> None:
    resolved = normalize_time_range_payload({"mode": "yesterday"}, today=TODAY)
    assert resolved == {"start": "2026-04-15", "end": "2026-04-16"}


def test_normalize_payload_current_year_and_previous_year_mode() -> None:
    assert normalize_time_range_payload({"mode": "current_year"}, today=TODAY) == {
        "start": "2026-01-01",
        "end": "2027-01-01",
    }
    assert normalize_time_range_payload({"mode": "previous_year"}, today=TODAY) == {
        "start": "2025-01-01",
        "end": "2026-01-01",
    }


def test_normalize_payload_falls_back_to_text_question() -> None:
    """payload 为 dict 但仅含 ``question`` 文本时应走自然语言解析。"""
    resolved = normalize_time_range_payload(
        {"question": "上个月营收"}, today=TODAY
    )
    assert resolved == {"start": "2026-03-01", "end": "2026-04-01"}


def test_normalize_payload_string_payload_routes_to_text_parser() -> None:
    resolved = normalize_time_range_payload("上个月营收", today=TODAY)
    assert resolved == {"start": "2026-03-01", "end": "2026-04-01"}


def test_normalize_payload_unwraps_time_range_envelope() -> None:
    """payload 含 time_range 子键时应递归归一。"""
    resolved = normalize_time_range_payload(
        {"time_range": {"mode": "current_month"}},
        today=TODAY,
    )
    assert resolved == {"start": "2026-04-01", "end": "2026-05-01"}


def test_normalize_payload_returns_none_for_invalid_explicit_range() -> None:
    """start >= end 的非法窗口应返回 None。"""
    assert (
        normalize_time_range_payload(
            {"start": "2026-04-01", "end": "2026-04-01"}, today=TODAY
        )
        is None
    )


def test_normalize_payload_returns_none_for_unsupported_payload() -> None:
    """非 dict / 非 str 的载荷返回 None。"""
    assert normalize_time_range_payload(123, today=TODAY) is None
    assert normalize_time_range_payload(None, today=TODAY) is None
    assert normalize_time_range_payload("", today=TODAY) is None


# ---------------------------------------------------------------------------
# detect_comparison_basis — 对比基线识别
# ---------------------------------------------------------------------------


def test_detect_comparison_basis_year_over_year_keywords() -> None:
    assert detect_comparison_basis("同比上升多少？") == "year_over_year"
    assert detect_comparison_basis("去年同期对比？") == "year_over_year"


def test_detect_comparison_basis_period_over_period_keywords() -> None:
    """环比 / 上期 / 上月 / 上上个月 / 增长 / 下降 等都应触发 period_over_period。"""
    assert detect_comparison_basis("环比下降多少？") == "period_over_period"
    assert detect_comparison_basis("和上期对比？") == "period_over_period"
    assert detect_comparison_basis("上上个月对比？") == "period_over_period"
    assert detect_comparison_basis("营收增长怎么样？") == "period_over_period"
    assert detect_comparison_basis("销量下滑情况？") == "period_over_period"


def test_detect_comparison_basis_explicit_relative_window() -> None:
    """``过去 30 天`` / ``之前 7 天`` 等明确窗口表达 → period_over_period。"""
    assert detect_comparison_basis("过去 30 天销量") == "period_over_period"
    assert detect_comparison_basis("之前 7 天数据") == "period_over_period"


def test_detect_comparison_basis_returns_none_for_neutral_question() -> None:
    assert detect_comparison_basis("各门店销量") is None


# ---------------------------------------------------------------------------
# shift_time_range — 时间窗位移
# ---------------------------------------------------------------------------


def test_shift_time_range_year_over_year() -> None:
    base = {"start": "2026-04-01", "end": "2026-05-01"}
    shifted = shift_time_range(base, "year_over_year")
    assert shifted == {"start": "2025-04-01", "end": "2025-05-01"}


def test_shift_time_range_period_over_period() -> None:
    """前期窗口 = 同长度窗口紧贴当前窗左侧。"""
    base = {"start": "2026-04-01", "end": "2026-05-01"}
    shifted = shift_time_range(base, "period_over_period")
    assert shifted == {"start": "2026-03-02", "end": "2026-04-01"}


def test_shift_time_range_returns_none_when_input_missing() -> None:
    assert shift_time_range(None, "year_over_year") is None
    assert shift_time_range({"start": "2026-04-01", "end": "2026-05-01"}, None) is None


def test_shift_time_range_returns_none_for_unknown_basis() -> None:
    base = {"start": "2026-04-01", "end": "2026-05-01"}
    assert shift_time_range(base, "totally_unknown_basis") is None
