from __future__ import annotations

from typing import Any

from app.domain.sql.compiler_identifier_policy import SQLCompilerIdentifierPolicy


class SQLCompilerWrapperBuilder:
    def __init__(self, identifier_policy: SQLCompilerIdentifierPolicy | None = None) -> None:
        self.identifier_policy = identifier_policy or SQLCompilerIdentifierPolicy()

    @staticmethod
    def build_base_sql(
        *,
        select_parts: list[str],
        target_table: str,
        target_alias: str,
        join_clauses: list[str],
        where_parts: list[str],
        group_by_parts: list[str],
        having_clauses: list[str],
    ) -> str:
        base_sql_parts = [
            f"SELECT {', '.join(select_parts)}",
            f"FROM {target_table} {target_alias}",
        ]
        base_sql_parts.extend(join_clauses)
        if where_parts:
            base_sql_parts.append(f"WHERE {' AND '.join(where_parts)}")
        if group_by_parts:
            base_sql_parts.append(f"GROUP BY {', '.join(group_by_parts)}")
        if having_clauses:
            base_sql_parts.append(f"HAVING {' AND '.join(having_clauses)}")
        return "\n".join(base_sql_parts)

    def wrap_sql(
        self,
        *,
        base_sql: str,
        selected_fields: list[str],
        order_by_parts: list[str],
        order_metric_alias: str,
        wrapper_nodes: list[dict[str, Any]],
        limit_value: int,
    ) -> tuple[str, dict[str, Any], str]:
        current_sql, wrapper_payload, compiled_wrapper_type = self.build_wrapped_select_sql(
            base_sql=base_sql,
            selected_fields=selected_fields,
            wrapper_nodes=wrapper_nodes,
        )
        cte_clauses = wrapper_payload.get("cte_clauses", [])
        if isinstance(cte_clauses, list) and cte_clauses:
            current_sql = "\n".join([f"WITH {',\n'.join(cte_clauses)}", current_sql])

        outer_order_parts = list(order_by_parts)
        if not outer_order_parts and order_metric_alias:
            outer_order_parts = [
                f"{self.identifier_policy.safe_identifier(order_metric_alias)} DESC"
            ]
        if outer_order_parts:
            current_sql = "\n".join([current_sql, f"ORDER BY {', '.join(outer_order_parts)}"])
        current_sql = "\n".join([current_sql, f"LIMIT {limit_value}"])
        return current_sql, wrapper_payload, compiled_wrapper_type

    def build_wrapped_select_sql(
        self,
        *,
        base_sql: str,
        selected_fields: list[str],
        wrapper_nodes: list[dict[str, Any]],
    ) -> tuple[str, dict[str, Any], str]:
        current_sql = base_sql
        compiled_wrapper_type = "base"
        compiled_wrapper_name = ""
        compiled_wrapper_chain: list[dict[str, str]] = []
        cte_clauses: list[str] = []
        outer_select_fields = ", ".join(
            self.identifier_policy.safe_identifier(field_name) for field_name in selected_fields
        )
        for wrapper in wrapper_nodes:
            wrapper_type = str(wrapper.get("node_type") or "").strip()
            wrapper_name = self.identifier_policy.safe_identifier(
                str(
                    wrapper.get("metadata", {}).get("cte_name")
                    or wrapper.get("metadata", {}).get("subquery_alias")
                    or wrapper.get("node_id")
                    or f"compiled_{wrapper_type}"
                )
            )
            if wrapper_type == "cte":
                cte_clauses.append(
                    "\n".join(
                        [
                            f"{wrapper_name} AS (",
                            "\n".join(f"  {line}" for line in current_sql.splitlines()),
                            ")",
                        ]
                    )
                )
                current_sql = "\n".join(
                    [
                        f"SELECT {outer_select_fields}",
                        f"FROM {wrapper_name}",
                    ]
                )
            else:
                current_sql = "\n".join(
                    [
                        f"SELECT {outer_select_fields}",
                        "FROM (",
                        "\n".join(f"  {line}" for line in current_sql.splitlines()),
                        f") {wrapper_name}",
                    ]
                )
            compiled_wrapper_type = wrapper_type
            compiled_wrapper_name = wrapper_name
            compiled_wrapper_chain.append(
                {
                    "node_type": wrapper_type,
                    "wrapper_name": wrapper_name,
                }
            )
        return (
            current_sql,
            {
                "compiled_node_type": compiled_wrapper_type,
                "wrapper_name": compiled_wrapper_name,
                "compiled_wrapper_chain": compiled_wrapper_chain,
                "cte_clauses": cte_clauses,
            },
            compiled_wrapper_type,
        )
