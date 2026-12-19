from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.application.datasource.metadata_profile import MetadataProfileService
from app.application.datasource.service import DatasourceService
from app.application.semantic.service import SemanticService
from app.models.semantic_schemas import (
    BusinessTermDefinition,
    SemanticConfig,
    SemanticDimensionDefinition,
    SemanticDimensionSuggestion,
    SemanticMetricDefinition,
    SemanticMetricSuggestion,
    SemanticSuggestionRead,
    TimeRuleDefinition,
)


class SemanticSuggestionService:
    NAME_HINTS = {
        "store_name": ("门店", ["店铺"]),
        "category_name": ("品类", ["分类", "类目"]),
        "channel_name": ("渠道", ["来源渠道"]),
        "customer_level": ("客户等级", ["会员等级"]),
        "order_date": ("日期", ["下单日期", "时间"]),
        "order_amount": ("营收", ["销售额", "营业额", "收入"]),
        "gross_profit": ("毛利", ["利润"]),
        "stock_qty": ("库存量", ["库存"]),
        "spend_amount": ("投放成本", ["成本", "花费"]),
        "ticket_count": ("工单量", ["工单数"]),
        "issue_type": ("问题类型", ["工单类型"]),
    }

    def __init__(self) -> None:
        self.profile_service = MetadataProfileService()
        self.semantic_service = SemanticService()
        self.datasource_service = DatasourceService()

    def build(self, db: Session, datasource_id: str) -> SemanticSuggestionRead:
        snapshot = self.datasource_service.latest_snapshot(db, datasource_id)
        current_config = self.semantic_service.get_config(db, datasource_id)
        profile = self.profile_service.build_profile(db, datasource_id)
        existing_metric_names = {metric.name for metric in current_config.metrics}
        existing_dimension_names = {dimension.name for dimension in current_config.dimensions}
        existing_dimension_fields = {
            (dimension.source_table, dimension.column) for dimension in current_config.dimensions
        }

        dimension_suggestions: list[SemanticDimensionSuggestion] = []
        metric_suggestions: list[SemanticMetricSuggestion] = []

        for table_profile in profile.table_profiles:
            for column_profile in table_profile.column_profiles:
                display_name, synonyms = self._suggest_label(column_profile.column_name)
                if column_profile.inferred_role in {"dimension", "time"}:
                    if (
                        table_profile.table_name,
                        column_profile.column_name,
                    ) in existing_dimension_fields:
                        continue
                    if display_name in existing_dimension_names:
                        continue
                    dimension_suggestions.append(
                        SemanticDimensionSuggestion(
                            name=display_name,
                            source_table=table_profile.table_name,
                            column=column_profile.column_name,
                            display_name=display_name,
                            synonyms=synonyms,
                            drilldown_to=[],
                            confidence=self._dimension_confidence(column_profile),
                            reasons=[
                                *column_profile.notes,
                                f"样本去重数 {column_profile.distinct_count}，空值率 {column_profile.null_ratio}",
                            ],
                        )
                    )
                if column_profile.inferred_role == "measure":
                    metric_name = display_name
                    if metric_name in existing_metric_names:
                        continue
                    metric_suggestions.append(
                        SemanticMetricSuggestion(
                            name=metric_name,
                            expression=self._metric_expression(column_profile.column_name),
                            source_table=table_profile.table_name,
                            display_name=metric_name,
                            synonyms=synonyms,
                            default_time_column=table_profile.suggested_time_column,
                            confidence=self._metric_confidence(column_profile),
                            reasons=[
                                *column_profile.notes,
                                f"数值范围 {column_profile.numeric_summary.get('min')} ~ {column_profile.numeric_summary.get('max')}",
                            ],
                        )
                    )

        metric_suggestions = self._deduplicate_metrics(metric_suggestions)
        dimension_suggestions = self._deduplicate_dimensions(dimension_suggestions)
        suggested_config = self._build_suggested_config(
            current_config, metric_suggestions, dimension_suggestions, profile
        )
        notes = [
            "建议基于最新 Schema 快照和字段样本画像自动生成，应用前请人工复核指标口径。",
            "当前版本优先识别高频金额/利润/数量类指标，以及低基数文本/时间字段维度。",
        ]

        return SemanticSuggestionRead(
            datasource_id=datasource_id,
            snapshot_version=snapshot.version,
            generated_at=datetime.now(UTC),
            suggested_config=suggested_config,
            metric_suggestions=metric_suggestions,
            dimension_suggestions=dimension_suggestions,
            notes=notes,
            profile_summary={
                "table_count": len(profile.table_profiles),
                "metric_suggestion_count": len(metric_suggestions),
                "dimension_suggestion_count": len(dimension_suggestions),
            },
        )

    def _build_suggested_config(
        self,
        current_config: SemanticConfig,
        metric_suggestions: list[SemanticMetricSuggestion],
        dimension_suggestions: list[SemanticDimensionSuggestion],
        profile,
    ) -> SemanticConfig:
        merged = current_config.model_copy(deep=True)
        existing_metric_names = {metric.name for metric in merged.metrics}
        existing_dimension_names = {dimension.name for dimension in merged.dimensions}

        for metric_suggestion in metric_suggestions:
            if metric_suggestion.name in existing_metric_names:
                continue
            merged.metrics.append(
                SemanticMetricDefinition(
                    name=metric_suggestion.name,
                    expression=metric_suggestion.expression,
                    source_table=metric_suggestion.source_table,
                    display_name=metric_suggestion.display_name,
                    synonyms=metric_suggestion.synonyms,
                    default_time_column=metric_suggestion.default_time_column,
                    priority=200,
                )
            )

        for dimension_suggestion in dimension_suggestions:
            if dimension_suggestion.name in existing_dimension_names:
                continue
            merged.dimensions.append(
                SemanticDimensionDefinition(
                    name=dimension_suggestion.name,
                    source_table=dimension_suggestion.source_table,
                    column=dimension_suggestion.column,
                    display_name=dimension_suggestion.display_name,
                    synonyms=dimension_suggestion.synonyms,
                    drilldown_to=dimension_suggestion.drilldown_to,
                )
            )

        existing_terms = {(term.term, term.target_name) for term in merged.business_terms}
        for metric_suggestion in metric_suggestions:
            for synonym in metric_suggestion.synonyms:
                signature = (synonym, metric_suggestion.name)
                if signature in existing_terms:
                    continue
                merged.business_terms.append(
                    BusinessTermDefinition(
                        term=synonym,
                        target_type="metric",
                        target_name=metric_suggestion.name,
                    )
                )
        for dimension_suggestion in dimension_suggestions:
            for synonym in dimension_suggestion.synonyms:
                signature = (synonym, dimension_suggestion.name)
                if signature in existing_terms:
                    continue
                merged.business_terms.append(
                    BusinessTermDefinition(
                        term=synonym,
                        target_type="dimension",
                        target_name=dimension_suggestion.name,
                    )
                )

        existing_time_phrases = {rule.phrase for rule in merged.time_rules}
        for phrase, mode, value in [
            ("上个月", "previous_month", None),
            ("最近30天", "recent_days", 30),
        ]:
            if phrase in existing_time_phrases:
                continue
            merged.time_rules.append(TimeRuleDefinition(phrase=phrase, mode=mode, value=value))

        if not merged.default_entity_table:
            merged.default_entity_table = self._suggest_default_entity_table(profile)
        return merged

    def _suggest_default_entity_table(self, profile) -> str | None:
        if not profile.table_profiles:
            return None
        ranked = sorted(
            profile.table_profiles,
            key=lambda item: (
                sum(1 for column in item.column_profiles if column.inferred_role == "measure"),
                item.row_count,
            ),
            reverse=True,
        )
        return ranked[0].table_name if ranked else None

    def _metric_expression(self, column_name: str) -> str:
        lowered = column_name.lower()
        if any(keyword in lowered for keyword in ("rate", "ratio", "avg", "mean")):
            return f"AVG({column_name})"
        return f"SUM({column_name})"

    def _metric_confidence(self, profile) -> float:
        confidence = 0.72
        if profile.numeric_summary:
            confidence += 0.1
        if any(
            keyword in profile.column_name.lower()
            for keyword in ("amount", "profit", "qty", "count", "cost", "sales")
        ):
            confidence += 0.12
        return min(round(confidence, 2), 0.98)

    def _dimension_confidence(self, profile) -> float:
        confidence = 0.68
        if profile.distinct_ratio <= 0.5:
            confidence += 0.12
        if profile.inferred_role == "time":
            confidence += 0.15
        return min(round(confidence, 2), 0.96)

    def _suggest_label(self, column_name: str) -> tuple[str, list[str]]:
        if column_name in self.NAME_HINTS:
            label, synonyms = self.NAME_HINTS[column_name]
            return label, list(synonyms)

        normalized = column_name.replace("_", " ").strip()
        title_label = "".join(part.capitalize() for part in normalized.split()) or column_name
        return title_label, [normalized]

    def _deduplicate_metrics(
        self,
        metric_suggestions: list[SemanticMetricSuggestion],
    ) -> list[SemanticMetricSuggestion]:
        deduped: dict[str, SemanticMetricSuggestion] = {}
        for suggestion in metric_suggestions:
            current = deduped.get(suggestion.name)
            if current is None or suggestion.confidence > current.confidence:
                deduped[suggestion.name] = suggestion
        return list(deduped.values())

    def _deduplicate_dimensions(
        self,
        dimension_suggestions: list[SemanticDimensionSuggestion],
    ) -> list[SemanticDimensionSuggestion]:
        deduped: dict[tuple[str, str, str], SemanticDimensionSuggestion] = {}
        for suggestion in dimension_suggestions:
            deduped[(suggestion.name, suggestion.source_table, suggestion.column)] = suggestion
        return list(deduped.values())
