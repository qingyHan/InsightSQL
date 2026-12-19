"""Predicate clause policy for SQL compilation."""

from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    RuntimeBinding,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLCompilerPredicatePolicy:
    """Build WHERE/runtime binding predicates without application callbacks."""

    allowed_operators = frozenset({"=", "!=", "<>", ">", "<", ">=", "<=", "IN", "LIKE"})

    def build_filter_clauses(
        self,
        request: StructuredQueryRequest,
        dimension_map: dict[str, Any],
        alias_map: dict[str, str],
        semantic: SemanticConfig,
        target_alias: str,
        target_table_columns: set[str],
    ) -> tuple[list[str], list[str], list[str], list[str], dict[str, Any]]:
        clauses: list[str] = []
        skipped_sensitive_filters: list[str] = []
        masked_sensitive_filters: list[str] = []
        unresolved_filter_dimensions: list[str] = []
        bind_params: dict[str, Any] = {}
        param_counter: dict[str, int] = {}

        all_filters = [*request.filters, *request.scoped_filters]
        for item in all_filters:
            dimension_name = item.dimension_name
            operator = str(item.operator or "=").strip()
            value = item.value
            if value is None or not dimension_name:
                continue
            dimension = dimension_map.get(dimension_name)
            if not dimension:
                continue
            dimension_alias = self.resolve_dimension_alias(
                dimension.source_table,
                dimension.column,
                alias_map,
                target_alias,
                target_table_columns,
            )
            if not dimension_alias:
                unresolved_filter_dimensions.append(dimension_name)
                continue
            access = self.field_access(semantic, dimension.source_table, dimension.column)
            if access == "deny":
                skipped_sensitive_filters.append(dimension_name)
                continue
            if access == "mask":
                masked_sensitive_filters.append(dimension_name)

            normalized_operator = (
                operator.upper() if operator.upper() in {"LIKE", "IN"} else operator
            )
            if normalized_operator not in self.allowed_operators:
                continue

            safe_dim_name = "".join(c if c.isalnum() else "_" for c in dimension_name)
            param_counter[safe_dim_name] = param_counter.get(safe_dim_name, 0) + 1
            suffix = f"_{param_counter[safe_dim_name]}" if param_counter[safe_dim_name] > 1 else ""
            column_ref = f"{dimension_alias}.{dimension.column}"
            if normalized_operator == "IN" and isinstance(value, list):
                if not value:
                    continue
                param_names = []
                for idx, filter_value in enumerate(value):
                    param_name = f"f_{safe_dim_name}_in_{idx}{suffix}"
                    bind_params[param_name] = filter_value
                    param_names.append(f":{param_name}")
                clauses.append(f"{column_ref} IN ({', '.join(param_names)})")
            elif normalized_operator == "LIKE":
                param_name = f"f_{safe_dim_name}_like{suffix}"
                bind_params[param_name] = value
                clauses.append(f"{column_ref} LIKE :{param_name}")
            elif normalized_operator in ("!=", ">", "<", ">=", "<="):
                param_name = f"f_{safe_dim_name}_cmp{suffix}"
                bind_params[param_name] = value
                clauses.append(f"{column_ref} {normalized_operator} :{param_name}")
            else:
                param_name = f"f_{safe_dim_name}_eq{suffix}"
                bind_params[param_name] = value
                clauses.append(f"{column_ref} = :{param_name}")

        return (
            clauses,
            skipped_sensitive_filters,
            masked_sensitive_filters,
            unresolved_filter_dimensions,
            bind_params,
        )

    def build_runtime_filter_clauses(
        self,
        runtime_bindings: list[RuntimeBinding],
        dimension_map: dict[str, Any],
        alias_map: dict[str, str],
        target_alias: str,
        target_table_columns: set[str],
    ) -> list[str]:
        clauses: list[str] = []
        for binding in runtime_bindings:
            dimension = dimension_map.get(binding.target_dimension_name)
            if not dimension:
                continue
            operator = binding.operator.upper().strip()
            if operator not in self.allowed_operators:
                operator = "="
            dimension_alias = self.resolve_dimension_alias(
                dimension.source_table,
                dimension.column,
                alias_map,
                target_alias,
                target_table_columns,
            )
            if not dimension_alias:
                continue
            placeholder = "{{" + f"{binding.source_step_id}.{binding.source_field}" + "}}"
            clauses.append(f"{dimension_alias}.{dimension.column} {operator} {placeholder}")
        return clauses

    @staticmethod
    def resolve_dimension_alias(
        source_table: str,
        source_column: str,
        alias_map: dict[str, str],
        target_alias: str,
        target_table_columns: set[str],
    ) -> str | None:
        alias = alias_map.get(source_table)
        if alias:
            return alias
        if source_column in target_table_columns:
            return target_alias
        return None

    @staticmethod
    def field_access(semantic: SemanticConfig, table: str, field: str) -> str | None:
        for policy in semantic.sensitive_fields:
            if policy.table == table and policy.field == field:
                return policy.access.lower()
        return None
