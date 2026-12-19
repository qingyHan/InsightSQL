"""SQL compiler logical-node metadata normalization policy."""

from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    LogicalPlanNode,
)


class SQLCompilerNodePolicy:
    """Normalize compiler wrapper/post node metadata from logical plan nodes."""

    @staticmethod
    def chain_has_node(chain: list[dict[str, Any]], node_type: str) -> bool:
        expected = str(node_type or "").strip().lower()
        return any(str(item.get("node_type") or "").strip().lower() == expected for item in chain)

    @staticmethod
    def understanding_guardrail_payload(logical_node: LogicalPlanNode) -> dict[str, Any] | None:
        metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
        payload = metadata.get("understanding_guardrail")
        return payload if isinstance(payload, dict) else None

    @staticmethod
    def compiler_wrapper_nodes(logical_node: LogicalPlanNode) -> list[dict[str, Any]]:
        metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
        wrapper_nodes = metadata.get("_wrapper_nodes", [])
        if not isinstance(wrapper_nodes, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in wrapper_nodes:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("node_type") or "").strip()
            node_id = str(item.get("node_id") or "").strip()
            node_metadata = item.get("metadata", {})
            if node_type not in {"cte", "subquery"} or not node_id:
                continue
            normalized.append(
                {
                    "node_id": node_id,
                    "node_type": node_type,
                    "metadata": dict(node_metadata) if isinstance(node_metadata, dict) else {},
                }
            )
        return normalized

    @staticmethod
    def compiler_post_nodes(logical_node: LogicalPlanNode) -> list[dict[str, Any]]:
        metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
        post_nodes = metadata.get("_post_nodes", [])
        if not isinstance(post_nodes, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in post_nodes:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("node_type") or "").strip().lower()
            if node_type not in {"having", "sort", "limit", "window"}:
                continue
            node_payload: dict[str, Any] = {"node_type": node_type}
            if node_type == "having":
                node_payload["having"] = [
                    dict(condition)
                    for condition in item.get("having", [])
                    if isinstance(condition, dict)
                ]
                if not node_payload["having"]:
                    continue
            if node_type in {"sort", "window"}:
                node_payload["order_by"] = [
                    dict(spec) for spec in item.get("order_by", []) if isinstance(spec, dict)
                ]
            if node_type == "window":
                node_payload["partition_by"] = [
                    str(field_name).strip()
                    for field_name in item.get("partition_by", [])
                    if isinstance(field_name, str) and str(field_name).strip()
                ]
                metadata_payload = item.get("metadata", {})
                if isinstance(metadata_payload, dict):
                    if metadata_payload.get("window_function"):
                        node_payload["window_function"] = str(metadata_payload["window_function"])
                    if metadata_payload.get("window_alias"):
                        node_payload["window_alias"] = str(metadata_payload["window_alias"])
            limit_candidate = item.get("limit")
            if node_type in {"limit", "window"} and limit_candidate is not None:
                try:
                    node_payload["limit"] = int(limit_candidate)
                except (TypeError, ValueError):
                    pass
            normalized.append(node_payload)
        return normalized

    @staticmethod
    def window_post_chain_payload(
        compiled_post_node_chain: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        window_index = -1
        for index, item in enumerate(compiled_post_node_chain):
            if str(item.get("node_type") or "").strip().lower() == "window":
                window_index = index
        if window_index < 0:
            return None, []
        window_node = compiled_post_node_chain[window_index]
        trailing_nodes = compiled_post_node_chain[window_index + 1 :]
        return window_node, trailing_nodes

    @staticmethod
    def post_chain_limit(post_nodes: list[dict[str, Any]]) -> int | None:
        for item in post_nodes:
            if str(item.get("node_type") or "").strip().lower() != "limit":
                continue
            limit_candidate = item.get("limit")
            if limit_candidate is None:
                continue
            try:
                limit_value = int(limit_candidate)
            except (TypeError, ValueError):
                continue
            if limit_value > 0:
                return limit_value
        return None

    def compiled_post_node_chain(
        self,
        base_chain: list[dict[str, Any]],
        *,
        has_metric_filter: bool,
        has_order_by: bool,
    ) -> list[dict[str, Any]]:
        chain = [dict(item) for item in base_chain if isinstance(item, dict)]
        if has_metric_filter and not self.chain_has_node(chain, "having"):
            insert_at = next(
                (
                    index
                    for index, item in enumerate(chain)
                    if str(item.get("node_type") or "").strip().lower() in {"sort", "limit"}
                ),
                len(chain),
            )
            chain.insert(insert_at, {"node_type": "having"})
        if (
            has_order_by
            and has_metric_filter
            and not self.chain_has_node(chain, "sort")
            and not self.chain_has_node(chain, "window")
        ):
            chain.append({"node_type": "sort"})
        return chain
