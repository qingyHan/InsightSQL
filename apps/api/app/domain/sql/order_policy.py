from __future__ import annotations

import re
from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy
from app.models.query_contracts import (
    LogicalPlanNode,
    StructuredQueryRequest,
)


class SQLOrderPolicy:
    def __init__(self, identifier_policy: SQLCompilerIdentifierPolicy | None = None) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    def question_extrema_directions(self, question: str | None) -> list[str]:
        normalized = str(question or "")
        token_specs = [
            ("DESC", r"(?:最高|最多|最大|top\s*\d*|TOP\s*\d*|前\s*\d*|前三|前几|靠前)"),
            ("ASC", r"(?:最低|最少|最小|倒数\s*\d*|后\s*\d*|靠后)"),
        ]
        matches: list[tuple[int, str]] = []
        for direction, pattern in token_specs:
            for match in re.finditer(pattern, normalized, flags=re.IGNORECASE):
                matches.append((match.start(), direction))
        return [direction for _index, direction in sorted(matches, key=lambda item: item[0])]

    def question_order_by_for_metrics(
        self,
        request: StructuredQueryRequest,
        requested_metrics: list[str],
        selected_fields: list[str],
    ) -> list[str]:
        directions = self.question_extrema_directions(request.source_question)
        if len(directions) < 2 or len(requested_metrics) < 2:
            return []
        order_parts: list[str] = []
        for metric_name, direction in zip(requested_metrics, directions):
            if metric_name in selected_fields:
                order_parts.append(
                    f"{self.identifier_policy.safe_identifier(metric_name)} {direction}"
                )
        return order_parts

    def secondary_order_by_parts(
        self,
        order_by_parts: list[str],
        primary_metric_alias: str,
    ) -> list[str]:
        primary_identifier = self.identifier_policy.safe_identifier(primary_metric_alias)
        secondary_parts = [
            part for part in order_by_parts if not part.startswith(f"{primary_identifier} ")
        ]
        return secondary_parts if secondary_parts else order_by_parts

    def build_compiler_order_by_parts(
        self,
        order_by_spec: list[dict[str, Any]],
        selected_fields: list[str],
        default_metric_alias: str,
        *,
        has_group_by: bool,
    ) -> list[str]:
        order_parts: list[str] = []
        selected_field_set = {field for field in selected_fields if field}
        for spec in order_by_spec or []:
            if not isinstance(spec, dict):
                continue
            field_name = str(spec.get("field") or "").strip()
            if not field_name or field_name not in selected_field_set:
                continue
            direction = str(spec.get("direction") or "DESC").upper()
            if direction not in {"ASC", "DESC"}:
                direction = "DESC"
            order_parts.append(f"{self.identifier_policy.safe_identifier(field_name)} {direction}")
        if order_parts:
            return order_parts
        if has_group_by:
            return [f"{self.identifier_policy.safe_identifier(default_metric_alias)} DESC"]
        return []

    def post_chain_sort_order_by_parts(
        self,
        post_nodes: list[dict[str, Any]],
        selected_fields: list[str],
        default_metric_alias: str,
    ) -> list[str]:
        for item in post_nodes:
            if str(item.get("node_type") or "").strip().lower() != "sort":
                continue
            order_by_parts = self.build_compiler_order_by_parts(
                item.get("order_by", []),
                selected_fields,
                default_metric_alias,
                has_group_by=False,
            )
            if order_by_parts:
                return order_by_parts
        return []

    def resolve_window_order_by_spec(
        self,
        request: StructuredQueryRequest,
        logical_node: LogicalPlanNode,
        selected_fields: list[str],
    ) -> list[dict[str, Any]]:
        intent_type = getattr(request.intent_type, "value", request.intent_type)
        if str(intent_type or "").lower() == "ranking":
            primary_metric = next(
                (
                    metric_name
                    for metric_name in request.metrics
                    if isinstance(metric_name, str) and metric_name in selected_fields
                ),
                None,
            )
            if primary_metric:
                direction = ""
                try:
                    metric_index = list(request.metrics).index(primary_metric)
                except ValueError:
                    metric_index = 0
                question_directions = self.question_extrema_directions(request.source_question)
                if len(question_directions) > metric_index:
                    direction = question_directions[metric_index]
                if not direction:
                    direction = str(request.ranking_order or "desc").strip().upper()
                if direction not in {"ASC", "DESC"}:
                    direction = "DESC"
                return [{"field": primary_metric, "direction": direction}]
        return list(logical_node.order_by or [])
