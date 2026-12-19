"""理解 scalar slot 仲裁服务测试。

覆盖 LLM scalar 采纳/拒绝、share-of-total 保护、隐式 top1 和排序聚合降级拦截。"""

from __future__ import annotations

from app.domain.understanding.scalar_arbitration_service import (
    UnderstandingScalarArbitrationService,
)
from app.models.enums import IntentType
from app.models.schemas import StructuredQueryRequest


def test_adopt_llm_slot_fills_empty_scalar_when_confidence_is_sufficient() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest()
    llm_request = StructuredQueryRequest(result_limit=10)

    adopted = service.adopt_llm_slot(
        merged,
        llm_request,
        "result_limit",
        assumption_text="LLM 融合理解补充了结果数量约束",
        slot_confidence=0.55,
    )

    assert adopted is True
    assert merged.result_limit == 10
    assert merged.assumptions == ["LLM 融合理解补充了结果数量约束"]


def test_apply_adopts_regular_scalar_slots() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest()
    llm_request = StructuredQueryRequest(business_object="sales", result_limit=10)

    service.apply(
        merged,
        llm_request,
        question_text="营收排名前十",
        overrides={},
        slot_confidence={
            "business_object": {"score": 0.9},
            "result_limit": {"score": 0.9},
        },
        signals_partitioned_ranking=False,
        explicitly_requests_single_ranking_result=False,
    )

    assert merged.business_object == "sales"
    assert merged.result_limit == 10
    assert "LLM 融合理解补充了业务主体" in merged.assumptions
    assert "LLM 融合理解补充了结果数量约束" in merged.assumptions


def test_apply_preserves_share_of_total_against_llm_truncation() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest(aggregation_mode="share_of_total")
    llm_request = StructuredQueryRequest(result_limit=5, aggregation_mode="aggregate")
    rejection_events: list[dict[str, str]] = []

    service.apply(
        merged,
        llm_request,
        question_text="各门店营收贡献占比",
        overrides={},
        slot_confidence={
            "result_limit": {"score": 0.99},
            "aggregation_mode": {"score": 0.99},
        },
        signals_partitioned_ranking=False,
        explicitly_requests_single_ranking_result=False,
        rejection_events=rejection_events,
    )

    assert merged.result_limit is None
    assert merged.aggregation_mode == "share_of_total"
    assert "贡献/构成问题需要保留父级内完整明细，已忽略 LLM 的排名截断槽位。" in (
        merged.assumptions
    )
    assert "用户问题表达为贡献/构成/占比分析，已忽略 LLM 的非占比聚合模式。" in (
        merged.assumptions
    )
    assert [event["reason"] for event in rejection_events] == [
        "share_of_total_ranking_truncation",
        "share_of_total_non_share_aggregation",
    ]


def test_apply_rejects_implicit_global_top_one() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest(intent_type=IntentType.RANKING, aggregation_mode="ranking")
    llm_request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        result_limit=1,
        ranking_order="desc",
        aggregation_mode="ranking",
    )
    rejection_events: list[dict[str, str]] = []

    service.apply(
        merged,
        llm_request,
        question_text="哪个门店营收最高",
        overrides={},
        slot_confidence={
            "result_limit": {"score": 0.99},
            "ranking_order": {"score": 0.99},
        },
        signals_partitioned_ranking=False,
        explicitly_requests_single_ranking_result=False,
        rejection_events=rejection_events,
    )

    assert merged.result_limit is None
    assert merged.ranking_order == "desc"
    assert "LLM 建议返回 Top1，但问题未显式要求单条结果，本次保留完整全局排序。" in (
        merged.assumptions
    )
    assert rejection_events == [
        {
            "slot": "result_limit",
            "reason": "implicit_global_top_one",
            "message": "LLM 建议返回 Top1，但问题未显式要求单条结果，本次保留完整全局排序。",
        }
    ]


def test_adopt_llm_slot_replaces_existing_scalar_only_when_confidence_is_high() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest(result_limit=5)
    low_confidence_llm = StructuredQueryRequest(result_limit=10)

    assert (
        service.adopt_llm_slot(
            merged,
            low_confidence_llm,
            "result_limit",
            assumption_text="ignored",
            slot_confidence=0.71,
        )
        is False
    )
    assert merged.result_limit == 5
    assert merged.assumptions == []

    assert (
        service.adopt_llm_slot(
            merged,
            low_confidence_llm,
            "result_limit",
            assumption_text="LLM 融合理解补充了结果数量约束",
            slot_confidence=0.72,
        )
        is True
    )
    assert merged.result_limit == 10
    assert merged.assumptions == ["LLM 融合理解补充了结果数量约束"]


def test_adopt_llm_slot_rejects_override_empty_and_same_values() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest(result_limit=5)

    assert (
        service.adopt_llm_slot(
            merged,
            StructuredQueryRequest(result_limit=10),
            "result_limit",
            override_present=True,
        )
        is False
    )
    assert (
        service.adopt_llm_slot(
            merged,
            StructuredQueryRequest(),
            "result_limit",
            slot_confidence=0.99,
        )
        is False
    )
    assert (
        service.adopt_llm_slot(
            merged,
            StructuredQueryRequest(result_limit=5),
            "result_limit",
            slot_confidence=0.99,
        )
        is False
    )
    assert merged.result_limit == 5


def test_adopt_llm_slot_clones_list_and_dict_values() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest()
    llm_request = StructuredQueryRequest(
        partition_dimensions=["门店"],
        time_range={"start": "2024-01-01", "end": "2024-02-01"},
    )

    assert service.adopt_llm_slot(
        merged,
        llm_request,
        "partition_dimensions",
        slot_confidence=0.99,
    )
    assert service.adopt_llm_slot(
        merged,
        llm_request,
        "time_range",
        slot_confidence=0.99,
    )
    assert merged.partition_dimensions == ["门店"]
    assert merged.partition_dimensions is not llm_request.partition_dimensions
    assert merged.time_range == {"start": "2024-01-01", "end": "2024-02-01"}
    assert merged.time_range is not llm_request.time_range


def test_time_range_rejection_reason_preserves_existing_range_first() -> None:
    service = UnderstandingScalarArbitrationService()
    request = StructuredQueryRequest(
        time_range={"start": "2024-01-01", "end": "2024-02-01"}
    )

    assert (
        service.time_range_rejection_reason(
            request,
            llm_time_range_allowed=False,
        )
        == "existing_time_range"
    )


def test_time_range_rejection_reason_rejects_missing_evidence() -> None:
    service = UnderstandingScalarArbitrationService()

    assert (
        service.time_range_rejection_reason(
            StructuredQueryRequest(),
            llm_time_range_allowed=False,
        )
        == "missing_evidence"
    )
    assert (
        service.time_range_rejection_reason(
            StructuredQueryRequest(),
            llm_time_range_allowed=True,
        )
        is None
    )


def test_question_requests_share_of_total_from_question_or_projection() -> None:
    service = UnderstandingScalarArbitrationService()

    assert service.question_requests_share_of_total("各门店营收贡献占比")
    assert service.question_requests_share_of_total(
        "各门店营收",
        {"aggregation_mode": "share_of_total"},
    )
    assert not service.question_requests_share_of_total("各门店营收排名")


def test_share_of_total_rejection_reason_blocks_ranking_truncation_slots() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest(aggregation_mode="share_of_total")
    llm_request = StructuredQueryRequest(
        result_limit=5,
        ranking_window_function="row_number",
        drilldown_target="品类",
    )

    for attr_name in {"result_limit", "ranking_window_function", "drilldown_target"}:
        assert (
            service.share_of_total_rejection_reason(
                attr_name,
                merged,
                llm_request,
                question_requests_share_of_total=True,
            )
            == "ranking_truncation"
        )
    assert (
        service.share_of_total_rejection_reason(
            "result_limit",
            merged,
            StructuredQueryRequest(),
            question_requests_share_of_total=True,
        )
        is None
    )
    assert (
        service.share_of_total_rejection_reason(
            "result_limit",
            merged,
            llm_request,
            question_requests_share_of_total=False,
        )
        is None
    )


def test_share_of_total_rejection_reason_blocks_non_share_aggregation_downgrade() -> None:
    service = UnderstandingScalarArbitrationService()

    assert (
        service.share_of_total_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="share_of_total"),
            StructuredQueryRequest(aggregation_mode="aggregate"),
            question_requests_share_of_total=True,
        )
        == "non_share_aggregation"
    )
    assert (
        service.share_of_total_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="share_of_total"),
            StructuredQueryRequest(aggregation_mode="share_of_total"),
            question_requests_share_of_total=True,
        )
        is None
    )


def test_implicit_top_one_rejection_reason_blocks_implicit_global_top_one() -> None:
    service = UnderstandingScalarArbitrationService()

    assert (
        service.implicit_top_one_rejection_reason(
            StructuredQueryRequest(intent_type=IntentType.RANKING),
            StructuredQueryRequest(intent_type=IntentType.RANKING, result_limit=1),
            signals_partitioned_ranking=False,
            requests_parent_limited_breakdown=False,
            explicitly_requests_single_ranking_result=False,
        )
        == "implicit_global_top_one"
    )


def test_implicit_top_one_rejection_reason_allows_explicit_or_partitioned_top_one() -> None:
    service = UnderstandingScalarArbitrationService()
    merged = StructuredQueryRequest(intent_type=IntentType.RANKING)
    llm_request = StructuredQueryRequest(intent_type=IntentType.RANKING, result_limit=1)

    assert (
        service.implicit_top_one_rejection_reason(
            merged,
            llm_request,
            signals_partitioned_ranking=False,
            requests_parent_limited_breakdown=False,
            explicitly_requests_single_ranking_result=True,
        )
        is None
    )
    assert (
        service.implicit_top_one_rejection_reason(
            merged,
            StructuredQueryRequest(
                intent_type=IntentType.RANKING,
                result_limit=1,
                partition_dimensions=["区域"],
            ),
            signals_partitioned_ranking=False,
            requests_parent_limited_breakdown=False,
            explicitly_requests_single_ranking_result=False,
        )
        is None
    )
    assert (
        service.implicit_top_one_rejection_reason(
            merged,
            llm_request,
            signals_partitioned_ranking=True,
            requests_parent_limited_breakdown=False,
            explicitly_requests_single_ranking_result=False,
        )
        is None
    )
    assert (
        service.implicit_top_one_rejection_reason(
            merged,
            llm_request,
            signals_partitioned_ranking=False,
            requests_parent_limited_breakdown=True,
            explicitly_requests_single_ranking_result=False,
        )
        is None
    )


def test_implicit_top_one_rejection_reason_ignores_non_top_one_or_non_ranking() -> None:
    service = UnderstandingScalarArbitrationService()

    assert (
        service.implicit_top_one_rejection_reason(
            StructuredQueryRequest(intent_type=IntentType.RANKING),
            StructuredQueryRequest(intent_type=IntentType.RANKING, result_limit=5),
            signals_partitioned_ranking=False,
            requests_parent_limited_breakdown=False,
            explicitly_requests_single_ranking_result=False,
        )
        is None
    )


def test_ranking_aggregation_rejection_reason_blocks_downgrade() -> None:
    service = UnderstandingScalarArbitrationService()

    assert (
        service.ranking_aggregation_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="ranking"),
            StructuredQueryRequest(aggregation_mode="aggregate"),
            has_explicit_ranking_evidence=True,
        )
        == "aggregation_downgrade"
    )
    assert (
        service.ranking_aggregation_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="ranking"),
            StructuredQueryRequest(aggregation_mode="auto"),
            has_explicit_ranking_evidence=True,
        )
        == "aggregation_downgrade"
    )


def test_ranking_aggregation_rejection_reason_allows_non_downgrade_cases() -> None:
    service = UnderstandingScalarArbitrationService()

    assert (
        service.ranking_aggregation_rejection_reason(
            "result_limit",
            StructuredQueryRequest(aggregation_mode="ranking"),
            StructuredQueryRequest(aggregation_mode="aggregate"),
            has_explicit_ranking_evidence=True,
        )
        is None
    )
    assert (
        service.ranking_aggregation_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="ranking"),
            StructuredQueryRequest(aggregation_mode="aggregate"),
            has_explicit_ranking_evidence=False,
        )
        is None
    )
    assert (
        service.ranking_aggregation_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="auto"),
            StructuredQueryRequest(aggregation_mode="aggregate"),
            has_explicit_ranking_evidence=True,
        )
        is None
    )
    assert (
        service.ranking_aggregation_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="ranking"),
            StructuredQueryRequest(aggregation_mode="ranking"),
            has_explicit_ranking_evidence=True,
        )
        is None
    )
    assert (
        service.implicit_top_one_rejection_reason(
            StructuredQueryRequest(intent_type=IntentType.OVERVIEW),
            StructuredQueryRequest(intent_type=IntentType.OVERVIEW, result_limit=1),
            signals_partitioned_ranking=False,
            requests_parent_limited_breakdown=False,
            explicitly_requests_single_ranking_result=False,
        )
        is None
    )
    assert (
        service.share_of_total_rejection_reason(
            "aggregation_mode",
            StructuredQueryRequest(aggregation_mode="auto"),
            StructuredQueryRequest(aggregation_mode="aggregate"),
            question_requests_share_of_total=True,
        )
        is None
    )
