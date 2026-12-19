"""语义证据服务测试。

覆盖业务术语 trace、同义词 evidence 和候选解析。"""

from __future__ import annotations

from app.domain.semantic.evidence_service import SemanticEvidenceService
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
                synonyms=["销售额", "收入"],
            ),
            SemanticMetricDefinition(
                name="毛利",
                expression="SUM(gross_profit)",
                source_table="sales",
                display_name="毛利",
                synonyms=["利润"],
            ),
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
            BusinessTermDefinition(term="卖了多少", target_type="metric", target_name="营收"),
            BusinessTermDefinition(term="卖了多少", target_type="metric", target_name="营收"),
            BusinessTermDefinition(term="挣钱", target_type="metric", target_name="毛利"),
            BusinessTermDefinition(term="门店", target_type="dimension", target_name="门店"),
            BusinessTermDefinition(term="未知", target_type="metric", target_name="不存在"),
        ],
    )


def test_build_business_term_trace_map_filters_and_deduplicates_terms() -> None:
    service = SemanticEvidenceService()

    result = service.build_business_term_trace_map(
        _semantic_config(),
        target_type="metric",
        allowed_names={"营收", "毛利"},
    )

    assert result == {"营收": ["卖了多少"], "毛利": ["挣钱"]}


def test_build_match_trace_records_direct_synonym_and_business_term_evidence() -> None:
    service = SemanticEvidenceService()
    semantic = _semantic_config()

    trace = service.build_match_trace(
        "各门店销售额和卖了多少",
        semantic.metrics,
        source_type="metric",
        business_term_map=service.build_business_term_trace_map(
            semantic,
            target_type="metric",
            allowed_names={"营收", "毛利"},
        ),
    )

    assert [
        (item["canonical_name"], item["matched_term"], item["match_source"])
        for item in trace
    ] == [
        ("营收", "销售额", "synonym"),
        ("营收", "卖了多少", "business_term"),
    ]
    assert trace[0]["slot_type"] == "metric"
    assert trace[0]["start_index"] < trace[0]["end_index"]


def test_resolve_candidates_from_trace_respects_source_filter_and_overlap() -> None:
    service = SemanticEvidenceService()
    trace = [
        {
            "canonical_name": "营收",
            "match_source": "synonym",
            "start_index": 2,
            "end_index": 5,
        },
        {
            "canonical_name": "营业收入",
            "match_source": "display_name",
            "start_index": 2,
            "end_index": 6,
        },
        {
            "canonical_name": "门店",
            "match_source": "name",
            "start_index": 0,
            "end_index": 2,
        },
    ]

    candidates, spans = service.resolve_candidates_from_trace(
        trace,
        include_sources={"name", "display_name"},
    )

    assert candidates == ["营业收入", "门店"]
    assert spans == [(2, 6), (0, 2)]
