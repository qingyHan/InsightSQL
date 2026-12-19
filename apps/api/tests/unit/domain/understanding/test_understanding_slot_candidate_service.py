"""理解 slot candidate 服务测试。

覆盖已有 heuristic evidence 复用和缺失 evidence 时的 semantic match 构建。"""

from __future__ import annotations

from app.domain.understanding.slot_candidate_service import UnderstandingSlotCandidateService
from app.models.schemas import (
    BusinessTermDefinition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticMetricDefinition,
)


def _semantic_config() -> SemanticConfig:
    return SemanticConfig(
        metrics=[
            SemanticMetricDefinition(
                name="营收",
                expression="SUM(net_sales)",
                source_table="sales",
                display_name="营业收入",
                synonyms=["销售额"],
            )
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_store",
                column="store_name",
                display_name="门店",
                synonyms=["店铺"],
            )
        ],
        business_terms=[
            BusinessTermDefinition(term="卖了多少", target_type="metric", target_name="营收")
        ],
    )


def _slot_arbitration() -> dict[str, dict[str, object]]:
    slots = (
        "metrics",
        "dimensions",
        "intent_type",
        "time_range",
        "business_object",
        "result_limit",
        "comparison_basis",
        "partition_dimensions",
        "ranking_order",
        "ranking_window_function",
        "drilldown_target",
        "aggregation_mode",
        "evidence_expectation",
        "filters",
        "metric_filters",
    )
    return {
        slot: {
            "heuristic_value": [slot],
            "llm_raw_value": [f"raw_{slot}"],
            "llm_normalized_value": [f"normalized_{slot}"],
            "llm_materialized_value": [f"materialized_{slot}"],
            "final_value": [f"final_{slot}"],
            "decision_source": "llm_candidate",
            "resolution_code": "llm_selected",
        }
        for slot in slots
    }


def _slot_confidence(
    slot_arbitration: dict[str, dict[str, object]],
) -> dict[str, dict[str, object]]:
    return {slot: {"score": 0.92, "reasons": []} for slot in slot_arbitration}


def test_slot_candidate_service_reuses_existing_heuristic_evidence() -> None:
    service = UnderstandingSlotCandidateService()
    slot_arbitration = _slot_arbitration()
    metric_matches = [
        {
            "slot_type": "metric",
            "canonical_name": "营收",
            "matched_term": "销售额",
            "match_source": "synonym",
            "start_index": 0,
            "end_index": 3,
            "term_length": 3,
        }
    ]

    candidates = service.build_candidate_views(
        "销售额是多少",
        _semantic_config(),
        slot_arbitration=slot_arbitration,
        slot_confidence=_slot_confidence(slot_arbitration),
        heuristic_evidence={"metric_matches": metric_matches, "dimension_matches": []},
    )

    assert candidates["metrics"]["heuristic_matches"] is metric_matches
    assert candidates["metrics"]["final_value"] == ["final_metrics"]
    assert candidates["metrics"]["confidence"] == 0.92
    assert candidates["dimensions"]["heuristic_matches"] == []


def test_slot_candidate_service_builds_semantic_matches_when_evidence_missing() -> None:
    service = UnderstandingSlotCandidateService()
    slot_arbitration = _slot_arbitration()

    candidates = service.build_candidate_views(
        "各门店销售额",
        _semantic_config(),
        slot_arbitration=slot_arbitration,
        slot_confidence=_slot_confidence(slot_arbitration),
    )

    metric_match_sources = {
        item["match_source"] for item in candidates["metrics"]["heuristic_matches"]
    }
    dimension_match_names = {
        item["canonical_name"] for item in candidates["dimensions"]["heuristic_matches"]
    }

    assert "synonym" in metric_match_sources
    assert dimension_match_names == {"门店"}
