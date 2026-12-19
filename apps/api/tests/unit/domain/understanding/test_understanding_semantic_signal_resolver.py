"""理解 semantic signal resolver 测试。

覆盖 metric/dimension 信号、同义词 hint、intent ranking/time 采集和显式依赖注入。"""

from __future__ import annotations

from typing import Any

from app.application.understanding.service import UnderstandingService
from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.domain.understanding.semantic_signal_resolver import UnderstandingSemanticSignalResolver
from app.models.enums import IntentType
from app.models.schemas import (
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
                display_name="营收",
                synonyms=["销售额", "营业额"],
                default_time_column="order_date",
            ),
            SemanticMetricDefinition(
                name="库存量",
                expression="SUM(stock_qty)",
                source_table="inventory",
                display_name="库存量",
                synonyms=["库存"],
            ),
        ],
        dimensions=[
            SemanticDimensionDefinition(
                name="门店",
                source_table="dim_store",
                column="store_name",
                display_name="门店",
                synonyms=["店铺"],
            ),
            SemanticDimensionDefinition(
                name="区域",
                source_table="dim_region",
                column="region_name",
                display_name="区域",
                synonyms=["大区"],
            ),
        ],
        default_entity_table="sales",
    )


def test_metric_signal_bundle_extracts_direct_metric_and_metric_filter() -> None:
    service = UnderstandingService()

    bundle = service.semantic_signal_resolver.build_metric_signal_bundle(
        "各门店营收超过3万",
        _semantic_config(),
    )

    assert bundle["metrics"] == ["营收"]
    assert bundle["metric_candidate_source"] == "direct"
    assert [(item.metric_name, item.operator, item.value) for item in bundle["metric_filters"]] == [
        ("营收", ">", 30000)
    ]


def test_metric_signal_bundle_exposes_synonym_hint_without_forcing_slot() -> None:
    service = UnderstandingService()

    bundle = service.semantic_signal_resolver.build_metric_signal_bundle(
        "各店铺销售额是多少",
        _semantic_config(),
    )

    assert bundle["metrics"] == []
    assert bundle["metric_synonym_hints"] == ["营收"]
    assert bundle["metric_candidate_source"] == "synonym_hint_only"


def test_dimension_signal_bundle_excludes_metric_spans_and_accepts_direct_dimension() -> None:
    service = UnderstandingService()
    semantic = _semantic_config()
    metric_bundle = service.semantic_signal_resolver.build_metric_signal_bundle(
        "各门店营收超过3万",
        semantic,
    )

    bundle = service.semantic_signal_resolver.build_dimension_signal_bundle(
        "各门店营收超过3万",
        semantic,
        excluded_spans=metric_bundle["metric_spans"],
    )

    assert bundle["dimensions"] == ["门店"]
    assert bundle["dimension_candidate_source"] == "direct"


def test_collect_heuristic_signals_returns_grounded_intent_ranking_and_time() -> None:
    service = UnderstandingService()

    signals = service.semantic_signal_resolver.collect_heuristic_signals(
        "2026年3月各门店营收排名前三",
        _semantic_config(),
    )

    assert signals["metrics"] == ["营收"]
    assert signals["dimensions"] == ["门店"]
    assert signals["intent"] == IntentType.RANKING
    assert signals["result_limit"] == 3
    assert signals["time_range"] == {"start": "2026-03-01", "end": "2026-04-01"}


def test_semantic_signal_resolver_can_use_explicit_dependencies_without_owner() -> None:
    class FakeSemanticEvidenceService:
        def build_business_term_trace_map(self, *_args: Any, **_kwargs: Any) -> dict[str, list[str]]:
            return {}

        def build_match_trace(
            self,
            _question: str,
            _items: list[Any],
            *,
            source_type: str,
            business_term_map: dict[str, list[str]] | None = None,
        ) -> list[dict[str, Any]]:
            del business_term_map
            canonical_name = "营收" if source_type == "metric" else "门店"
            return [
                {
                    "canonical_name": canonical_name,
                    "start_index": 0,
                    "end_index": 2,
                    "match_source": "name",
                }
            ]

        def resolve_candidates_from_trace(
            self,
            match_trace: list[dict[str, Any]],
            *,
            excluded_spans: list[tuple[int, int]] | None = None,
            include_sources: set[str] | None = None,
        ) -> tuple[list[str], list[tuple[int, int]]]:
            del excluded_spans
            names = [
                str(item["canonical_name"])
                for item in match_trace
                if str(item.get("match_source") or "") in set(include_sources or [])
            ]
            return names, [(0, 2)] if names else []

    class FakeEvidenceResolver(UnderstandingEvidenceResolver):
        def extract_result_limit(self, _question: str) -> int | None:
            return 5

    class FakeIntentDetectionPolicy:
        def detect_with_trace(self, _question: str) -> tuple[IntentType, list[dict[str, Any]]]:
            return IntentType.RANKING, []

    resolver = UnderstandingSemanticSignalResolver(
        semantic_evidence_service=FakeSemanticEvidenceService(),
        evidence_resolver=FakeEvidenceResolver(),
        intent_detection_policy=FakeIntentDetectionPolicy(),
    )

    signals = resolver.collect_heuristic_signals("最近30天各门店营收排名", _semantic_config())

    assert signals["metrics"] == ["营收"]
    assert signals["dimensions"] == ["门店"]
    assert signals["result_limit"] == 5
    assert signals["ranking_order"] == "desc"
