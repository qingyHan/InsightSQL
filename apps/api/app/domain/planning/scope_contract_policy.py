"""Role-scope and target-table contract policy for planning/execution guards."""

from __future__ import annotations

import json
from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.models.query_contracts import (
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanScopeContractPolicy:
    """Detect role-scope conflicts and SQL target-table scope drift."""

    def __init__(self, join_path_policy: JoinPathPolicy | None = None) -> None:
        self.join_path_policy = join_path_policy or JoinPathPolicy()

    def conflicting_scope_dimensions(self, request: StructuredQueryRequest) -> list[str]:
        conflicts: list[str] = []
        for user_filter in request.filters:
            user_dimension_name = self.filter_dimension_name(user_filter)
            if not user_dimension_name:
                continue
            for scoped_filter in request.scoped_filters:
                if self.filter_dimension_name(scoped_filter) != user_dimension_name:
                    continue
                if self.filter_conditions_conflict(user_filter, scoped_filter):
                    conflicts.append(user_dimension_name)
                    break
        return list(dict.fromkeys(conflicts))

    def unenforceable_scope_dimensions(
        self,
        request: StructuredQueryRequest,
        candidate_table_names: set[str],
        dimension_map: dict[str, Any],
    ) -> list[str]:
        unresolved_dimensions: list[str] = []
        for scoped_filter in request.scoped_filters:
            dimension_name = self.filter_dimension_name(scoped_filter)
            if not dimension_name:
                continue
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                unresolved_dimensions.append(dimension_name)
                continue
            if candidate_table_names and dimension.source_table not in candidate_table_names:
                unresolved_dimensions.append(dimension_name)
        return list(dict.fromkeys(unresolved_dimensions))

    @staticmethod
    def unresolved_role_scope_policy_dimensions(role_scope_trace: Any) -> list[str]:
        unresolved_dimensions: list[str] = []
        if not isinstance(role_scope_trace, list):
            return unresolved_dimensions
        for entry in role_scope_trace:
            if not isinstance(entry, dict):
                continue
            skipped_filters = entry.get("skipped_filters", [])
            if not isinstance(skipped_filters, list):
                continue
            for item in skipped_filters:
                if not isinstance(item, dict):
                    continue
                if str(item.get("reason") or "").strip() != "dimension_not_found":
                    continue
                dimension_name = str(item.get("dimension_name") or "").strip()
                if dimension_name:
                    unresolved_dimensions.append(dimension_name)
        return list(dict.fromkeys(unresolved_dimensions))

    def scope_dimensions_with_unresolved_join_paths(
        self,
        request: StructuredQueryRequest,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
        candidate_table_names: set[str],
    ) -> list[str]:
        if not request.scoped_filters:
            return []
        join_path_tables = self.join_path_table_set(join_path_candidates)

        unresolved_dimensions: list[str] = []
        for scoped_filter in request.scoped_filters:
            dimension_name = self.filter_dimension_name(scoped_filter)
            if not dimension_name:
                continue
            dimension = dimension_map.get(dimension_name)
            if dimension is None:
                continue
            source_table = str(dimension.source_table or "").strip()
            if not source_table or source_table not in candidate_table_names:
                continue
            if source_table == request.business_object:
                continue
            if source_table in join_path_tables:
                continue
            unresolved_dimensions.append(dimension_name)
        return list(dict.fromkeys(unresolved_dimensions))

    def scope_business_object_unreachable(
        self,
        request: StructuredQueryRequest,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> bool:
        business_object = str(request.business_object or "").strip()
        scope_anchor_tables = self.scope_anchor_tables(request, dimension_map)
        if not business_object or not scope_anchor_tables:
            return False
        if business_object in scope_anchor_tables:
            return False
        reachable_tables = self.reachable_scope_tables(scope_anchor_tables, join_path_candidates)
        return business_object not in reachable_tables

    def scope_table_coverage_gaps(
        self,
        request: StructuredQueryRequest,
        required_tables: list[str],
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        scope_anchor_tables = self.scope_anchor_tables(request, dimension_map)
        if not scope_anchor_tables:
            return []
        connected_tables = self.reachable_scope_tables(scope_anchor_tables, join_path_candidates)

        coverage_gaps = [
            table_name
            for table_name in required_tables
            if isinstance(table_name, str) and table_name and table_name not in connected_tables
        ]
        return list(dict.fromkeys(coverage_gaps))

    def scope_sql_target_table_gaps(
        self,
        request: StructuredQueryRequest,
        sql_draft: SqlDraft | None,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        scope_anchor_tables = self.scope_anchor_tables(request, dimension_map)
        if not scope_anchor_tables or not isinstance(sql_draft, SqlDraft):
            return []
        connected_tables = self.reachable_scope_tables(scope_anchor_tables, join_path_candidates)
        sql_target_tables: list[str] = []
        for step in sql_draft.steps:
            sql_target_tables.extend(
                str(table_name).strip()
                for table_name in step.target_tables
                if isinstance(table_name, str) and str(table_name).strip()
            )
        coverage_gaps = [
            table_name for table_name in sql_target_tables if table_name not in connected_tables
        ]
        return list(dict.fromkeys(coverage_gaps))

    def scope_primary_sql_target_table_drift(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> dict[str, Any] | None:
        primary_target_table = self.primary_sql_target_table(sql_draft)
        if not primary_target_table:
            return None
        allowed_primary_tables = self.scope_allowed_primary_tables(
            request,
            semantic,
            join_path_candidates,
            dimension_map,
        )
        if not allowed_primary_tables or primary_target_table in allowed_primary_tables:
            return None
        return {
            "table": primary_target_table,
            "expected_tables": allowed_primary_tables,
        }

    def scope_step_target_table_drifts(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        *,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        allowed_primary_tables = self.scope_allowed_primary_tables(
            request,
            semantic,
            join_path_candidates,
            dimension_map,
        )
        if not allowed_primary_tables:
            return []
        drifts: list[dict[str, Any]] = []
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if (
                not step_id
                or step_id == "main"
                or str(step.execution_mode or "").strip().lower() != "sql"
            ):
                continue
            primary_table = next(
                (
                    str(table_name).strip()
                    for table_name in step.target_tables
                    if isinstance(table_name, str) and str(table_name).strip()
                ),
                None,
            )
            if not primary_table or primary_table in allowed_primary_tables:
                continue
            drifts.append(
                {
                    "step_id": step_id,
                    "table": primary_table,
                    "expected_tables": allowed_primary_tables,
                }
            )
        return drifts

    def scope_derived_source_step_drifts(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        *,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        allowed_primary_tables = self.scope_allowed_primary_tables(
            request,
            semantic,
            join_path_candidates,
            dimension_map,
        )
        if not allowed_primary_tables:
            return []
        sql_step_primary_tables = {
            str(step.step_id).strip(): primary_table
            for step in sql_draft.steps
            if str(getattr(step, "execution_mode", "") or "").strip().lower() == "sql"
            for primary_table in [self.step_primary_sql_target_table(step)]
            if str(step.step_id).strip() and primary_table
        }
        drifts: list[dict[str, Any]] = []
        for step in sql_draft.steps:
            if str(getattr(step, "execution_mode", "") or "").strip().lower() != "derived":
                continue
            source_step_ids = self.derived_source_step_ids(step)
            drifted_source_step_ids = [
                source_step_id
                for source_step_id in source_step_ids
                if sql_step_primary_tables.get(source_step_id)
                not in (None, *allowed_primary_tables)
            ]
            if not drifted_source_step_ids:
                continue
            drifts.append(
                {
                    "step_id": str(step.step_id or "").strip() or "derived",
                    "source_step_ids": "、".join(drifted_source_step_ids),
                }
            )
        return drifts

    def scope_allowed_primary_tables(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        scope_anchor_tables = self.scope_anchor_tables(request, dimension_map)
        if not scope_anchor_tables:
            return []
        reachable_tables = self.reachable_scope_tables(scope_anchor_tables, join_path_candidates)
        metric_map = {metric.name: metric for metric in semantic.metrics}
        candidate_tables: list[str] = []
        if request.business_object:
            candidate_tables.append(str(request.business_object).strip())
        candidate_tables.extend(
            str(metric_map[metric_name].source_table).strip()
            for metric_name in request.metrics
            if metric_name in metric_map and str(metric_map[metric_name].source_table or "").strip()
        )
        if semantic.default_entity_table:
            candidate_tables.append(str(semantic.default_entity_table).strip())
        allowed_tables = [
            table_name
            for table_name in candidate_tables
            if table_name and table_name in reachable_tables
        ]
        return list(dict.fromkeys(allowed_tables))

    def scope_anchor_tables(
        self,
        request: StructuredQueryRequest,
        dimension_map: dict[str, Any],
    ) -> set[str]:
        return {
            str(dimension.source_table).strip()
            for scoped_filter in request.scoped_filters
            for dimension_name in [self.filter_dimension_name(scoped_filter)]
            for dimension in [dimension_map.get(dimension_name)]
            if dimension is not None and str(dimension.source_table or "").strip()
        }

    def reachable_scope_tables(
        self,
        scope_anchor_tables: set[str],
        join_path_candidates: Any,
    ) -> set[str]:
        connected_tables = set(scope_anchor_tables)
        join_path_sets = self.join_path_sets(join_path_candidates)
        expanded = True
        while expanded:
            expanded = False
            for path_tables in join_path_sets:
                if connected_tables & path_tables and not path_tables.issubset(connected_tables):
                    connected_tables.update(path_tables)
                    expanded = True
        return connected_tables

    def join_path_table_set(self, join_path_candidates: Any) -> set[str]:
        return self.join_path_policy.table_set(join_path_candidates)

    def join_path_sets(self, join_path_candidates: Any) -> list[set[str]]:
        return self.join_path_policy.path_sets(join_path_candidates)

    @staticmethod
    def primary_sql_target_table(sql_draft: SqlDraft | None) -> str | None:
        if not isinstance(sql_draft, SqlDraft):
            return None
        preferred_steps = [step for step in sql_draft.steps if step.step_id == "main"] or list(
            sql_draft.steps
        )
        for step in preferred_steps:
            normalized = PlanScopeContractPolicy.step_primary_sql_target_table(step)
            if normalized:
                return normalized
        return None

    @staticmethod
    def step_primary_sql_target_table(step: Any) -> str | None:
        for table_name in getattr(step, "target_tables", []) or []:
            normalized = str(table_name).strip()
            if normalized:
                return normalized
        return None

    @staticmethod
    def derived_source_step_ids(step: Any) -> list[str]:
        derived_spec = getattr(step, "derived_spec", None)
        if not isinstance(derived_spec, dict):
            return []
        operation = str(derived_spec.get("operation") or "").strip()
        if operation == "share_of_total":
            source_step_id = str(derived_spec.get("source_step_id") or "").strip()
            return [source_step_id] if source_step_id else []
        if operation == "compare_datasets":
            current_step_id = str(derived_spec.get("current_step_id") or "").strip()
            baseline_step_id = str(derived_spec.get("baseline_step_id") or "").strip()
            return [step_id for step_id in [current_step_id, baseline_step_id] if step_id]
        return []

    @staticmethod
    def filter_dimension_name(filter_condition: Any) -> str:
        if isinstance(filter_condition, dict):
            return str(filter_condition.get("dimension_name") or "").strip()
        return str(getattr(filter_condition, "dimension_name", "") or "").strip()

    @staticmethod
    def filter_operator(filter_condition: Any) -> str:
        if isinstance(filter_condition, dict):
            raw_operator = filter_condition.get("operator") or "="
        else:
            raw_operator = getattr(filter_condition, "operator", "=") or "="
        operator = str(raw_operator).strip()
        return operator.upper() if operator.upper() in {"IN", "LIKE"} else operator

    @staticmethod
    def filter_value(filter_condition: Any) -> Any:
        if isinstance(filter_condition, dict):
            return filter_condition.get("value")
        return getattr(filter_condition, "value", None)

    def filter_conditions_conflict(self, left: Any, right: Any) -> bool:
        left_operator = self.filter_operator(left)
        right_operator = self.filter_operator(right)
        left_value = self.filter_value(left)
        right_value = self.filter_value(right)
        left_key = self.normalize_filter_value(left_value)
        right_key = self.normalize_filter_value(right_value)

        if left_operator == "=" and right_operator == "=":
            return left_key != right_key
        if left_operator == "=" and right_operator == "!=":
            return left_key == right_key
        if left_operator == "!=" and right_operator == "=":
            return left_key == right_key

        left_members = self.filter_value_members(left_operator, left_value)
        right_members = self.filter_value_members(right_operator, right_value)
        if left_operator == "=" and right_members is not None:
            return left_key not in right_members
        if right_operator == "=" and left_members is not None:
            return right_key not in left_members
        if left_members is not None and right_members is not None:
            return left_members.isdisjoint(right_members)
        return False

    def filter_value_members(self, operator: str, value: Any) -> set[str] | None:
        if operator == "=":
            return {self.normalize_filter_value(value)}
        if operator == "IN" and isinstance(value, list):
            return {self.normalize_filter_value(item) for item in value}
        return None

    @staticmethod
    def normalize_filter_value(value: Any) -> str:
        try:
            return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
        except TypeError:
            return str(value)
