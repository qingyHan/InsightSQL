from __future__ import annotations

from typing import Any

from app.domain.planning.understanding_guardrail_policy import (
    PlanningUnderstandingGuardrailPolicy,
)
from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)


class PlanningSignalTraceBuilder:
    """Build observability signals from already-decided planning choices."""

    def __init__(
        self,
        understanding_guardrail_policy: PlanningUnderstandingGuardrailPolicy | None = None,
    ) -> None:
        self.understanding_guardrail_policy = (
            understanding_guardrail_policy or PlanningUnderstandingGuardrailPolicy()
        )

    def build(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        *,
        decomposition_score: int,
        route_score: int,
        strategy: str,
        low_confidence_slots: list[dict[str, Any]],
        suppress_comparison_step: bool,
        suppress_comparison_rollup: bool,
        suppress_drilldown_expansion: bool,
        suppress_window_ranking: bool,
        explicit_drilldown_target: str | None,
        aggregate_target_dimension: str | None,
        period_change_filter_in_main: bool = False,
    ) -> list[dict[str, Any]]:
        signals: list[dict[str, Any]] = [
            {
                "code": "planning_route_summary",
                "source": "planner",
                "decision": strategy,
                "path": strategy,
                "decomposition_score": decomposition_score,
                "route_score": route_score,
                "required_table_count": len(
                    grounded_context.get("required_tables", [])
                    if isinstance(grounded_context, dict)
                    else []
                ),
            }
        ]
        if request.comparison_basis:
            self._append_comparison_signal(
                signals,
                request,
                low_confidence_slots,
                suppress_comparison_step=suppress_comparison_step,
                period_change_filter_in_main=period_change_filter_in_main,
            )
        if explicit_drilldown_target:
            self._append_explicit_drilldown_signal(
                signals,
                explicit_drilldown_target,
                low_confidence_slots,
                suppress_drilldown_expansion=suppress_drilldown_expansion,
            )
        if request.aggregation_mode == "share_of_total":
            self._append_share_of_total_signal(
                signals,
                aggregate_target_dimension,
                low_confidence_slots,
                suppress_drilldown_expansion=suppress_drilldown_expansion,
            )
        if aggregate_target_dimension and aggregate_target_dimension != explicit_drilldown_target:
            self._append_aggregate_target_signal(
                signals,
                aggregate_target_dimension,
                low_confidence_slots,
                suppress_drilldown_expansion=suppress_drilldown_expansion,
            )
        if request.evidence_expectation == "strict":
            self._append_strict_evidence_signal(
                signals,
                aggregate_target_dimension=aggregate_target_dimension,
                explicit_drilldown_target=explicit_drilldown_target,
                low_confidence_slots=low_confidence_slots,
                suppress_drilldown_expansion=suppress_drilldown_expansion,
            )
        if request.intent_type == IntentType.RANKING and request.metrics and request.result_limit:
            self._append_window_ranking_signal(
                signals,
                request,
                low_confidence_slots,
                suppress_window_ranking=suppress_window_ranking,
            )
        if suppress_comparison_rollup:
            signals.append(
                {
                    "code": "comparison_rollup_guardrail",
                    "source": "uncertainty_guardrail",
                    "decision": "suppressed",
                    "path": "comparison_rollup",
                    "reason": "understanding_low_confidence",
                    "slots": self._low_confidence_slot_details(
                        low_confidence_slots,
                        {"dimensions", "comparison_basis", "business_object"},
                    ),
                    "message": "对比拆解依赖的维度或对比槽位仍低置信，当前暂不自动扩展 comparison_rollup。",
                }
            )
        self._append_join_path_signal(signals, grounded_context)
        return signals

    def _append_comparison_signal(
        self,
        signals: list[dict[str, Any]],
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
        *,
        suppress_comparison_step: bool,
        period_change_filter_in_main: bool,
    ) -> None:
        comparison_decision = (
            "compile_in_sql"
            if period_change_filter_in_main
            else ("expand" if not suppress_comparison_step else "suppressed")
        )
        signals.append(
            {
                "code": "structured_comparison_basis",
                "source": "structured_ir",
                "decision": comparison_decision,
                "path": "main" if period_change_filter_in_main else "comparison",
                "comparison_basis": request.comparison_basis,
                "message": (
                    "请求包含与上一周期比较的指标方向条件，planning 保持主 SQL 编译以避免重复 comparison 步骤。"
                    if period_change_filter_in_main
                    else f"请求已显式给出对比基线 {request.comparison_basis}，planning 会优先补 comparison 步骤。"
                    if not suppress_comparison_step
                    else "对比基线槽位仍低置信，当前暂不自动扩展 comparison 步骤。"
                ),
                "reason": (
                    "period_change_filter"
                    if period_change_filter_in_main
                    else (
                        "understanding_low_confidence"
                        if suppress_comparison_step
                        else "structured_ir_signal"
                    )
                ),
                "slots": self._low_confidence_slot_details(
                    low_confidence_slots,
                    {"comparison_basis", "time_range", "business_object"},
                ),
            }
        )

    def _append_explicit_drilldown_signal(
        self,
        signals: list[dict[str, Any]],
        explicit_drilldown_target: str,
        low_confidence_slots: list[dict[str, Any]],
        *,
        suppress_drilldown_expansion: bool,
    ) -> None:
        signals.append(
            {
                "code": "structured_drilldown_target",
                "source": "structured_ir",
                "decision": "expand" if not suppress_drilldown_expansion else "suppressed",
                "path": "drilldown",
                "target_dimension": explicit_drilldown_target,
                "message": (
                    f"请求已显式指定下钻目标 {explicit_drilldown_target}，planning 会优先生成 drilldown 步骤。"
                    if not suppress_drilldown_expansion
                    else f"下钻目标 {explicit_drilldown_target} 仍受低置信槽位影响，当前暂不自动扩展 drilldown。"
                ),
                "reason": "understanding_low_confidence"
                if suppress_drilldown_expansion
                else "structured_ir_signal",
                "slots": self._low_confidence_slot_details(
                    low_confidence_slots,
                    {"dimensions", "business_object", "metrics", "time_range"},
                ),
            }
        )

    def _append_share_of_total_signal(
        self,
        signals: list[dict[str, Any]],
        aggregate_target_dimension: str | None,
        low_confidence_slots: list[dict[str, Any]],
        *,
        suppress_drilldown_expansion: bool,
    ) -> None:
        share_expands = bool(aggregate_target_dimension and not suppress_drilldown_expansion)
        signals.append(
            {
                "code": "structured_share_of_total",
                "source": "structured_ir",
                "decision": "expand"
                if share_expands
                else ("suppressed" if suppress_drilldown_expansion else "compile_in_sql"),
                "path": "aggregate" if share_expands else "single_sql",
                "target_dimension": aggregate_target_dimension,
                "message": (
                    "请求显式要求份额/贡献分析，planning 会优先生成 attribution 聚合步骤。"
                    if share_expands
                    else "份额/贡献分析依赖的维度或业务对象仍低置信，当前暂不自动扩展 attribution 聚合。"
                    if suppress_drilldown_expansion
                    else "请求显式要求份额/占比分析，但当前维度已可在单 SQL 中表达，planning 保持单步编译。"
                ),
                "reason": "understanding_low_confidence"
                if suppress_drilldown_expansion
                else "structured_ir_signal",
                "slots": self._low_confidence_slot_details(
                    low_confidence_slots,
                    {"dimensions", "business_object", "metrics"},
                ),
            }
        )

    def _append_aggregate_target_signal(
        self,
        signals: list[dict[str, Any]],
        aggregate_target_dimension: str,
        low_confidence_slots: list[dict[str, Any]],
        *,
        suppress_drilldown_expansion: bool,
    ) -> None:
        signals.append(
            {
                "code": "inferred_aggregate_target_dimension",
                "source": "question_cue",
                "decision": "expand" if not suppress_drilldown_expansion else "suppressed",
                "path": "aggregate",
                "target_dimension": aggregate_target_dimension,
                "message": (
                    f"问题语义已指向聚合目标维度 {aggregate_target_dimension}，planning 会优先补 attribution 聚合步骤。"
                    if not suppress_drilldown_expansion
                    else f"聚合目标维度 {aggregate_target_dimension} 依赖的关键槽位仍低置信，当前暂不自动扩展 attribution 聚合。"
                ),
                "reason": "understanding_low_confidence"
                if suppress_drilldown_expansion
                else "question_cue_signal",
                "slots": self._low_confidence_slot_details(
                    low_confidence_slots,
                    {"dimensions", "business_object", "metrics", "time_range"},
                ),
            }
        )

    def _append_strict_evidence_signal(
        self,
        signals: list[dict[str, Any]],
        *,
        aggregate_target_dimension: str | None,
        explicit_drilldown_target: str | None,
        low_confidence_slots: list[dict[str, Any]],
        suppress_drilldown_expansion: bool,
    ) -> None:
        signals.append(
            {
                "code": "strict_evidence_expectation",
                "source": "structured_ir",
                "decision": "expand" if not suppress_drilldown_expansion else "suppressed",
                "path": "aggregate",
                "target_dimension": aggregate_target_dimension or explicit_drilldown_target,
                "message": (
                    "请求显式要求严格证据链，planning 会保守补充 attribution/聚合步骤。"
                    if not suppress_drilldown_expansion
                    else "严格证据链所依赖的关键槽位仍低置信，当前暂不自动扩展 attribution/聚合步骤。"
                ),
                "reason": "understanding_low_confidence"
                if suppress_drilldown_expansion
                else "structured_ir_signal",
                "slots": self._low_confidence_slot_details(
                    low_confidence_slots,
                    {"dimensions", "business_object", "metrics", "time_range"},
                ),
            }
        )

    def _append_window_ranking_signal(
        self,
        signals: list[dict[str, Any]],
        request: StructuredQueryRequest,
        low_confidence_slots: list[dict[str, Any]],
        *,
        suppress_window_ranking: bool,
    ) -> None:
        signals.append(
            {
                "code": "window_ranking_path",
                "source": "structured_ir",
                "decision": "expand" if not suppress_window_ranking else "suppressed",
                "path": "window_ranking",
                "window_function": request.ranking_window_function or "row_number",
                "message": (
                    "请求显式要求排名分析，planning 会优先进入 window ranking 编译路径。"
                    if not suppress_window_ranking
                    else "分组维度或排名槽位仍低置信，当前暂不自动进入 window ranking 编译路径。"
                ),
                "reason": "understanding_low_confidence"
                if suppress_window_ranking
                else "structured_ir_signal",
                "slots": self._low_confidence_slot_details(
                    low_confidence_slots,
                    {
                        "partition_dimensions",
                        "ranking_order",
                        "ranking_window_function",
                        "result_limit",
                        "dimensions",
                        "business_object",
                        "metrics",
                    },
                ),
            }
        )

    @staticmethod
    def _append_join_path_signal(
        signals: list[dict[str, Any]],
        grounded_context: dict[str, Any],
    ) -> None:
        join_path_candidates = (
            grounded_context.get("join_path_candidates", [])
            if isinstance(grounded_context, dict)
            else []
        )
        required_tables = (
            grounded_context.get("required_tables", [])
            if isinstance(grounded_context, dict)
            else []
        )
        if len(required_tables) <= 1:
            return
        signals.append(
            {
                "code": "grounding_join_path",
                "source": "grounding",
                "decision": "available" if join_path_candidates else "missing",
                "path": "join",
                "required_table_count": len(required_tables),
                "candidate_count": len(join_path_candidates)
                if isinstance(join_path_candidates, list)
                else 0,
                "message": (
                    "grounding 已提供可解释 join path 候选，planning 可安全保留多表路径。"
                    if join_path_candidates
                    else "当前多表需求仍缺少可解释 join path 候选，planning 会保持更保守的多表策略。"
                ),
            }
        )

    def _low_confidence_slot_details(
        self,
        low_confidence_slots: list[dict[str, Any]],
        target_slots: set[str],
    ) -> list[dict[str, Any]]:
        return self.understanding_guardrail_policy.low_confidence_slot_details(
            low_confidence_slots,
            target_slots,
        )
