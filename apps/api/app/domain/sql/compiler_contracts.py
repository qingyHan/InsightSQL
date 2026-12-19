"""Compiled SQL graph contracts and signatures.

This module owns metadata about how a generated SQL step relates to the
logical plan and to upstream compiled steps. It deliberately does not build SQL
strings; callers use it to keep graph contracts, signatures, and plan segment
payloads consistent across compiler implementations.
"""

from __future__ import annotations

import re
from typing import Any

from app.models.query_contracts import (
    LogicalPlanNode,
    SqlDraftStep,
)


class SQLCompilerContractService:
    """Build dependency contracts and compiled graph metadata."""

    @staticmethod
    def logical_step_derived_spec(
        *,
        node_id: str,
        compiled_post_node_chain: list[dict[str, Any]],
        compiled_dependency_contract: list[dict[str, Any]],
        compiled_dependency_signature: str | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]],
        compiled_source_step_graph_contracts: list[dict[str, Any]],
        compiled_source_step_graph_signature: str | None,
        compiled_terminal_node_type: str,
        compiled_step_graph_signature: str | None,
        compiled_plan_segment: dict[str, Any],
        compiled_node_type: str | None = None,
        compiled_wrapper_chain: list[dict[str, Any]] | None = None,
        planning_guardrail: dict[str, Any] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        spec: dict[str, Any] = {
            "source": "logical_plan_compiler",
            "node_id": node_id,
            "compiled_post_node_chain": compiled_post_node_chain,
            "compiled_dependency_contract": compiled_dependency_contract,
            "compiled_dependency_signature": compiled_dependency_signature,
            "compiled_cross_step_input_nodes": compiled_cross_step_input_nodes,
            "compiled_source_step_graph_contracts": compiled_source_step_graph_contracts,
            "compiled_source_step_graph_signature": compiled_source_step_graph_signature,
            "compiled_terminal_node_type": compiled_terminal_node_type,
            "compiled_step_graph_signature": compiled_step_graph_signature,
            "compiled_plan_segment": compiled_plan_segment,
        }
        if compiled_node_type is not None:
            spec["compiled_node_type"] = compiled_node_type
        if compiled_wrapper_chain is not None:
            spec["compiled_wrapper_chain"] = compiled_wrapper_chain
        if planning_guardrail:
            spec["planning_guardrail"] = planning_guardrail
        if extra:
            spec.update(extra)
        return spec

    def compiled_source_step_graph_contracts(
        self,
        dependency_contract: list[dict[str, Any]],
        compiled_steps_by_id: dict[str, SqlDraftStep],
    ) -> list[dict[str, Any]]:
        contracts: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str, str, str]] = set()
        for item in dependency_contract:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if not source_step_id or not role:
                continue
            source_step = compiled_steps_by_id.get(source_step_id)
            if source_step is None:
                continue
            derived_spec = (
                source_step.derived_spec if isinstance(source_step.derived_spec, dict) else {}
            )
            source_signature = (
                self.compiled_step_graph_signature(
                    compiled_terminal_node_type=str(
                        derived_spec.get("compiled_terminal_node_type") or ""
                    ).strip()
                    or None,
                    compiled_wrapper_chain=self.source_step_graph_wrapper_chain(
                        derived_spec.get("compiled_wrapper_chain")
                    ),
                    compiled_post_node_chain=derived_spec.get("compiled_post_node_chain"),
                    compiled_dependency_contract=derived_spec.get("compiled_dependency_contract"),
                    compiled_cross_step_input_nodes=derived_spec.get(
                        "compiled_cross_step_input_nodes"
                    ),
                )
                or str(derived_spec.get("compiled_step_graph_signature") or "").strip()
                or ""
            )
            if not source_signature:
                continue
            key = (source_step_id, role, binding_dimension, source_signature)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            payload: dict[str, Any] = {
                "source_step_id": source_step_id,
                "role": role,
                "step_graph_signature": source_signature,
            }
            if binding_dimension:
                payload["binding_dimension"] = binding_dimension
            contracts.append(payload)
        return contracts

    @staticmethod
    def source_step_graph_wrapper_chain(payload: Any) -> list[dict[str, Any]] | None:
        if not isinstance(payload, list):
            return None
        chain: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("node_type") or "").strip().lower()
            wrapper_name = str(item.get("wrapper_name") or "").strip()
            if node_type == "cte" and wrapper_name.startswith("__"):
                continue
            chain.append(dict(item))
        return chain

    @staticmethod
    def compiled_source_step_graph_contract_signature(payload: Any) -> str | None:
        if not isinstance(payload, list):
            return None
        fragments: list[str] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            step_graph_signature = str(item.get("step_graph_signature") or "").strip()
            if not source_step_id or not role or not step_graph_signature:
                continue
            role_fragment = f"{role}:{binding_dimension}" if binding_dimension else role
            fragments.append(f"{source_step_id}[{role_fragment}]=>{step_graph_signature}")
        if not fragments:
            return None
        return " -> ".join(fragments)

    @staticmethod
    def dependency_contract_key_counts(
        dependency_contract: list[dict[str, Any]],
    ) -> dict[tuple[str, str], int]:
        counts: dict[tuple[str, str], int] = {}
        for item in dependency_contract:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            if not source_step_id or not role:
                continue
            key = (source_step_id, role)
            counts[key] = counts.get(key, 0) + 1
        return counts

    @staticmethod
    def binding_dimension_node_token(binding_dimension: str) -> str:
        normalized = re.sub(r"\W+", "_", binding_dimension.strip(), flags=re.UNICODE).strip("_")
        return normalized or "binding"

    def cross_step_output_node_id(
        self,
        *,
        source_step_id: str,
        role: str,
        binding_dimension: str = "",
        dependency_key_counts: dict[tuple[str, str], int] | None = None,
    ) -> str:
        node_id = f"{source_step_id}_{role}"
        if (
            dependency_key_counts
            and dependency_key_counts.get((source_step_id, role), 0) > 1
            and binding_dimension
        ):
            return f"{node_id}_{self.binding_dimension_node_token(binding_dimension)}"
        return node_id

    def derived_cross_step_input_nodes(
        self,
        dependency_contract: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        cross_step_inputs: list[dict[str, Any]] = []
        dependency_key_counts = self.dependency_contract_key_counts(dependency_contract)
        seen_keys: set[tuple[str, str, str]] = set()
        for item in dependency_contract:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if not source_step_id or not role:
                continue
            key = (source_step_id, role, binding_dimension)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            cross_step_inputs.append(
                {
                    "node_id": self.cross_step_output_node_id(
                        source_step_id=source_step_id,
                        role=role,
                        binding_dimension=binding_dimension,
                        dependency_key_counts=dependency_key_counts,
                    ),
                    "node_type": "step_output",
                    "source_step_id": source_step_id,
                    "role": role,
                    **({"binding_dimension": binding_dimension} if binding_dimension else {}),
                }
            )
        return cross_step_inputs

    @staticmethod
    def compiled_dependency_contract(
        logical_node: LogicalPlanNode,
        step: Any,
    ) -> list[dict[str, Any]]:
        metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
        metadata_contract_payload = metadata.get("dependency_contract")
        if not isinstance(metadata_contract_payload, list):
            step_metadata = getattr(step, "metadata", None)
            metadata_contract_payload = (
                step_metadata.get("dependency_contract") if isinstance(step_metadata, dict) else []
            )
        if isinstance(metadata_contract_payload, list):
            normalized: list[dict[str, Any]] = []
            for item in metadata_contract_payload:
                if not isinstance(item, dict):
                    continue
                source_step_id = str(item.get("source_step_id") or "").strip()
                role = str(item.get("role") or "").strip()
                if not source_step_id or not role:
                    continue
                dependency_payload: dict[str, Any] = {
                    "source_step_id": source_step_id,
                    "role": role,
                }
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                description = str(item.get("description") or "").strip()
                if binding_dimension:
                    dependency_payload["binding_dimension"] = binding_dimension
                if description:
                    dependency_payload["description"] = description
                normalized.append(dependency_payload)
            if normalized:
                return normalized
        depends_on = [
            str(dep).strip() for dep in getattr(step, "depends_on", []) if str(dep).strip()
        ]
        binding_dimensions = [
            str(dimension).strip()
            for dimension in getattr(step, "binding_dimensions", [])
            if str(dimension).strip()
        ]
        step_type = str(getattr(step, "step_type", "") or "").strip()
        if not depends_on:
            return []
        if step_type == "comparison_rollup":
            binding_dimension = binding_dimensions[0] if binding_dimensions else ""
            rollup_contract: list[dict[str, Any]] = []
            for index, source_step_id in enumerate(depends_on):
                rollup_payload: dict[str, Any] = {
                    "source_step_id": source_step_id,
                    "role": "current" if index == 0 else "baseline" if index == 1 else "source",
                }
                if binding_dimension:
                    rollup_payload["binding_dimension"] = binding_dimension
                rollup_contract.append(rollup_payload)
            return rollup_contract
        if step_type == "comparison":
            return [
                {"source_step_id": source_step_id, "role": "baseline"}
                for source_step_id in depends_on
            ]
        role = "focus" if step_type == "drilldown" else "source"
        dependency_contract: list[dict[str, Any]] = []
        for index, source_step_id in enumerate(depends_on):
            fallback_dependency_payload: dict[str, Any] = {
                "source_step_id": source_step_id,
                "role": role,
            }
            if index < len(binding_dimensions):
                fallback_dependency_payload["binding_dimension"] = binding_dimensions[index]
            dependency_contract.append(fallback_dependency_payload)
        return dependency_contract

    @staticmethod
    def compiled_dependency_signature(payload: Any) -> str | None:
        if not isinstance(payload, list):
            return None
        parts: list[str] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if not source_step_id or not role:
                continue
            fragment = f"{source_step_id}[{role}]"
            if binding_dimension:
                fragment = f"{fragment}:{binding_dimension}"
            parts.append(fragment)
        if not parts:
            return None
        return " -> ".join(parts)

    @staticmethod
    def compiled_chain_signature(payload: Any) -> str | None:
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

    @staticmethod
    def compiled_cross_step_input_signature(payload: Any) -> str | None:
        if not isinstance(payload, list):
            return None
        parts: list[str] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            node_id = str(item.get("node_id") or "").strip()
            node_type = str(item.get("node_type") or "").strip()
            source_step_id = str(item.get("source_step_id") or "").strip()
            if not node_id or not node_type or not source_step_id:
                continue
            parts.append(f"{node_id}[{node_type}@{source_step_id}]")
        if not parts:
            return None
        return " -> ".join(parts)

    def compiled_step_graph_signature(
        self,
        *,
        compiled_terminal_node_type: str | None,
        compiled_wrapper_chain: list[dict[str, Any]] | None,
        compiled_post_node_chain: list[dict[str, Any]] | None,
        compiled_dependency_contract: list[dict[str, Any]] | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]] | None,
    ) -> str | None:
        parts: list[str] = []
        terminal_node_type = str(compiled_terminal_node_type or "").strip()
        if terminal_node_type:
            parts.append(f"terminal={terminal_node_type}")
        wrapper_signature = self.compiled_chain_signature(compiled_wrapper_chain)
        if wrapper_signature:
            parts.append(f"wrapper={wrapper_signature}")
        post_signature = self.compiled_chain_signature(compiled_post_node_chain)
        if post_signature:
            parts.append(f"post={post_signature}")
        dependency_signature = self.compiled_dependency_signature(compiled_dependency_contract)
        if dependency_signature:
            parts.append(f"deps={dependency_signature}")
        cross_step_input_signature = self.compiled_cross_step_input_signature(
            compiled_cross_step_input_nodes
        )
        if cross_step_input_signature:
            parts.append(f"xstep={cross_step_input_signature}")
        if not parts:
            return None
        return " | ".join(parts)

    @staticmethod
    def compiled_plan_segment_signature(payload: Any) -> str | None:
        if not isinstance(payload, dict):
            return None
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
            str(step_id_value).strip()
            for step_id_value in payload.get("source_step_ids", [])
            if str(step_id_value).strip()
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

    def compiled_plan_segment_payload(
        self,
        *,
        step: Any,
        logical_node: LogicalPlanNode | None,
        compiled_terminal_node_type: str | None,
        compiled_dependency_contract: list[dict[str, Any]] | None,
        compiled_cross_step_input_nodes: list[dict[str, Any]] | None,
        operation: str | None = None,
    ) -> dict[str, Any]:
        step_id = str(getattr(step, "step_id", "") or "").strip()
        dependency_contract = [
            dict(item) for item in (compiled_dependency_contract or []) if isinstance(item, dict)
        ]
        source_step_ids: list[str] = []
        for item in dependency_contract:
            source_step_id = str(item.get("source_step_id") or "").strip()
            if source_step_id and source_step_id not in source_step_ids:
                source_step_ids.append(source_step_id)
        cross_step_input_node_ids = [
            str(item.get("node_id") or "").strip()
            for item in (compiled_cross_step_input_nodes or [])
            if isinstance(item, dict) and str(item.get("node_id") or "").strip()
        ]
        payload: dict[str, Any]
        if logical_node is None:
            payload = {
                "segment_kind": "derived_step",
                "step_id": step_id,
                "terminal_node_id": step_id,
                "terminal_node_type": str(compiled_terminal_node_type or "").strip() or "derived",
                "segment_node_ids": [step_id] if step_id else [],
                "segment_node_types": [f"derived:{operation}" if operation else "derived"],
                "cross_step_input_node_ids": cross_step_input_node_ids,
                "source_step_ids": source_step_ids,
            }
            if operation:
                payload["operation"] = operation
        else:
            metadata = logical_node.metadata if isinstance(logical_node.metadata, dict) else {}
            step_node_chain = metadata.get("_step_node_chain", [])
            wrapper_nodes = metadata.get("_wrapper_nodes", [])
            post_nodes = metadata.get("_post_nodes", [])
            segment_node_ids = [
                str(item.get("node_id") or "").strip()
                for item in step_node_chain
                if isinstance(item, dict) and str(item.get("node_id") or "").strip()
            ]
            segment_node_types = [
                str(item.get("node_type") or "").strip()
                for item in step_node_chain
                if isinstance(item, dict) and str(item.get("node_type") or "").strip()
            ]
            wrapper_node_ids = [
                str(item.get("node_id") or "").strip()
                for item in wrapper_nodes
                if isinstance(item, dict) and str(item.get("node_id") or "").strip()
            ]
            post_node_ids = [
                str(item.get("node_id") or "").strip()
                for item in post_nodes
                if isinstance(item, dict) and str(item.get("node_id") or "").strip()
            ]
            payload = {
                "segment_kind": "logical_sql_step",
                "step_id": step_id,
                "terminal_node_id": str(logical_node.node_id or "").strip(),
                "terminal_node_type": str(
                    compiled_terminal_node_type or logical_node.node_type or ""
                ).strip(),
                "segment_node_ids": segment_node_ids,
                "segment_node_types": segment_node_types,
                "wrapper_node_ids": wrapper_node_ids,
                "post_node_ids": post_node_ids,
                "cross_step_input_node_ids": cross_step_input_node_ids,
                "source_step_ids": source_step_ids,
            }
        segment_signature = self.compiled_plan_segment_signature(payload)
        if segment_signature:
            payload["segment_signature"] = segment_signature
        return payload
