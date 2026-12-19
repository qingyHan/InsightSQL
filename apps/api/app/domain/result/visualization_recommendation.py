from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionDataset,
)


@dataclass(slots=True)
class VisualizationProfile:
    x_field: str
    numeric_fields: list[str]
    first_numeric: str
    value_fields: list[str]
    ratio_like_fields: list[str]
    row_count: int
    column_count: int
    category_count: int
    is_temporal_x: bool
    contains_variance: bool
    contains_share: bool
    second_column_is_numeric: bool
    third_column_is_numeric: bool
    first_two_columns_categorical: bool
    stage_like_dimension: bool
    target_like_fields: list[str]
    intent: IntentType


@dataclass(slots=True)
class VisualizationPreferenceSignal:
    preferred_chart_type: str
    original_chart_type: str | None
    profile_features: dict[str, Any]
    scope: str
    weight: float = 1.0
    session_id: str | None = None


@dataclass(slots=True)
class VisualizationPreferenceContext:
    signals: list[VisualizationPreferenceSignal] = field(default_factory=list)
    same_user_signal_count: int = 0
    datasource_signal_count: int = 0
    feedback_entry_count: int = 0


class VisualizationRecommendationService:
    def profile_dataset(
        self, dataset: ExecutionDataset, request: StructuredQueryRequest
    ) -> VisualizationProfile:
        columns = dataset.columns
        x_field = columns[0]
        numeric_fields = self._numeric_fields(dataset)
        first_numeric = numeric_fields[0] if numeric_fields else columns[-1]
        value_fields, ratio_like_fields = self._split_numeric_fields(numeric_fields)
        first_row_value = dataset.rows[0].get(x_field) if dataset.rows else None
        second_column_is_numeric = len(columns) > 1 and columns[1] in numeric_fields
        third_column_is_numeric = len(columns) > 2 and columns[2] in numeric_fields
        first_two_columns_categorical = (
            len(columns) >= 2
            and columns[0] not in numeric_fields
            and columns[1] not in numeric_fields
        )
        return VisualizationProfile(
            x_field=x_field,
            numeric_fields=numeric_fields,
            first_numeric=first_numeric,
            value_fields=value_fields,
            ratio_like_fields=ratio_like_fields,
            row_count=dataset.row_count,
            column_count=len(columns),
            category_count=len(dataset.rows),
            is_temporal_x=self._looks_like_date(first_row_value),
            contains_variance="变化值" in numeric_fields,
            contains_share="贡献占比" in numeric_fields,
            second_column_is_numeric=second_column_is_numeric,
            third_column_is_numeric=third_column_is_numeric,
            first_two_columns_categorical=first_two_columns_categorical,
            stage_like_dimension=self._looks_like_funnel_stages(dataset, x_field),
            target_like_fields=self._target_like_fields(numeric_fields),
            intent=request.intent_type,
        )

    def recommend(
        self,
        profile: VisualizationProfile,
        *,
        preference_context: VisualizationPreferenceContext | None = None,
    ) -> dict[str, Any]:
        candidates: list[dict[str, Any]] = []

        def add_candidate(chart_type: str, score: float, *reasons: str) -> None:
            candidates.append(
                {
                    "chart_type": chart_type,
                    "score": score,
                    "reasons": [reason for reason in reasons if reason],
                }
            )

        if profile.contains_variance:
            add_candidate(
                "variance_bar", 0.99, "结果集中包含变化值字段", "适合展示正负变化和排序对比"
            )
        if profile.value_fields and profile.ratio_like_fields:
            add_candidate(
                "combo_bar_line", 0.96, "同时存在总量指标和比率指标", "适合一张图同时展示规模与效率"
            )
        if profile.contains_share and profile.row_count <= 8:
            add_candidate("donut", 0.95, "结果集中包含贡献占比字段", "分类数量较少，适合构成展示")
        if self._supports_funnel(profile):
            add_candidate("funnel", 0.92, "首维度看起来像阶段漏斗", "适合展示转化链路与逐步收缩")
        if self._supports_bullet(profile):
            add_candidate(
                "bullet",
                0.91,
                "同时存在实际值和目标/预算字段",
                "适合展示完成度、偏差和目标对齐情况",
            )
        if profile.is_temporal_x or profile.intent == IntentType.TREND:
            add_candidate("line", 0.94, "首维度识别为时间轴", "适合保留趋势与波动形态")
        if self._supports_heatmap(profile):
            add_candidate(
                "heatmap", 0.9, "两维分类与单一数值构成矩阵", "适合查看交叉热点与稀疏分布"
            )
        if self._supports_pareto(profile):
            add_candidate(
                "pareto", 0.85, "单维排序且适合观察头部贡献", "适合识别关键少数与累计贡献"
            )
        if self._supports_treemap(profile):
            add_candidate("treemap", 0.88, "单维类别较多且适合构成展示", "适合展示头部与长尾结构")
        if self._supports_scatter(profile):
            add_candidate("scatter", 0.79, "存在至少两个数值指标", "适合观察多指标关系和离群点")
        if len(profile.numeric_fields) >= 3:
            add_candidate("stacked_bar", 0.83, "存在多个数值指标", "适合展示多指标构成")
            add_candidate("grouped_bar", 0.8, "存在多个数值指标", "适合展示多指标并列比较")
        elif len(profile.numeric_fields) >= 2:
            add_candidate("grouped_bar", 0.86, "存在多个数值指标", "适合并列比较多项指标")
        if profile.column_count == 2 and profile.row_count <= 6:
            add_candidate("donut", 0.82, "二维结果集且类别较少", "适合比例构成展示")
        add_candidate("bar", 0.72, "默认保底图表", "适合分类排序比较")

        preference_summary = self._apply_preference_context(candidates, profile, preference_context)
        candidates.sort(key=lambda item: float(item["score"]), reverse=True)
        selected = (
            candidates[0]
            if candidates
            else {"chart_type": "bar", "score": 0.5, "reasons": ["未匹配到更优图表，回退到柱状图"]}
        )
        response = {
            "selected": selected,
            "alternatives": candidates[1:5],
            "profile": {
                "row_count": profile.row_count,
                "category_count": profile.category_count,
                "numeric_field_count": len(profile.numeric_fields),
                "is_temporal_x": profile.is_temporal_x,
                "intent": str(profile.intent),
            },
            "transformations": self.describe_transformations(profile, str(selected["chart_type"])),
        }
        if preference_summary is not None:
            response["preference_summary"] = preference_summary
        return response

    def build_profile_features(self, profile: VisualizationProfile) -> dict[str, Any]:
        return {
            "intent": str(profile.intent),
            "column_count": min(profile.column_count, 4),
            "numeric_field_count": min(len(profile.numeric_fields), 4),
            "row_band": self._row_band(profile.row_count),
            "is_temporal_x": profile.is_temporal_x,
            "has_ratio_field": bool(profile.ratio_like_fields),
            "contains_variance": profile.contains_variance,
            "contains_share": profile.contains_share,
            "stage_like_dimension": profile.stage_like_dimension,
            "has_target_field": bool(profile.target_like_fields),
        }

    def describe_transformations(self, profile: VisualizationProfile, chart_type: str) -> list[str]:
        if chart_type == "line" and profile.is_temporal_x:
            return ["sort_time_ascending"]
        if (
            chart_type
            in {"bar", "grouped_bar", "stacked_bar", "donut", "variance_bar", "combo_bar_line"}
            and not profile.is_temporal_x
        ):
            sort_field = "变化值" if chart_type == "variance_bar" else profile.first_numeric
            return [f"sort_desc_by:{sort_field}"]
        if chart_type == "heatmap":
            return ["preserve_matrix_coordinates"]
        if chart_type == "scatter":
            return ["preserve_numeric_pairs"]
        if chart_type == "funnel":
            return [f"sort_desc_by:{profile.first_numeric}", "preserve_stage_order_if_present"]
        if chart_type == "bullet":
            sort_field = (
                profile.target_like_fields[0]
                if profile.target_like_fields
                else profile.first_numeric
            )
            return [f"sort_desc_by:{sort_field}", "overlay_actual_vs_target"]
        if chart_type == "pareto":
            return [f"sort_desc_by:{profile.first_numeric}", "compute_cumulative_share"]
        if chart_type == "treemap":
            return [f"sort_desc_by:{profile.first_numeric}", "group_head_tail_structure"]
        return ["preserve_input_order"]

    def order_dataset_rows(
        self,
        dataset: ExecutionDataset,
        profile: VisualizationProfile,
        chart_type: str,
    ) -> ExecutionDataset:
        if not dataset.rows:
            return dataset

        rows = list(dataset.rows)
        sort_field = "变化值" if chart_type == "variance_bar" else profile.first_numeric
        if chart_type == "line" and profile.is_temporal_x:
            rows.sort(key=lambda row: str(row.get(profile.x_field) or ""))
        elif (
            chart_type
            in {
                "bar",
                "grouped_bar",
                "stacked_bar",
                "donut",
                "variance_bar",
                "combo_bar_line",
                "pareto",
            }
            and not profile.is_temporal_x
        ):
            rows.sort(key=lambda row: self._numeric_sort_value(row.get(sort_field)), reverse=True)
        elif chart_type == "bullet" and not profile.is_temporal_x:
            bullet_sort_field = (
                profile.target_like_fields[0] if profile.target_like_fields else sort_field
            )
            rows.sort(
                key=lambda row: self._numeric_sort_value(row.get(bullet_sort_field)), reverse=True
            )
        return dataset.model_copy(update={"rows": rows})

    def _apply_preference_context(
        self,
        candidates: list[dict[str, Any]],
        profile: VisualizationProfile,
        preference_context: VisualizationPreferenceContext | None,
    ) -> dict[str, Any] | None:
        if preference_context is None or not preference_context.signals or not candidates:
            return None

        target_features = self.build_profile_features(profile)
        positive_scores: dict[str, float] = {}
        negative_scores: dict[str, float] = {}
        support_counts: dict[str, dict[str, int]] = {}
        matched_signal_count = 0

        for signal in preference_context.signals:
            similarity = self._profile_similarity(target_features, signal.profile_features)
            if similarity < 0.58:
                continue
            matched_signal_count += 1
            contribution = similarity * max(signal.weight, 0.1)
            positive_scores[signal.preferred_chart_type] = (
                positive_scores.get(signal.preferred_chart_type, 0.0) + contribution
            )
            support_by_scope = support_counts.setdefault(
                signal.preferred_chart_type, {"user": 0, "datasource": 0}
            )
            if signal.scope == "user":
                support_by_scope["user"] += 1
            else:
                support_by_scope["datasource"] += 1
            if (
                signal.original_chart_type
                and signal.original_chart_type != signal.preferred_chart_type
            ):
                negative_scores[signal.original_chart_type] = (
                    negative_scores.get(signal.original_chart_type, 0.0) + contribution * 0.7
                )

        if matched_signal_count == 0:
            return None

        applied_adjustments: list[dict[str, Any]] = []
        for candidate in candidates:
            chart_type = str(candidate["chart_type"])
            base_score = float(candidate["score"])
            positive_delta = min(0.18, positive_scores.get(chart_type, 0.0) * 0.14)
            negative_delta = min(0.12, negative_scores.get(chart_type, 0.0) * 0.08)
            adjusted_score = round(base_score + positive_delta - negative_delta, 4)
            candidate["base_score"] = round(base_score, 4)
            candidate["score"] = adjusted_score
            preference_delta = round(adjusted_score - base_score, 4)
            if preference_delta != 0:
                candidate["preference_delta"] = preference_delta
                applied_adjustments.append(
                    {
                        "chart_type": chart_type,
                        "delta": preference_delta,
                        "user_support_count": support_counts.get(chart_type, {}).get("user", 0),
                        "datasource_support_count": support_counts.get(chart_type, {}).get(
                            "datasource", 0
                        ),
                    }
                )
            if positive_delta > 0:
                candidate["reasons"] = [
                    *candidate.get("reasons", []),
                    self._build_preference_reason(chart_type, support_counts.get(chart_type, {})),
                ]
            elif negative_delta > 0:
                candidate["reasons"] = [
                    *candidate.get("reasons", []),
                    f"相似结果历史上较少保留 {chart_type}，通常会切换到其他图表",
                ]

        applied_adjustments.sort(
            key=lambda item: (abs(float(item["delta"])), str(item["chart_type"])), reverse=True
        )
        boosted_chart_types = [item for item in applied_adjustments if float(item["delta"]) > 0][:3]
        penalized_chart_types = [item for item in applied_adjustments if float(item["delta"]) < 0][
            :3
        ]
        summary = f"已参考 {matched_signal_count} 条相似图表偏好，优先重排 {', '.join(item['chart_type'] for item in boosted_chart_types)}"
        if not boosted_chart_types:
            summary = f"已参考 {matched_signal_count} 条相似图表偏好，对历史上常被切走的图表做降权"
        return {
            "applied": True,
            "matched_signal_count": matched_signal_count,
            "same_user_signal_count": preference_context.same_user_signal_count,
            "datasource_signal_count": preference_context.datasource_signal_count,
            "feedback_entry_count": preference_context.feedback_entry_count,
            "boosted_chart_types": boosted_chart_types,
            "penalized_chart_types": penalized_chart_types,
            "summary": summary,
        }

    def _supports_heatmap(self, profile: VisualizationProfile) -> bool:
        return (
            profile.column_count == 3
            and profile.first_two_columns_categorical
            and profile.third_column_is_numeric
            and 4 <= profile.row_count <= 400
        )

    def _supports_scatter(self, profile: VisualizationProfile) -> bool:
        return (
            len(profile.numeric_fields) >= 2
            and not profile.is_temporal_x
            and profile.row_count >= 8
        )

    def _supports_treemap(self, profile: VisualizationProfile) -> bool:
        return (
            profile.column_count == 2
            and profile.second_column_is_numeric
            and not profile.is_temporal_x
            and profile.row_count >= 7
            and profile.row_count <= 30
        )

    def _supports_pareto(self, profile: VisualizationProfile) -> bool:
        return (
            profile.column_count == 2
            and profile.second_column_is_numeric
            and not profile.is_temporal_x
            and not profile.stage_like_dimension
            and 5 <= profile.row_count <= 20
        )

    def _supports_bullet(self, profile: VisualizationProfile) -> bool:
        return (
            profile.column_count >= 3
            and len(profile.numeric_fields) >= 2
            and bool(profile.target_like_fields)
            and not profile.is_temporal_x
            and profile.row_count <= 12
        )

    def _supports_funnel(self, profile: VisualizationProfile) -> bool:
        return (
            profile.column_count == 2
            and profile.second_column_is_numeric
            and profile.stage_like_dimension
            and 3 <= profile.row_count <= 10
        )

    def _numeric_fields(self, dataset: ExecutionDataset) -> list[str]:
        if not dataset.rows:
            return []
        numeric_fields: list[str] = []
        for column in dataset.columns[1:]:
            if any(isinstance(row.get(column), (int, float)) for row in dataset.rows):
                numeric_fields.append(column)
        return numeric_fields

    def _split_numeric_fields(self, numeric_fields: list[str]) -> tuple[list[str], list[str]]:
        value_fields: list[str] = []
        ratio_like_fields: list[str] = []
        for numeric_field in numeric_fields:
            if any(token in numeric_field for token in ["率", "均价", "客单价", "单价", "平均"]):
                ratio_like_fields.append(numeric_field)
            else:
                value_fields.append(numeric_field)
        return value_fields, ratio_like_fields

    def _looks_like_date(self, value: object) -> bool:
        if not isinstance(value, str):
            return False
        return len(value) >= 10 and value[4] == "-"

    def _looks_like_funnel_stages(self, dataset: ExecutionDataset, x_field: str) -> bool:
        stage_tokens = [
            "曝光",
            "访问",
            "浏览",
            "点击",
            "线索",
            "加购",
            "下单",
            "支付",
            "签约",
            "激活",
            "留存",
        ]
        labels = [str(row.get(x_field) or "") for row in dataset.rows]
        return len(labels) >= 3 and sum(
            1 for label in labels if any(token in label for token in stage_tokens)
        ) >= max(2, len(labels) // 2)

    def _target_like_fields(self, numeric_fields: list[str]) -> list[str]:
        target_tokens = ["目标", "预算", "计划", "target", "quota", "基准"]
        matched_fields: list[str] = []
        for numeric_field in numeric_fields:
            field_lower = numeric_field.lower()
            if any(
                (token in field_lower) if token.isascii() else (token in numeric_field)
                for token in target_tokens
            ):
                matched_fields.append(numeric_field)
        return matched_fields

    def _numeric_sort_value(self, value: object) -> float:
        if isinstance(value, (int, float)):
            return float(value)
        return float("-inf")

    def _profile_similarity(
        self,
        left: dict[str, Any],
        right: dict[str, Any],
    ) -> float:
        weights = {
            "intent": 1.6,
            "column_count": 1.8,
            "numeric_field_count": 1.6,
            "row_band": 0.9,
            "is_temporal_x": 1.4,
            "has_ratio_field": 1.0,
            "contains_variance": 1.0,
            "contains_share": 1.0,
            "stage_like_dimension": 1.1,
            "has_target_field": 1.0,
        }
        matched_weight = 0.0
        total_weight = sum(weights.values()) or 1.0
        for key, weight in weights.items():
            if left.get(key) == right.get(key):
                matched_weight += weight
        return round(matched_weight / total_weight, 4)

    def _build_preference_reason(self, chart_type: str, support_by_scope: dict[str, int]) -> str:
        user_count = int(support_by_scope.get("user", 0) or 0)
        datasource_count = int(support_by_scope.get("datasource", 0) or 0)
        if user_count > 0 and datasource_count > 0:
            return f"相似结果中本人 {user_count} 次、团队 {datasource_count} 次改用 {chart_type}"
        if user_count > 0:
            return f"相似结果中本人曾 {user_count} 次改用 {chart_type}"
        if datasource_count > 0:
            return f"相似结果中团队曾 {datasource_count} 次改用 {chart_type}"
        return f"相似结果历史上更偏向 {chart_type}"

    def _row_band(self, row_count: int) -> str:
        if row_count <= 4:
            return "tiny"
        if row_count <= 8:
            return "small"
        if row_count <= 16:
            return "medium"
        return "large"
