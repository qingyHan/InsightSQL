"""理解 trace 序列化服务测试。

覆盖 summary、heuristic projection/signals 和 slot arbitration trace views 序列化。"""

from __future__ import annotations

from app.domain.understanding.trace_serialization_service import (
    UnderstandingTraceSerializationService,
)
from app.models.enums import IntentType
from app.models.schemas import MetricFilterCondition, StructuredQueryRequest


def test_build_summary_includes_filters_limit_and_window_ranking_context() -> None:
    service = UnderstandingTraceSerializationService()
    request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        business_object="orders",
        metrics=["total_revenue"],
        dimensions=["store_name"],
        time_range={"start": "2026-01-01", "end": "2026-02-01"},
        metric_filters=[
            MetricFilterCondition(
                metric_name="total_revenue",
                operator=">",
                value=1000,
            )
        ],
        result_limit=3,
        partition_dimensions=["region_name"],
        ranking_window_function="dense_rank",
    )

    summary = service.build_summary(request)

    assert "orders" in summary
    assert "total_revenue" in summary
    assert "1 个指标阈值条件" in summary
    assert "结果数量限制为前 3 条" in summary
    assert "按 region_name 分组内排名" in summary
    assert "按密集名次处理" in summary


def test_dump_heuristic_projection_serializes_intent_and_metric_filters() -> None:
    service = UnderstandingTraceSerializationService()

    payload = service.dump_heuristic_projection(
        {
            "intent_type": IntentType.COMPARISON,
            "business_object": "orders",
            "metrics": ["total_revenue"],
            "dimensions": ["store_name"],
            "time_range": {"start": "2026-01-01", "end": "2026-02-01"},
            "metric_filters": [
                MetricFilterCondition(
                    metric_name="growth_rate",
                    operator=">",
                    value="previous_period",
                )
            ],
            "partition_dimensions": ["region_name"],
            "assumptions": ["启发式投影"],
        }
    )

    assert payload["intent_type"] == "comparison"
    assert payload["metric_filters"] == [
        {"metric_name": "growth_rate", "operator": ">", "value": "previous_period"}
    ]
    assert payload["time_range"] == {"start": "2026-01-01", "end": "2026-02-01"}
    assert payload["partition_dimensions"] == ["region_name"]
    assert payload["assumptions"] == ["启发式投影"]


def test_dump_heuristic_signals_serializes_detected_intent_and_match_traces() -> None:
    service = UnderstandingTraceSerializationService()

    payload = service.dump_heuristic_signals(
        {
            "metrics": ["total_revenue"],
            "metric_spans": [(0, 2)],
            "metric_match_trace": [{"canonical_name": "total_revenue"}],
            "detected_intent": IntentType.RANKING,
            "intent": IntentType.RANKING,
            "time_range": {"start": "2026-01-01", "end": "2026-02-01"},
            "metric_filters": [
                MetricFilterCondition(
                    metric_name="total_revenue",
                    operator=">",
                    value=1000,
                )
            ],
        }
    )

    assert payload["detected_intent"] == "ranking"
    assert payload["intent"] == "ranking"
    assert payload["metric_spans"] == [[0, 2]]
    assert payload["metric_match_trace"] == [{"canonical_name": "total_revenue"}]
    assert payload["metric_filters"] == [
        {"metric_name": "total_revenue", "operator": ">", "value": 1000}
    ]


def test_trace_views_are_serialized_from_slot_arbitration() -> None:
    service = UnderstandingTraceSerializationService()
    slot_arbitration = {
        "metrics": {
            "slot": "metrics",
            "heuristic_value": ["revenue"],
            "llm_raw_value": ["sales"],
            "llm_normalized_value": ["revenue"],
            "llm_materialized_value": ["revenue"],
            "final_value": ["revenue"],
            "resolution_code": "match",
        },
        "dimensions": {
            "slot": "dimensions",
            "heuristic_value": ["region"],
            "llm_raw_value": ["store"],
            "llm_normalized_value": ["store"],
            "llm_materialized_value": ["store"],
            "final_value": ["store"],
            "resolution_code": "replace_llm_preferred",
        },
        "intent_type": {"heuristic_value": "overview", "final_value": "overview"},
        "time_range": {"heuristic_value": None, "final_value": None},
        "business_object": {"heuristic_value": None, "final_value": None},
        "result_limit": {"heuristic_value": None, "final_value": None},
        "partition_dimensions": {"heuristic_value": [], "final_value": []},
        "ranking_order": {"heuristic_value": None, "final_value": None},
        "ranking_window_function": {"heuristic_value": None, "final_value": None},
        "filters": {"heuristic_value": [], "final_value": []},
        "metric_filters": {"heuristic_value": [], "final_value": []},
    }

    field_trace = service.build_field_level_trace(
        slot_arbitration=slot_arbitration,
        metric_matches=[{"canonical_name": "revenue"}],
        dimension_matches=[{"canonical_name": "store"}],
    )
    conflict_trace = service.build_conflict_trace(slot_arbitration)
    arbitration_trace = service.build_arbitration_trace(slot_arbitration)

    assert field_trace["metrics"]["heuristic_matches"] == [{"canonical_name": "revenue"}]
    assert field_trace["dimensions"]["final_value"] == ["store"]
    assert conflict_trace == [
        {
            "slot": "dimensions",
            "heuristic_value": ["region"],
            "llm_candidate": ["store"],
            "llm_validated_value": ["store"],
            "llm_materialized_value": ["store"],
            "final_value": ["store"],
            "resolution": "final_value_selected",
            "resolution_code": "replace_llm_preferred",
        }
    ]
    assert len(arbitration_trace) == len(slot_arbitration)
