"""Schema grounding service — 从原 planning_service.py 提取。

此模块负责将用户自然语言查询与数据源 schema 进行语义对齐（grounding），
包括关键词匹配、语义层必选对象收集、关系图遍历、token 预算裁剪等。
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from app.domain.semantic.grounding_evidence_service import GroundingEvidenceService
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class GroundingService:
    """Schema grounding: 将自然语言查询与数据源 schema 语义对齐。"""

    def __init__(self, *, evidence_service: GroundingEvidenceService | None = None) -> None:
        self.evidence_service = evidence_service or GroundingEvidenceService()

    def ground_schema(
        self,
        question: str,
        request: StructuredQueryRequest,
        snapshot: dict[str, Any],
        semantic: SemanticConfig,
        *,
        token_budget: int = 8192,
    ) -> dict[str, Any]:
        tables = snapshot.get("tables", [])
        if not tables:
            grounded_context: dict[str, Any] = {
                "dialect": str(snapshot.get("dialect") or "mysql").strip().lower(),
                "candidate_tables": [],
                "candidate_fields": [],
                "required_tables": [],
                "required_fields": [],
                "grounding_candidates": [],
                "join_path_candidates": [],
                "token_stats": {
                    "estimated_tokens": 0,
                    "budget": token_budget,
                    "trimmed": False,
                    "required_tables_preserved": True,
                    "budget_overflow_for_required": False,
                    "forced_required_tables": [],
                },
            }
            grounded_context["grounding_evidence"] = self.build_grounding_evidence(
                question,
                request,
                semantic,
                grounded_context,
            )
            return grounded_context

        metric_map = {metric.name: metric for metric in semantic.metrics}
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        keyword_terms = self._collect_keywords(question, request, semantic)
        keyword_terms_lower = {term.lower() for term in keyword_terms if term}
        required_tables, required_fields = self._collect_required_objects(
            request, semantic, metric_map, dimension_map
        )
        relation_graph = self._build_relation_graph(tables, semantic)
        strict_grounding = self._request_has_structured_grounding_anchor(request)

        table_candidates: list[dict[str, Any]] = []
        for table in tables:
            table_name = table.get("name", "")
            columns = table.get("columns", [])
            reasons: list[str] = []
            field_candidates: list[dict[str, Any]] = []
            table_score = 0
            table_related_to_required = bool(
                (relation_graph.get(table_name) or set()) & required_tables
            )
            allow_lexical_grounding = (
                not strict_grounding or table_name in required_tables or table_related_to_required
            )

            if table_name in required_tables:
                table_score += 8
                reasons.append("语义层或结构化请求要求该表必选")
            if request.business_object and request.business_object == table_name:
                table_score += 5
                reasons.append("业务主体直接命中该表")
            if allow_lexical_grounding and table_name and table_name.lower() in question.lower():
                table_score += 3
                reasons.append("问题文本直接提到表名")
            if table_name == semantic.default_entity_table:
                table_score += 2
                reasons.append("命中默认实体表")

            for column in columns:
                field_name = column.get("name", "")
                field_score = 0
                field_reasons: list[str] = []
                lowered_field = field_name.lower()
                if field_name in required_fields.get(table_name, set()):
                    field_score += 7
                    field_reasons.append("语义层必选字段")
                if allow_lexical_grounding and lowered_field in keyword_terms_lower:
                    field_score += 4
                    field_reasons.append("字段名与问题关键词直接匹配")
                elif allow_lexical_grounding and any(
                    keyword in lowered_field or lowered_field in keyword
                    for keyword in keyword_terms_lower
                    if keyword
                ):
                    field_score += 2
                    field_reasons.append("字段名与问题关键词近似匹配")
                if field_score > 0:
                    field_candidates.append(
                        {
                            "name": field_name,
                            "type": column.get("type"),
                            "nullable": bool(column.get("nullable", True)),
                            "default": column.get("default"),
                            "score": field_score,
                            "reasons": field_reasons,
                        }
                    )
                    table_score += min(field_score, 4)

            if (relation_graph.get(table_name) or set()) & required_tables:
                table_score += 2
                reasons.append("与必选表存在外键关联")

            if table_score > 0:
                table_candidates.append(
                    {
                        "name": table_name,
                        "columns": columns,
                        "foreign_keys": table.get("foreign_keys", []),
                        "score": table_score,
                        "reasons": reasons,
                        "field_candidates": field_candidates,
                    }
                )

        if not table_candidates:
            table_candidates = [
                {
                    "name": table.get("name", ""),
                    "columns": table.get("columns", []),
                    "foreign_keys": table.get("foreign_keys", []),
                    "score": 1 if index == 0 else 0,
                    "reasons": ["未命中显式关键词，保留默认候选表"] if index == 0 else [],
                    "field_candidates": [],
                }
                for index, table in enumerate(tables[:3])
            ]

        expanded_candidates = self._expand_related_tables(
            table_candidates, tables, relation_graph, required_tables
        )
        expanded_candidates.sort(key=lambda item: (item["score"], item["name"]), reverse=True)
        grounding_candidates = self._build_grounding_candidates(
            expanded_candidates, required_tables
        )
        join_path_candidates = self._build_join_path_candidates(required_tables, relation_graph)
        grounded_tables, trim_result = self._trim_tables_by_budget(
            expanded_candidates,
            required_fields,
            required_tables,
            token_budget,
        )

        candidate_fields: list[dict[str, Any]] = []
        for table in grounded_tables:
            for column in table.get("columns", []):
                candidate_fields.append(
                    {
                        "table": table.get("name", ""),
                        "field": column.get("name", ""),
                        "score": column.get("score", 0),
                        "reasons": column.get("reasons", []),
                    }
                )

        estimated_tokens = self._estimate_tokens(grounded_tables)
        grounded_context = {
            "dialect": str(snapshot.get("dialect") or "mysql").strip().lower(),
            "candidate_tables": grounded_tables,
            "candidate_fields": candidate_fields[:30],
            "required_tables": sorted(required_tables),
            "required_fields": {
                table_name: sorted(fields)
                for table_name, fields in required_fields.items()
                if fields
            },
            "grounding_candidates": grounding_candidates,
            "join_path_candidates": join_path_candidates,
            "token_stats": {
                "estimated_tokens": estimated_tokens,
                "budget": token_budget,
                "trimmed": trim_result["trimmed"],
                "required_tables_preserved": trim_result["required_tables_preserved"],
                "budget_overflow_for_required": trim_result["budget_overflow_for_required"],
                "forced_required_tables": trim_result["forced_required_tables"],
            },
        }
        grounded_context["grounding_evidence"] = self.build_grounding_evidence(
            question,
            request,
            semantic,
            grounded_context,
        )
        return grounded_context

    def build_grounding_evidence(
        self,
        question: str,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        *,
        role_scope_trace: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return self.evidence_service.build(
            question=question,
            request=request,
            semantic=semantic,
            grounded_context=grounded_context,
            role_scope_trace=role_scope_trace,
        )

    # ── helpers ──────────────────────────────────────────────────

    def _collect_keywords(
        self, question: str, request: StructuredQueryRequest, semantic: SemanticConfig
    ) -> set[str]:
        keywords: set[str] = set()
        question_tokens = [
            token for token in re.split(r"[^A-Za-z0-9_\u4e00-\u9fff]+", question) if token
        ]
        keywords.update(question_tokens)
        if request.business_object:
            keywords.add(request.business_object)
        if request.comparison_basis:
            keywords.add(request.comparison_basis)
        for metric_name in request.metrics:
            keywords.add(metric_name)
            metric = next((item for item in semantic.metrics if item.name == metric_name), None)
            if metric:
                keywords.update(filter(None, [metric.display_name, *metric.synonyms]))
                keywords.update(self._extract_expression_fields(metric.expression))
        for metric_filter in request.metric_filters:
            if metric_filter.metric_name:
                keywords.add(metric_filter.metric_name)
            if metric_filter.value is not None:
                keywords.add(str(metric_filter.value))
        for dimension_name in request.dimensions:
            keywords.add(dimension_name)
            dimension = next(
                (item for item in semantic.dimensions if item.name == dimension_name), None
            )
            if dimension:
                keywords.update(
                    filter(None, [dimension.display_name, *dimension.synonyms, dimension.column])
                )
        if request.drilldown_target:
            keywords.add(request.drilldown_target)
            drilldown_dimension = next(
                (item for item in semantic.dimensions if item.name == request.drilldown_target),
                None,
            )
            if drilldown_dimension:
                keywords.update(
                    filter(
                        None,
                        [
                            drilldown_dimension.display_name,
                            *drilldown_dimension.synonyms,
                            drilldown_dimension.column,
                        ],
                    )
                )
        for partition_dimension in request.partition_dimensions:
            keywords.add(partition_dimension)
            dimension = next(
                (item for item in semantic.dimensions if item.name == partition_dimension), None
            )
            if dimension:
                keywords.update(
                    filter(None, [dimension.display_name, *dimension.synonyms, dimension.column])
                )
        for filter_item in request.filters:
            if filter_item.dimension_name:
                keywords.add(str(filter_item.dimension_name))
            if filter_item.value is not None:
                keywords.add(str(filter_item.value))
        for scoped_filter in request.scoped_filters:
            if scoped_filter.dimension_name:
                keywords.add(str(scoped_filter.dimension_name))
            if scoped_filter.value is not None:
                keywords.add(str(scoped_filter.value))
        return {keyword for keyword in keywords if keyword}

    def _request_has_structured_grounding_anchor(self, request: StructuredQueryRequest) -> bool:
        return bool(
            request.business_object
            or request.metrics
            or request.metric_filters
            or request.dimensions
            or request.drilldown_target
            or request.partition_dimensions
            or request.filters
        )

    def _collect_required_objects(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        metric_map: dict[str, Any],
        dimension_map: dict[str, Any],
    ) -> tuple[set[str], dict[str, set[str]]]:
        required_tables: set[str] = set()
        required_fields: dict[str, set[str]] = defaultdict(set)

        if request.business_object:
            required_tables.add(request.business_object)

        for metric_name in request.metrics:
            metric = metric_map.get(metric_name)
            if not metric:
                continue
            required_tables.add(metric.source_table)
            required_fields[metric.source_table].update(
                self._extract_expression_fields(metric.expression)
            )
            if metric.default_time_column:
                required_fields[metric.source_table].add(metric.default_time_column)
        for metric_filter in request.metric_filters:
            metric = metric_map.get(metric_filter.metric_name)
            if not metric:
                continue
            required_tables.add(metric.source_table)
            required_fields[metric.source_table].update(
                self._extract_expression_fields(metric.expression)
            )
            if metric.default_time_column:
                required_fields[metric.source_table].add(metric.default_time_column)

        filter_dimensions = {item.dimension_name for item in request.filters if item.dimension_name}
        scoped_filter_dimensions = {
            item.dimension_name for item in request.scoped_filters if item.dimension_name
        }
        for dimension_name in [
            *request.dimensions,
            *([request.drilldown_target] if request.drilldown_target else []),
            *request.partition_dimensions,
            *filter_dimensions,
            *scoped_filter_dimensions,
        ]:
            dimension = dimension_map.get(dimension_name)
            if not dimension:
                continue
            required_tables.add(dimension.source_table)
            required_fields[dimension.source_table].add(dimension.column)

        if semantic.default_entity_table:
            required_tables.add(semantic.default_entity_table)

        return required_tables, required_fields

    def _build_relation_graph(
        self,
        tables: list[dict[str, Any]],
        semantic: SemanticConfig | None = None,
    ) -> dict[str, set[str]]:
        graph: dict[str, set[str]] = defaultdict(set)
        for table in tables:
            table_name = table.get("name", "")
            if not table_name:
                continue
            for foreign_key in table.get("foreign_keys", []):
                referred_table = foreign_key.get("referred_table") or foreign_key.get("ref_table")
                if not referred_table:
                    continue
                graph[table_name].add(referred_table)
                graph[referred_table].add(table_name)
        if semantic is not None:
            for relation in semantic.join_relations:
                from_table = str(getattr(relation, "from_table", "") or "").strip()
                to_table = str(getattr(relation, "to_table", "") or "").strip()
                if not from_table or not to_table:
                    continue
                graph[from_table].add(to_table)
                graph[to_table].add(from_table)
        return graph

    def _expand_related_tables(
        self,
        table_candidates: list[dict[str, Any]],
        all_tables: list[dict[str, Any]],
        relation_graph: dict[str, set[str]],
        required_tables: set[str],
    ) -> list[dict[str, Any]]:
        candidate_map = {item["name"]: item for item in table_candidates if item.get("name")}
        all_table_map = {item.get("name", ""): item for item in all_tables if item.get("name")}
        seed_tables = set(required_tables) or set(candidate_map.keys())

        for table_name in list(seed_tables):
            for related_table in relation_graph.get(table_name, set()):
                if related_table in candidate_map:
                    candidate_map[related_table]["score"] += 2
                    candidate_map[related_table]["reasons"].append(f"通过外键与 {table_name} 关联")
                    continue
                raw_table = all_table_map.get(related_table)
                if not raw_table:
                    continue
                candidate_map[related_table] = {
                    "name": related_table,
                    "columns": raw_table.get("columns", []),
                    "foreign_keys": raw_table.get("foreign_keys", []),
                    "score": 2,
                    "reasons": [f"通过外键与 {table_name} 关联"],
                    "field_candidates": [],
                }
        return list(candidate_map.values())

    def _build_grounding_candidates(
        self,
        table_candidates: list[dict[str, Any]],
        required_tables: set[str],
    ) -> list[dict[str, Any]]:
        grounding_candidates: list[dict[str, Any]] = []
        for item in table_candidates[:8]:
            field_candidates = item.get("field_candidates", [])
            grounding_candidates.append(
                {
                    "table": item.get("name", ""),
                    "score": item.get("score", 0),
                    "required": item.get("name", "") in required_tables,
                    "reasons": list(dict.fromkeys(item.get("reasons", [])))[:3],
                    "matched_fields": [
                        field.get("name", "")
                        for field in sorted(
                            field_candidates,
                            key=lambda field: (field.get("score", 0), field.get("name", "")),
                            reverse=True,
                        )[:5]
                        if field.get("name")
                    ],
                }
            )
        return grounding_candidates

    def _build_join_path_candidates(
        self,
        required_tables: set[str],
        relation_graph: dict[str, set[str]],
    ) -> list[dict[str, Any]]:
        ordered_tables = sorted(table for table in required_tables if table)
        candidates: list[dict[str, Any]] = []
        for index, source in enumerate(ordered_tables):
            for target in ordered_tables[index + 1 :]:
                path = self._shortest_relation_path(source, target, relation_graph)
                if not path or len(path) <= 1:
                    continue
                candidates.append(
                    {
                        "from_table": source,
                        "to_table": target,
                        "path": path,
                        "path_length": len(path) - 1,
                    }
                )
        return candidates[:8]

    def _shortest_relation_path(
        self,
        source: str,
        target: str,
        relation_graph: dict[str, set[str]],
    ) -> list[str]:
        if source == target:
            return [source]
        visited = {source}
        queue: list[list[str]] = [[source]]
        while queue:
            path = queue.pop(0)
            current = path[-1]
            for neighbor in sorted(relation_graph.get(current, set())):
                if neighbor in visited:
                    continue
                next_path = [*path, neighbor]
                if neighbor == target:
                    return next_path
                visited.add(neighbor)
                queue.append(next_path)
        return []

    def _trim_tables_by_budget(
        self,
        table_candidates: list[dict[str, Any]],
        required_fields: dict[str, set[str]],
        required_tables: set[str],
        token_budget: int,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        grounded_tables: list[dict[str, Any]] = []
        used_tokens = 0
        trimmed = False
        budget_overflow_for_required = False
        forced_required_tables: list[str] = []

        required_candidates = [
            table for table in table_candidates if table.get("name") in required_tables
        ]
        optional_candidates = [
            table for table in table_candidates if table.get("name") not in required_tables
        ]

        for table in [*required_candidates, *optional_candidates]:
            table_name = table.get("name", "")
            is_required = table_name in required_tables
            required_table_fields = required_fields.get(table_name, set())
            if is_required and any(
                existing.get("name") == table_name for existing in grounded_tables
            ):
                continue

            table_payload = self._serialize_table_candidate(table, required_fields)
            estimated_tokens = self._estimate_tokens(table_payload)
            available_budget = max(token_budget - used_tokens, 0)
            if available_budget <= 0:
                if is_required:
                    forced_payload = self._force_required_table_payload(
                        table_payload, required_table_fields
                    )
                    grounded_tables.append(forced_payload)
                    used_tokens += self._estimate_tokens(forced_payload)
                    forced_required_tables.append(table_name)
                    budget_overflow_for_required = True
                else:
                    trimmed = True
                continue
            if estimated_tokens <= available_budget:
                grounded_tables.append(table_payload)
                used_tokens += estimated_tokens
                continue

            minimized_payload = self._shrink_table_payload(table_payload, required_table_fields)
            minimized_tokens = self._estimate_tokens(minimized_payload)
            if minimized_tokens <= available_budget:
                grounded_tables.append(minimized_payload)
                used_tokens += minimized_tokens
                trimmed = True
                continue

            ultra_minimal_payload = self._minimize_table_payload(
                minimized_payload, required_table_fields
            )
            ultra_minimal_tokens = self._estimate_tokens(ultra_minimal_payload)
            if ultra_minimal_tokens <= available_budget:
                grounded_tables.append(ultra_minimal_payload)
                used_tokens += ultra_minimal_tokens
                trimmed = True
                continue
            if is_required:
                forced_payload = self._force_required_table_payload(
                    table_payload, required_table_fields
                )
                grounded_tables.append(forced_payload)
                used_tokens += self._estimate_tokens(forced_payload)
                forced_required_tables.append(table_name)
                trimmed = True
                budget_overflow_for_required = True
                continue
            trimmed = True

        grounded_table_names = {table.get("name") for table in grounded_tables if table.get("name")}
        return grounded_tables, {
            "trimmed": trimmed,
            "required_tables_preserved": required_tables.issubset(grounded_table_names),
            "budget_overflow_for_required": budget_overflow_for_required,
            "forced_required_tables": sorted(name for name in forced_required_tables if name),
        }

    def _serialize_table_candidate(
        self,
        table: dict[str, Any],
        required_fields: dict[str, set[str]],
    ) -> dict[str, Any]:
        table_name = table.get("name", "")
        candidate_scores = {item["name"]: item for item in table.get("field_candidates", [])}
        required = required_fields.get(table_name, set())
        columns = []
        for column in table.get("columns", []):
            column_name = column.get("name", "")
            candidate = candidate_scores.get(column_name)
            base_score = 7 if column_name in required else 0
            score = max(base_score, candidate.get("score", 0) if candidate else 0)
            reasons = []
            if column_name in required:
                reasons.append("必选字段")
            if candidate:
                reasons.extend(candidate.get("reasons", []))
            columns.append(
                {
                    "name": column_name,
                    "score": score,
                    "reasons": list(dict.fromkeys(reasons)),
                }
            )
        columns.sort(key=lambda item: (item["score"], item["name"]), reverse=True)
        return {
            "name": table_name,
            "score": table.get("score", 0),
            "reasons": list(dict.fromkeys(table.get("reasons", []))),
            "columns": columns,
            "foreign_keys": self._normalize_foreign_keys(table.get("foreign_keys", [])),
        }

    def _shrink_table_payload(
        self, table_payload: dict[str, Any], required_fields: set[str]
    ) -> dict[str, Any]:
        columns = table_payload.get("columns", [])
        required_columns = [column for column in columns if column.get("name") in required_fields]
        optional_columns = [
            column for column in columns if column.get("name") not in required_fields
        ]
        trimmed_columns = [
            *required_columns,
            *optional_columns[: max(2 - len(required_columns), 0)],
        ]
        if not trimmed_columns:
            trimmed_columns = columns[:2]
        return {
            **table_payload,
            "columns": trimmed_columns,
            "reasons": table_payload.get("reasons", [])[:1],
            "foreign_keys": [],
        }

    def _minimize_table_payload(
        self, table_payload: dict[str, Any], required_fields: set[str]
    ) -> dict[str, Any]:
        columns = table_payload.get("columns", [])
        required_columns = [column for column in columns if column.get("name") in required_fields]
        minimal_columns = required_columns or columns[:1]
        return {
            "name": table_payload.get("name", ""),
            "columns": [{"name": column.get("name", "")} for column in minimal_columns],
            "reasons": [],
            "foreign_keys": [],
        }

    def _force_required_table_payload(
        self, table_payload: dict[str, Any], required_fields: set[str]
    ) -> dict[str, Any]:
        minimal_payload = self._minimize_table_payload(table_payload, required_fields)
        return {
            **minimal_payload,
            "foreign_keys": self._normalize_foreign_keys(table_payload.get("foreign_keys", [])),
        }

    def _normalize_foreign_keys(self, foreign_keys: list[dict[str, Any]]) -> list[dict[str, Any]]:
        normalized: list[dict[str, Any]] = []
        for foreign_key in foreign_keys:
            referred_table = foreign_key.get("referred_table") or foreign_key.get("ref_table")
            if not referred_table:
                continue
            normalized.append(
                {
                    **foreign_key,
                    "referred_table": referred_table,
                }
            )
        return normalized

    def _extract_expression_fields(self, expression: str) -> set[str]:
        keywords = {
            "sum",
            "count",
            "avg",
            "min",
            "max",
            "distinct",
            "case",
            "when",
            "then",
            "else",
            "end",
            "as",
        }
        matches = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", expression or "")
        return {match for match in matches if match.lower() not in keywords}

    def _estimate_tokens(self, payload: Any) -> int:
        from app.utils.token_estimator import estimate_tokens

        return estimate_tokens(payload)
