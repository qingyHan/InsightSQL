from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class GroundingEvidenceService:
    """Builds a compact, uniform evidence view for schema grounding."""

    version = "0.1"

    def build(
        self,
        *,
        question: str,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        role_scope_trace: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        evidence: list[dict[str, Any]] = []
        grounded_tables = self._grounded_table_names(grounded_context)
        grounded_fields = self._grounded_fields(grounded_context)
        metric_map = {metric.name: metric for metric in semantic.metrics}
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}

        evidence.extend(
            self._metric_evidence(
                question=question,
                request=request,
                metric_map=metric_map,
                grounded_tables=grounded_tables,
                grounded_fields=grounded_fields,
            )
        )
        evidence.extend(
            self._dimension_evidence(
                question=question,
                request=request,
                dimension_map=dimension_map,
                grounded_tables=grounded_tables,
                grounded_fields=grounded_fields,
            )
        )
        evidence.extend(
            self._filter_evidence(
                request=request,
                dimension_map=dimension_map,
                grounded_tables=grounded_tables,
                grounded_fields=grounded_fields,
            )
        )
        evidence.extend(
            self._time_evidence(
                request=request,
                metric_map=metric_map,
                grounded_tables=grounded_tables,
                grounded_fields=grounded_fields,
            )
        )
        evidence.extend(
            self._sensitive_field_evidence(
                request=request,
                semantic=semantic,
                metric_map=metric_map,
                dimension_map=dimension_map,
            )
        )
        evidence.extend(self._role_scope_evidence(role_scope_trace or []))
        evidence.extend(self._join_path_evidence(grounded_context))
        evidence.append(self._token_budget_evidence(grounded_context))

        by_scope: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in evidence:
            scope = str(item.get("scope") or "unknown")
            by_scope[scope].append(item)

        return {
            "version": self.version,
            "summary": self._summary(evidence, grounded_context, role_scope_trace or []),
            "by_scope": dict(by_scope),
            "evidence": evidence,
        }

    def _metric_evidence(
        self,
        *,
        question: str,
        request: StructuredQueryRequest,
        metric_map: dict[str, Any],
        grounded_tables: set[str],
        grounded_fields: set[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        requested_metrics = list(dict.fromkeys([*request.metrics, *[item.metric_name for item in request.metric_filters]]))
        for metric_name in requested_metrics:
            metric = metric_map.get(metric_name)
            if metric is None:
                evidence.append(
                    self._item(
                        scope="metric",
                        name=metric_name,
                        status="missing_semantic_definition",
                        source="structured_request",
                        reasons=["指标不在语义模型中"],
                    )
                )
                continue
            fields = sorted(self._extract_expression_fields(metric.expression))
            status = self._grounded_status(metric.source_table, fields, grounded_tables, grounded_fields)
            evidence.append(
                self._item(
                    scope="metric",
                    name=metric_name,
                    status=status,
                    source="structured_request",
                    table=metric.source_table,
                    fields=fields,
                    matched_terms=self._matched_terms(
                        question,
                        [metric.name, metric.display_name, *list(metric.synonyms or [])],
                    ),
                    reasons=self._grounding_reasons(status),
                )
            )
        return evidence

    def _dimension_evidence(
        self,
        *,
        question: str,
        request: StructuredQueryRequest,
        dimension_map: dict[str, Any],
        grounded_tables: set[str],
        grounded_fields: set[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        dimension_names = list(
            dict.fromkeys(
                [
                    *request.dimensions,
                    *([request.drilldown_target] if request.drilldown_target else []),
                    *request.partition_dimensions,
                ]
            )
        )
        for dimension_name in dimension_names:
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                evidence.append(
                    self._item(
                        scope="dimension",
                        name=dimension_name,
                        status="missing_semantic_definition",
                        source="structured_request",
                        reasons=["维度不在语义模型中"],
                    )
                )
                continue
            status = self._grounded_status(
                dimension.source_table,
                [dimension.column],
                grounded_tables,
                grounded_fields,
            )
            evidence.append(
                self._item(
                    scope="dimension",
                    name=dimension_name,
                    status=status,
                    source="structured_request",
                    table=dimension.source_table,
                    fields=[dimension.column],
                    matched_terms=self._matched_terms(
                        question,
                        [dimension.name, dimension.display_name, *list(dimension.synonyms or [])],
                    ),
                    reasons=self._grounding_reasons(status),
                )
            )
        return evidence

    def _filter_evidence(
        self,
        *,
        request: StructuredQueryRequest,
        dimension_map: dict[str, Any],
        grounded_tables: set[str],
        grounded_fields: set[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        for index, filter_item in enumerate([*request.filters, *request.scoped_filters], start=1):
            dimension_name = filter_item.dimension_name
            dimension = dimension_map.get(dimension_name)
            source = "role_scope" if filter_item in request.scoped_filters else "structured_request"
            if dimension is None:
                evidence.append(
                    self._item(
                        scope="filter",
                        name=dimension_name or f"filter_{index}",
                        status="missing_semantic_definition",
                        source=source,
                        operator=filter_item.operator,
                        value=filter_item.value,
                        reasons=["过滤维度不在语义模型中"],
                    )
                )
                continue
            status = self._grounded_status(
                dimension.source_table,
                [dimension.column],
                grounded_tables,
                grounded_fields,
            )
            evidence.append(
                self._item(
                    scope="filter",
                    name=dimension_name,
                    status=status,
                    source=source,
                    table=dimension.source_table,
                    fields=[dimension.column],
                    operator=filter_item.operator,
                    value=filter_item.value,
                    reasons=self._grounding_reasons(status),
                )
            )
        return evidence

    def _time_evidence(
        self,
        *,
        request: StructuredQueryRequest,
        metric_map: dict[str, Any],
        grounded_tables: set[str],
        grounded_fields: set[tuple[str, str]],
    ) -> list[dict[str, Any]]:
        if not request.time_range:
            return [
                self._item(
                    scope="time",
                    name="time_range",
                    status="not_requested",
                    source="structured_request",
                    reasons=["本次问题未提供明确时间范围"],
                )
            ]
        time_columns: list[tuple[str, str]] = []
        for metric_name in request.metrics:
            metric = metric_map.get(metric_name)
            if metric is not None and metric.default_time_column:
                time_columns.append((metric.source_table, metric.default_time_column))
        fields = sorted({field for _, field in time_columns})
        status = (
            "grounded"
            if time_columns
            and all(table in grounded_tables and (table, field) in grounded_fields for table, field in time_columns)
            else "missing_grounded_field"
            if time_columns
            else "missing_time_column"
        )
        return [
            self._item(
                scope="time",
                name="time_range",
                status=status,
                source="structured_request",
                fields=fields,
                value=dict(request.time_range),
                reasons=self._grounding_reasons(status),
            )
        ]

    def _sensitive_field_evidence(
        self,
        *,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        metric_map: dict[str, Any],
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        requested_fields = self._requested_semantic_fields(request, metric_map, dimension_map)
        evidence: list[dict[str, Any]] = []
        for policy in semantic.sensitive_fields:
            table = self._read_string(policy, "table")
            field = self._read_string(policy, "field")
            access = self._read_string(policy, "access") or "unknown"
            if not table or not field:
                continue
            key = (table, field)
            if key not in requested_fields:
                continue
            evidence.append(
                self._item(
                    scope="sensitive_field",
                    name=f"{table}.{field}",
                    status=access.lower(),
                    source="semantic_policy",
                    table=table,
                    fields=[field],
                    reasons=[f"命中敏感字段策略：{access}"],
                )
            )
        return evidence

    def _role_scope_evidence(self, role_scope_trace: list[dict[str, Any]]) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        for entry in role_scope_trace:
            role = entry.get("role")
            for filter_item in entry.get("applied_filters", []) or []:
                if not isinstance(filter_item, dict):
                    continue
                evidence.append(
                    self._item(
                        scope="role_scope",
                        name=str(filter_item.get("dimension_name") or "role_filter"),
                        status="applied",
                        source="role_policy",
                        operator=filter_item.get("operator"),
                        value=filter_item.get("value"),
                        role=role,
                        reasons=["角色范围过滤已下沉到结构化请求"],
                    )
                )
            for filter_item in entry.get("skipped_filters", []) or []:
                if not isinstance(filter_item, dict):
                    continue
                evidence.append(
                    self._item(
                        scope="role_scope",
                        name=str(filter_item.get("dimension_name") or "role_filter"),
                        status="skipped",
                        source="role_policy",
                        operator=filter_item.get("operator"),
                        value=filter_item.get("value"),
                        role=role,
                        reasons=[str(filter_item.get("reason") or "角色范围过滤未应用")],
                    )
                )
        return evidence

    def _join_path_evidence(self, grounded_context: dict[str, Any]) -> list[dict[str, Any]]:
        evidence: list[dict[str, Any]] = []
        for item in grounded_context.get("join_path_candidates", []) or []:
            if not isinstance(item, dict):
                continue
            evidence.append(
                self._item(
                    scope="join_path",
                    name=f"{item.get('from_table')}->{item.get('to_table')}",
                    status="candidate",
                    source="schema_relation_graph",
                    path=item.get("path", []),
                    reasons=[f"关联路径长度 {item.get('path_length')}"],
                )
            )
        return evidence

    def _token_budget_evidence(self, grounded_context: dict[str, Any]) -> dict[str, Any]:
        token_stats = grounded_context.get("token_stats", {})
        if not isinstance(token_stats, dict):
            token_stats = {}
        status = "trimmed" if token_stats.get("trimmed") else "within_budget"
        return self._item(
            scope="token_budget",
            name="grounding_context_budget",
            status=status,
            source="grounding_service",
            value={
                "estimated_tokens": token_stats.get("estimated_tokens"),
                "budget": token_stats.get("budget"),
                "required_tables_preserved": token_stats.get("required_tables_preserved"),
            },
            reasons=["grounding 上下文发生裁剪"] if status == "trimmed" else ["grounding 上下文未超过预算"],
        )

    def _summary(
        self,
        evidence: list[dict[str, Any]],
        grounded_context: dict[str, Any],
        role_scope_trace: list[dict[str, Any]],
    ) -> dict[str, Any]:
        status_counts: dict[str, int] = defaultdict(int)
        scope_counts: dict[str, int] = defaultdict(int)
        for item in evidence:
            status_counts[str(item.get("status") or "unknown")] += 1
            scope_counts[str(item.get("scope") or "unknown")] += 1
        token_stats = grounded_context.get("token_stats", {})
        role_scope_applied_count = sum(
            len(entry.get("applied_filters", []) or [])
            for entry in role_scope_trace
            if isinstance(entry, dict)
        )
        role_scope_skipped_count = sum(
            len(entry.get("skipped_filters", []) or [])
            for entry in role_scope_trace
            if isinstance(entry, dict)
        )
        return {
            "total_count": len(evidence),
            "status_counts": dict(status_counts),
            "scope_counts": dict(scope_counts),
            "sensitive_field_count": scope_counts.get("sensitive_field", 0),
            "role_scope_applied_filter_count": role_scope_applied_count,
            "role_scope_skipped_filter_count": role_scope_skipped_count,
            "join_path_count": scope_counts.get("join_path", 0),
            "trimmed": bool(token_stats.get("trimmed")) if isinstance(token_stats, dict) else False,
            "required_tables_preserved": bool(token_stats.get("required_tables_preserved", True))
            if isinstance(token_stats, dict)
            else True,
        }

    def _requested_semantic_fields(
        self,
        request: StructuredQueryRequest,
        metric_map: dict[str, Any],
        dimension_map: dict[str, Any],
    ) -> set[tuple[str, str]]:
        fields: set[tuple[str, str]] = set()
        for metric_name in [*request.metrics, *[item.metric_name for item in request.metric_filters]]:
            metric = metric_map.get(metric_name)
            if metric is None:
                continue
            fields.update((metric.source_table, field) for field in self._extract_expression_fields(metric.expression))
            if metric.default_time_column:
                fields.add((metric.source_table, metric.default_time_column))
        dimension_names = [
            *request.dimensions,
            *([request.drilldown_target] if request.drilldown_target else []),
            *request.partition_dimensions,
            *[item.dimension_name for item in request.filters if item.dimension_name],
            *[item.dimension_name for item in request.scoped_filters if item.dimension_name],
        ]
        for dimension_name in dimension_names:
            dimension = dimension_map.get(dimension_name)
            if dimension is not None:
                fields.add((dimension.source_table, dimension.column))
        return fields

    def _grounded_status(
        self,
        table: str,
        fields: list[str],
        grounded_tables: set[str],
        grounded_fields: set[tuple[str, str]],
    ) -> str:
        if table not in grounded_tables:
            return "missing_grounded_table"
        if any((table, field) not in grounded_fields for field in fields):
            return "missing_grounded_field"
        return "grounded"

    @staticmethod
    def _grounding_reasons(status: str) -> list[str]:
        return {
            "grounded": ["语义对象所需表和字段已进入 grounding 上下文"],
            "missing_grounded_table": ["语义对象所需表未进入 grounding 上下文"],
            "missing_grounded_field": ["语义对象所需字段未进入 grounding 上下文"],
            "missing_time_column": ["指标未配置默认时间字段"],
            "not_requested": ["本轮请求未要求该语义槽位"],
        }.get(status, [status])

    @staticmethod
    def _grounded_table_names(grounded_context: dict[str, Any]) -> set[str]:
        table_names: set[str] = set()
        for table in grounded_context.get("candidate_tables", []) or []:
            if not isinstance(table, dict):
                continue
            table_name = table.get("name")
            if isinstance(table_name, str):
                table_names.add(table_name)
        return table_names

    @staticmethod
    def _grounded_fields(grounded_context: dict[str, Any]) -> set[tuple[str, str]]:
        fields: set[tuple[str, str]] = set()
        for table in grounded_context.get("candidate_tables", []) or []:
            if not isinstance(table, dict) or not isinstance(table.get("name"), str):
                continue
            table_name = table["name"]
            for column in table.get("columns", []) or []:
                if isinstance(column, dict) and isinstance(column.get("name"), str):
                    fields.add((table_name, column["name"]))
        return fields

    @staticmethod
    def _matched_terms(question: str, terms: list[Any]) -> list[str]:
        matched: list[str] = []
        for term in terms:
            if isinstance(term, str) and term and term in question and term not in matched:
                matched.append(term)
        return matched

    @staticmethod
    def _extract_expression_fields(expression: str) -> set[str]:
        return {
            token
            for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expression or "")
            if token.upper() not in {"SUM", "COUNT", "AVG", "MIN", "MAX", "DISTINCT", "CASE", "WHEN", "THEN", "ELSE", "END"}
        }

    @staticmethod
    def _read_string(item: Any, key: str) -> str | None:
        value = item.get(key) if isinstance(item, dict) else getattr(item, key, None)
        return value if isinstance(value, str) and value else None

    @staticmethod
    def _item(scope: str, name: str, status: str, source: str, **payload: Any) -> dict[str, Any]:
        item = {
            "scope": scope,
            "name": name,
            "status": status,
            "source": source,
        }
        for key, value in payload.items():
            if value is None or value == [] or value == {}:
                continue
            item[key] = value
        return item
