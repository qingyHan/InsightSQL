"""SQL repair strategy ordering and scoped request mutation policy."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)


class SQLRepairStrategyPolicy:
    """Pure repair strategy sequencing plus tightly scoped request adjustments."""

    def __init__(self, artifact_service: SQLRepairArtifactService | None = None) -> None:
        self.artifact_service = artifact_service or SQLRepairArtifactService()

    def default_strategy_category_sequence(
        self,
        failure: ExecutionResult,
        request: StructuredQueryRequest,
        active_understanding_guardrails: list[dict[str, Any]] | None = None,
    ) -> list[str]:
        categories: list[str] = []
        window_failure_context = self.artifact_service.detect_window_failure_context(
            failure, request
        )
        has_understanding_guardrail = bool(active_understanding_guardrails)
        if failure.error_type == ExecutionErrorType.OBJECT_NOT_FOUND:
            categories.extend(["missing_column", "missing_table"])
        elif failure.error_type == ExecutionErrorType.UNREASONABLE_RESULT:
            categories.append("join_path")
        elif failure.error_type == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT:
            if self.is_operator_chain_drift_failure(failure):
                categories.append("operator_chain")
            else:
                categories.append("runtime_binding")
            if has_understanding_guardrail:
                categories.append("understanding_guardrail")
            categories.append("conservative_regeneration")
        elif failure.error_type == ExecutionErrorType.SYNTAX_ERROR:
            if window_failure_context and window_failure_context.get("node_kind") == "partition":
                categories.append("window_partition_alignment")
            if window_failure_context and window_failure_context.get("node_kind") == "order_by":
                categories.append("window_order_alignment")
            if (
                window_failure_context
                and window_failure_context.get("node_kind") == "window_function"
                and self.supports_window_ranking_fallback(request)
            ):
                categories.append("window_ranking_fallback")
            if request.filters:
                categories.append("filter_relaxation")
            if has_understanding_guardrail:
                categories.append("understanding_guardrail")
            categories.append("conservative_regeneration")
        elif failure.error_type == ExecutionErrorType.EMPTY_RESULT:
            categories.append("empty_table_pruning")
            if request.filters:
                categories.append("filter_relaxation")
            if request.time_range and self.allows_time_range_expansion(request):
                categories.append("time_range_expand")
            if has_understanding_guardrail:
                categories.append("understanding_guardrail")
            categories.append("conservative_regeneration")
        elif failure.error_type == ExecutionErrorType.UNKNOWN:
            if window_failure_context and window_failure_context.get("node_kind") == "partition":
                categories.append("window_partition_alignment")
            if window_failure_context and window_failure_context.get("node_kind") == "order_by":
                categories.append("window_order_alignment")
            if (
                window_failure_context
                and window_failure_context.get("node_kind") == "window_function"
                and self.supports_window_ranking_fallback(request)
            ):
                categories.append("window_ranking_fallback")
            if request.time_range and self.allows_time_range_expansion(request):
                categories.append("time_range_expand")
            if has_understanding_guardrail:
                categories.append("understanding_guardrail")
            categories.append("conservative_regeneration")
        else:
            if has_understanding_guardrail:
                categories.append("understanding_guardrail")
            categories.append("conservative_regeneration")
        return list(dict.fromkeys(category for category in categories if category))

    @staticmethod
    def merge_strategy_category_sequence(
        preferred_categories: list[str],
        default_categories: list[str],
    ) -> list[str]:
        sequence: list[str] = []
        for category in [*preferred_categories, *default_categories]:
            if not isinstance(category, str) or not category:
                continue
            if category not in sequence:
                sequence.append(category)
        return sequence

    @staticmethod
    def supports_window_ranking_fallback(request: StructuredQueryRequest) -> bool:
        if request.intent_type != "ranking":
            return False
        return request.ranking_window_function in {"dense_rank", "rank"}

    @staticmethod
    def allows_time_range_expansion(request: StructuredQueryRequest) -> bool:
        if str(request.intent_type or "") == "comparison" or request.comparison_basis:
            return False
        for metric_filter in request.metric_filters:
            if str(metric_filter.value or "").strip().lower() == "previous_period":
                return False
        question = str(request.source_question or "")
        return not bool(
            re.search(
                r"(?:上上个月|上上月|之前\s*\d+\s*(?:天|日|周|月)|去年同期|同比|环比|对比|相比|比)",
                question,
            )
        )

    def expand_time_range(self, time_range: dict[str, str], attempt_no: int) -> dict[str, str]:
        start = self.parse_date_token(time_range.get("start"))
        end = self.parse_date_token(time_range.get("end"))
        if start is None or end is None or end <= start:
            return dict(time_range)
        span_days = max((end - start).days, 1)
        expand_days = min(int(span_days * 0.5 * attempt_no) + 7, 180)
        new_start = start - timedelta(days=expand_days)
        return {"start": new_start.isoformat(), "end": time_range["end"]}

    @staticmethod
    def parse_date_token(value: Any) -> date | None:
        if not isinstance(value, str):
            return None
        stripped = value.strip()
        if not stripped:
            return None
        safe_value = stripped.split("T")[0].split(" ")[0].replace("/", "-")
        try:
            return date.fromisoformat(safe_value)
        except ValueError:
            return None

    @staticmethod
    def is_operator_chain_drift_failure(failure: ExecutionResult) -> bool:
        if failure.error_type != ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT:
            return False
        message = str(failure.message or "")
        if any(
            keyword in message
            for keyword in (
                "compiled_plan_segment.cross_step_input_node_ids",
                "compiled_cross_step_input_nodes",
                "跨步骤输入",
                "cross-step input",
            )
        ):
            return False
        return any(
            keyword in message
            for keyword in (
                "wrapper operator chain",
                "后置 operator chain",
                "后置算子链",
                "wrapper chain",
                "operator chain",
                "step graph",
                "算子图",
                "计划片段",
                "plan segment",
            )
        )

    @staticmethod
    def align_window_partition_dimensions(request: StructuredQueryRequest) -> str | None:
        partition_dimensions = [
            item.strip()
            for item in request.partition_dimensions
            if isinstance(item, str) and item.strip()
        ]
        if not partition_dimensions:
            return None
        existing_dimensions = [
            item.strip() for item in request.dimensions if isinstance(item, str) and item.strip()
        ]
        merged_dimensions = list(dict.fromkeys([*partition_dimensions, *existing_dimensions]))
        if merged_dimensions == existing_dimensions:
            return None
        request.dimensions = merged_dimensions
        return (
            f"补齐窗口分组字段 {'、'.join(partition_dimensions)} 到查询维度列表，"
            "以恢复分组排名的可执行性"
        )

    @staticmethod
    def align_window_order(request: StructuredQueryRequest) -> str | None:
        if not request.metrics:
            return None
        direction = str(request.ranking_order or "").strip().lower()
        if direction in {"asc", "desc"}:
            return None
        request.ranking_order = "desc"
        return "按当前窗口排序意图补齐窗口排序方向为 DESC，以优先恢复排名查询的可执行性"

    @staticmethod
    def relax_window_ranking_function(request: StructuredQueryRequest) -> str | None:
        current = (request.ranking_window_function or "").strip().lower()
        if current == "dense_rank":
            request.ranking_window_function = "rank"
            return "将窗口排名函数从 dense_rank 降级为 rank，以适配当前执行环境的窗口函数能力"
        if current == "rank":
            request.ranking_window_function = "row_number"
            return "将窗口排名函数从 rank 降级为 row_number，以优先恢复排名查询的可执行性"
        return None

    def apply_window_repair_category(
        self,
        request: StructuredQueryRequest,
        category: str,
    ) -> str | None:
        if category == "window_partition_alignment":
            return self.align_window_partition_dimensions(request)
        if category == "window_order_alignment":
            return self.align_window_order(request)
        if category == "window_ranking_fallback":
            return self.relax_window_ranking_function(request)
        return None
