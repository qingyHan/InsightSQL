from __future__ import annotations

import re
from typing import Any


class ExecutionContractReader:
    """Read and normalize compiled execution contract payloads."""

    def compiled_dependency_contract(self, derived_spec: dict[str, Any]) -> list[dict[str, Any]]:
        payload = derived_spec.get("compiled_dependency_contract")
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if not source_step_id or not role:
                continue
            normalized.append(
                {
                    "source_step_id": source_step_id,
                    "role": role,
                    **({"binding_dimension": binding_dimension} if binding_dimension else {}),
                }
            )
        return normalized

    def compiled_cross_step_input_nodes(
        self, derived_spec: dict[str, Any]
    ) -> list[dict[str, str]]:
        payload = derived_spec.get("compiled_cross_step_input_nodes")
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, str]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get("node_id") or "").strip()
            node_type = str(item.get("node_type") or "").strip()
            source_step_id = str(item.get("source_step_id") or "").strip()
            if not node_id or not node_type or not source_step_id:
                continue
            normalized.append(
                {
                    "node_id": node_id,
                    "node_type": node_type,
                    "source_step_id": source_step_id,
                }
            )
        return normalized

    def compiled_cross_step_input_signature(self, derived_spec: dict[str, Any]) -> str | None:
        compiled_cross_step_inputs = self.compiled_cross_step_input_nodes(derived_spec)
        if not compiled_cross_step_inputs:
            return None
        fragments = [
            f"{item['node_id']}[{item['node_type']}@{item['source_step_id']}]"
            for item in compiled_cross_step_inputs
        ]
        return " -> ".join(fragments) if fragments else None

    def compiled_chain_signature(self, payload: Any) -> str | None:
        if not isinstance(payload, list):
            return None
        node_types: list[str] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("node_type") or "").strip()
            if node_type:
                node_types.append(node_type)
        if not node_types:
            return None
        return " -> ".join(node_types)

    def compiled_plan_segment_payload(
        self, derived_spec: dict[str, Any]
    ) -> dict[str, Any] | None:
        payload = derived_spec.get("compiled_plan_segment")
        if not isinstance(payload, dict):
            return None
        normalized: dict[str, Any] = {}
        for key in (
            "segment_kind",
            "step_id",
            "terminal_node_id",
            "terminal_node_type",
            "operation",
            "segment_signature",
        ):
            value = str(payload.get(key) or "").strip()
            if value:
                normalized[key] = value
        for key in (
            "segment_node_ids",
            "wrapper_node_ids",
            "post_node_ids",
            "cross_step_input_node_ids",
            "source_step_ids",
        ):
            values = [str(item).strip() for item in payload.get(key, []) if str(item).strip()]
            if values:
                normalized[key] = values
        return normalized or None

    def compiled_plan_segment_signature(self, payload: dict[str, Any]) -> str | None:
        step_id = str(payload.get("step_id") or "").strip()
        segment_kind = str(payload.get("segment_kind") or "").strip()
        terminal_node_type = str(payload.get("terminal_node_type") or "").strip()
        operation = str(payload.get("operation") or "").strip()
        segment_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("segment_node_ids", [])
            if str(node_id).strip()
        ]
        wrapper_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("wrapper_node_ids", [])
            if str(node_id).strip()
        ]
        post_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("post_node_ids", [])
            if str(node_id).strip()
        ]
        cross_step_input_node_ids = [
            str(node_id).strip()
            for node_id in payload.get("cross_step_input_node_ids", [])
            if str(node_id).strip()
        ]
        source_step_ids = [
            str(source_step_id).strip()
            for source_step_id in payload.get("source_step_ids", [])
            if str(source_step_id).strip()
        ]
        parts: list[str] = []
        if step_id:
            parts.append(step_id)
        segment_label = operation or terminal_node_type or segment_kind
        if segment_label:
            parts.append(segment_label)
        if segment_node_ids:
            parts.append(f"segment={' -> '.join(segment_node_ids)}")
        if wrapper_node_ids:
            parts.append(f"wrapper={' -> '.join(wrapper_node_ids)}")
        if post_node_ids:
            parts.append(f"post={' -> '.join(post_node_ids)}")
        if cross_step_input_node_ids:
            parts.append(f"xstep={' -> '.join(cross_step_input_node_ids)}")
        if source_step_ids:
            parts.append(f"sources={' -> '.join(source_step_ids)}")
        if not parts:
            return None
        return " | ".join(parts)

    def compiled_step_graph_signature(self, derived_spec: dict[str, Any]) -> str | None:
        parts: list[str] = []
        terminal_node_type = str(derived_spec.get("compiled_terminal_node_type") or "").strip()
        if terminal_node_type:
            parts.append(f"terminal={terminal_node_type}")
        wrapper_signature = self.compiled_chain_signature(
            derived_spec.get("compiled_wrapper_chain")
        )
        if wrapper_signature:
            parts.append(f"wrapper={wrapper_signature}")
        post_signature = self.compiled_chain_signature(
            derived_spec.get("compiled_post_node_chain")
        )
        if post_signature:
            parts.append(f"post={post_signature}")
        dependency_signature = self.dependency_contract_signature(derived_spec)
        if dependency_signature:
            parts.append(f"deps={dependency_signature}")
        cross_step_input_signature = self.compiled_cross_step_input_signature(derived_spec)
        if cross_step_input_signature:
            parts.append(f"xstep={cross_step_input_signature}")
        if not parts:
            return None
        return " | ".join(parts)

    def compiled_source_step_graph_contracts(
        self, derived_spec: dict[str, Any]
    ) -> list[dict[str, str]]:
        payload = derived_spec.get("compiled_source_step_graph_contracts")
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, str]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            step_graph_signature = str(item.get("step_graph_signature") or "").strip()
            if not source_step_id or not role or not step_graph_signature:
                continue
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            normalized.append(
                {
                    "source_step_id": source_step_id,
                    "role": role,
                    "step_graph_signature": step_graph_signature,
                    **({"binding_dimension": binding_dimension} if binding_dimension else {}),
                }
            )
        return normalized

    def compiled_source_step_graph_contract_signature(
        self, derived_spec: dict[str, Any]
    ) -> str | None:
        contracts = self.compiled_source_step_graph_contracts(derived_spec)
        if not contracts:
            return None
        fragments: list[str] = []
        for item in contracts:
            role_fragment = (
                f"{item['role']}:{item['binding_dimension']}"
                if item.get("binding_dimension")
                else item["role"]
            )
            fragments.append(
                f"{item['source_step_id']}[{role_fragment}]=>{item['step_graph_signature']}"
            )
        return " -> ".join(fragments) if fragments else None

    def dependency_contract_signature(self, derived_spec: dict[str, Any]) -> str | None:
        dependency_contract = self.compiled_dependency_contract(derived_spec)
        if not dependency_contract:
            return None
        fragments: list[str] = []
        for item in dependency_contract:
            fragment = f"{item['source_step_id']}[{item['role']}]"
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if binding_dimension:
                fragment = f"{fragment}:{binding_dimension}"
            fragments.append(fragment)
        return " -> ".join(fragments) if fragments else None

    def normalize_source_step_graph_signature(self, signature: str | None) -> str:
        return re.sub(r" \| wrapper=cte(?= \||$)", "", str(signature or "").strip())
