"""理解时间解析策略测试。

覆盖时间证据识别、LLM time range 准入、heuristic 优先、时间澄清和假设文本。"""

from __future__ import annotations

from app.domain.understanding.time_resolver import UnderstandingTimeResolver
from app.models.enums import IntentType
from app.models.schemas import StructuredQueryRequest


def test_question_has_time_evidence_from_explicit_range_and_comparison() -> None:
    resolver = UnderstandingTimeResolver()

    assert resolver.question_has_time_evidence("2026年3月营收是多少")
    assert resolver.question_has_time_evidence("营收同比下降了吗")
    assert not resolver.question_has_time_evidence("营收是多少")


def test_llm_time_range_allowed_only_with_evidence_context_or_override() -> None:
    resolver = UnderstandingTimeResolver()
    request_without_time = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收是多少",
        metrics=["营收"],
    )
    request_with_time = request_without_time.model_copy(
        update={"time_range": {"start": "2026-03-01", "end": "2026-04-01"}}
    )

    assert not resolver.llm_time_range_allowed(request_without_time, question_text=None)
    assert resolver.llm_time_range_allowed(request_without_time, question_text="上个月营收是多少")
    assert resolver.llm_time_range_allowed(request_with_time, question_text=None)
    assert resolver.llm_time_range_allowed(
        request_without_time,
        question_text=None,
        overrides={"time_range": "上个月"},
    )
    assert resolver.llm_time_range_allowed(
        request_without_time,
        question_text=None,
        overrides={"time_range_start": "2026-03-01", "time_range_end": "2026-04-01"},
    )


def test_should_prefer_heuristic_time_range_when_deterministic_parser_disagrees() -> None:
    resolver = UnderstandingTimeResolver()
    heuristic_time_range = {"start": "2026-03-01", "end": "2026-04-01"}
    llm_time_range = {"start": "2026-03-01", "end": "2026-03-31"}

    assert resolver.should_prefer_heuristic_time_range(
        "2026年3月营收是多少",
        heuristic_time_range,
        llm_time_range,
        overrides={},
    )
    assert not resolver.should_prefer_heuristic_time_range(
        "营收是多少",
        heuristic_time_range,
        llm_time_range,
        overrides={},
    )
    assert not resolver.should_prefer_heuristic_time_range(
        "2026年3月营收是多少",
        heuristic_time_range,
        llm_time_range,
        overrides={"time_range": "上个月"},
    )


def test_question_requires_time_clarification_for_change_analysis_without_time() -> None:
    resolver = UnderstandingTimeResolver()
    trend_request = StructuredQueryRequest(
        intent_type=IntentType.TREND,
        source_question="营收趋势怎么样",
        metrics=["营收"],
    )
    reason_request = StructuredQueryRequest(
        intent_type=IntentType.REASON,
        source_question="营收为什么下降",
        metrics=["营收"],
    )
    overview_request = StructuredQueryRequest(
        intent_type=IntentType.OVERVIEW,
        source_question="营收是多少",
        metrics=["营收"],
    )

    assert resolver.question_requires_time_clarification("营收趋势怎么样", trend_request)
    assert resolver.question_requires_time_clarification("营收为什么下降", reason_request)
    assert not resolver.question_requires_time_clarification("营收是多少", overview_request)
    assert not resolver.question_requires_time_clarification("上个月营收趋势怎么样", trend_request)


def test_assumption_mentions_time_range() -> None:
    resolver = UnderstandingTimeResolver()

    assert resolver.assumption_mentions_time_range("时间范围按上个月处理")
    assert not resolver.assumption_mentions_time_range("指标按营收处理")
