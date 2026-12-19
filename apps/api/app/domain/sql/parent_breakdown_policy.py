from __future__ import annotations

import re

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.domain.sql.order_policy import SQLOrderPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    StructuredQueryRequest,
)


class SQLParentBreakdownPolicy:
    def __init__(
        self,
        *,
        order_policy: SQLOrderPolicy | None = None,
        identifier_policy: SQLCompilerIdentifierPolicy | None = None,
    ) -> None:
        self.order_policy = order_policy or SQLOrderPolicy()
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    def should_compile(
        self,
        request: StructuredQueryRequest,
        dimensions: list[str],
        logical_node: LogicalPlanNode,
    ) -> bool:
        if not request.result_limit or len(dimensions) < 2:
            return False
        if request.partition_dimensions or request.metric_filters or logical_node.having:
            return False
        if str(request.aggregation_mode or "").strip().lower() == "share_of_total":
            return False
        question_and_assumptions = " ".join(
            [
                str(request.source_question or ""),
                *[str(item) for item in request.assumptions],
            ]
        )
        has_breakdown_cue = bool(
            re.search(r"(?:分布|构成|明细|拆分|下钻|展开)", question_and_assumptions)
        )
        has_nested_limit_cue = bool(
            request.drilldown_target and request.drilldown_target in dimensions
        )
        return bool(
            (has_breakdown_cue or has_nested_limit_cue)
            and self.order_policy.question_extrema_directions(question_and_assumptions)
        )

    @staticmethod
    def order_direction(request: StructuredQueryRequest) -> str:
        direction = str(request.ranking_order or "desc").strip().upper()
        return direction if direction in {"ASC", "DESC"} else "DESC"

    def outer_order_parts(
        self,
        *,
        parent_identifier: str,
        metric_identifier: str,
        dimensions: list[str],
        parent_order_direction: str,
    ) -> list[str]:
        outer_order_parts = [
            f"p.__parent_metric {parent_order_direction}",
            f"b.{metric_identifier} {parent_order_direction}",
        ]
        for dimension_name in dimensions[1:]:
            order_item = f"b.{self.identifier_policy.safe_identifier(dimension_name)} ASC"
            if order_item not in outer_order_parts:
                outer_order_parts.append(order_item)
        return outer_order_parts

    def build_sql(
        self,
        *,
        base_sql: str,
        parent_sql: str,
        parent_identifier: str,
        metric_identifier: str,
        selected_fields: list[str],
        outer_order_parts: list[str],
        parent_order_direction: str,
        parent_limit_param: str,
        outer_limit_value: int,
    ) -> str:
        outer_select_fields = ", ".join(
            f"b.{self.identifier_policy.safe_identifier(field_name)}"
            for field_name in selected_fields
        )
        sql_parts = [
            "WITH __breakdown_base AS (",
            "\n".join(f"  {line}" for line in base_sql.splitlines()),
            "),",
            "__parent_metrics AS (",
            "\n".join(f"  {line}" for line in parent_sql.splitlines()),
            "),",
            "__parent_selection AS (",
            f"  SELECT {parent_identifier}, {metric_identifier} AS __parent_metric",
            "  FROM __parent_metrics",
            f"  ORDER BY __parent_metric {parent_order_direction}",
            f"  LIMIT :{parent_limit_param}",
            ")",
            f"SELECT {outer_select_fields}",
            "FROM __breakdown_base b",
            f"JOIN __parent_selection p ON b.{parent_identifier} = p.{parent_identifier}",
            f"ORDER BY {', '.join(outer_order_parts)}",
            f"LIMIT {outer_limit_value}",
        ]
        return "\n".join(sql_parts)
