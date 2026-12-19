"""Normalize LLM planning candidates into the internal planning contract."""

from __future__ import annotations

import copy
from typing import Any

from app.domain.semantic.join_path_policy import JoinPathPolicy


class PlanningLLMCandidateNormalizer:
    """Sanitizes LLM plan candidates before materialization and validation."""

    _COMPILER_SUPPORTED_NODE_TYPES = {
        "scan",
        "join",
        "filter",
        "aggregate",
        "group_by",
        "having",
        "compare",
        "sort",
        "limit",
        "window",
        "cte",
        "subquery",
    }
    _ALLOWED_PLAN_STEP_NODE_HINTS = {"group_by", "aggregate", "compare", "sort", "limit", "window"}
    _ALLOWED_PLAN_WRAPPER_NODE_TYPES = {"cte", "subquery"}
    _ALLOWED_PLAN_POST_NODE_TYPES = {"having", "sort", "limit", "window"}
    _ALLOWED_PLAN_WINDOW_FUNCTIONS = {"row_number", "rank", "dense_rank"}
    _ALLOWED_PLAN_DEPENDENCY_ROLES = {"source", "baseline", "current", "focus"}
    _ALLOWED_LLM_LOGICAL_NODE_TYPES = _COMPILER_SUPPORTED_NODE_TYPES | {"cte", "subquery"}

    def __init__(self, join_path_policy: JoinPathPolicy | None = None) -> None:
        self.join_path_policy = join_path_policy or JoinPathPolicy()

    def normalize_candidate(self, candidate: dict[str, Any]) -> dict[str, Any]:
        normalized = copy.deepcopy(candidate)
        strategy = normalized.get("strategy")
        if isinstance(strategy, str):
            normalized["strategy"] = strategy.strip().lower()
        root_node_id = normalized.get("root_node_id")
        if isinstance(root_node_id, str):
            normalized["root_node_id"] = root_node_id.strip() or None
        steps = normalized.get("steps")
        if isinstance(steps, list):
            normalized_steps: list[dict[str, Any]] = []
            for index, item in enumerate(steps, start=1):
                if not isinstance(item, dict):
                    continue
                step_id = str(item.get("step_id") or f"step_{index}").strip()
                step_type = str(item.get("step_type") or "aggregate").strip()
                depends_on = [
                    str(dep).strip()
                    for dep in item.get("depends_on", [])
                    if isinstance(dep, str) and str(dep).strip()
                ]
                binding_dimensions = [
                    str(dimension).strip()
                    for dimension in item.get("binding_dimensions", [])
                    if isinstance(dimension, str) and str(dimension).strip()
                ]
                step_payload: dict[str, Any] = {
                    "step_id": step_id,
                    "name": str(item.get("name") or step_id).strip() or step_id,
                    "goal": str(item.get("goal") or "").strip(),
                    "step_type": step_type,
                    "depends_on": depends_on,
                    "binding_dimensions": binding_dimensions,
                    "target_dimension": str(item.get("target_dimension") or "").strip() or None,
                    "comparison_basis": str(item.get("comparison_basis") or "").strip() or None,
                    "time_range": item.get("time_range"),
                    "metadata": self.normalize_step_metadata(item.get("metadata")),
                }
                normalized_steps.append(step_payload)
            normalized["steps"] = normalized_steps
        logical_nodes = normalized.get("logical_nodes")
        if isinstance(logical_nodes, list):
            normalized["logical_nodes"] = self.normalize_candidate_logical_nodes(logical_nodes)
        if "notes" in normalized and not isinstance(normalized.get("notes"), list):
            normalized["notes"] = []
        return normalized

    def normalize_logical_node_metadata(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        metadata: dict[str, Any] = {}
        for key in (
            "step_id",
            "step_type",
            "cte_name",
            "subquery_alias",
            "node_type_hint",
            "wrapper_node_type",
            "understanding_guardrail",
            "window_alias",
        ):
            value = str(payload.get(key) or "").strip()
            if value:
                metadata[key] = value
        join_path_payload = self.join_path_policy.normalize_payload(payload.get("join_path"))
        if join_path_payload:
            metadata["join_path"] = join_path_payload
        join_path_candidates_payload = self.join_path_policy.normalize_payload(
            payload.get("join_path_candidates")
        )
        if join_path_candidates_payload:
            metadata["join_path_candidates"] = join_path_candidates_payload
        join_path_table_set = self.join_path_policy.normalize_table_set(
            payload.get("join_path_table_set")
        )
        if join_path_table_set:
            metadata["join_path_table_set"] = join_path_table_set
        if metadata.get("wrapper_node_type") not in self._ALLOWED_PLAN_WRAPPER_NODE_TYPES:
            metadata.pop("wrapper_node_type", None)
        if metadata.get("node_type_hint") not in self._ALLOWED_PLAN_STEP_NODE_HINTS:
            metadata.pop("node_type_hint", None)
        window_function = str(payload.get("window_function") or "").strip().lower()
        if window_function in self._ALLOWED_PLAN_WINDOW_FUNCTIONS:
            metadata["window_function"] = window_function
        dependency_contract = self.normalize_dependency_contract(
            payload.get("dependency_contract")
        )
        if dependency_contract:
            metadata["dependency_contract"] = dependency_contract
        wrapper_node_chain = self.normalize_wrapper_node_chain(payload.get("wrapper_node_chain"))
        if wrapper_node_chain:
            metadata["wrapper_node_chain"] = wrapper_node_chain
        return metadata

    def normalize_step_metadata(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        metadata: dict[str, Any] = {}
        dependency_contract = self.normalize_dependency_contract(
            payload.get("dependency_contract")
        )
        if dependency_contract:
            metadata["dependency_contract"] = dependency_contract
        wrapper_chain = self.normalize_wrapper_node_chain(payload.get("wrapper_node_chain"))
        if wrapper_chain:
            metadata["wrapper_node_chain"] = wrapper_chain
            first_wrapper = wrapper_chain[0]
            metadata["wrapper_node_type"] = first_wrapper["wrapper_node_type"]
            if first_wrapper.get("wrapper_name"):
                metadata["wrapper_name"] = first_wrapper["wrapper_name"]
        else:
            wrapper_node_type = str(payload.get("wrapper_node_type") or "").strip().lower()
            if wrapper_node_type in self._ALLOWED_PLAN_WRAPPER_NODE_TYPES:
                metadata["wrapper_node_type"] = wrapper_node_type
            wrapper_name = str(payload.get("wrapper_name") or "").strip()
            if wrapper_name:
                metadata["wrapper_name"] = wrapper_name
        node_type_hint = str(payload.get("node_type_hint") or "").strip().lower()
        if node_type_hint in self._ALLOWED_PLAN_STEP_NODE_HINTS:
            metadata["node_type_hint"] = node_type_hint
        post_node_chain = self.normalize_post_node_chain(payload.get("post_node_chain"))
        if post_node_chain:
            metadata["post_node_chain"] = post_node_chain
        return metadata

    def normalize_dependency_contract(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip().lower()
            if not source_step_id or role not in self._ALLOWED_PLAN_DEPENDENCY_ROLES:
                continue
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            description = str(item.get("description") or "").strip()
            dependency_payload: dict[str, Any] = {
                "source_step_id": source_step_id,
                "role": role,
            }
            if binding_dimension:
                dependency_payload["binding_dimension"] = binding_dimension
            if description:
                dependency_payload["description"] = description
            normalized.append(dependency_payload)
        return normalized

    def normalize_wrapper_node_chain(self, payload: Any) -> list[dict[str, str]]:
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, str]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            wrapper_node_type = str(item.get("wrapper_node_type") or "").strip().lower()
            if wrapper_node_type not in self._ALLOWED_PLAN_WRAPPER_NODE_TYPES:
                continue
            wrapper_payload: dict[str, str] = {"wrapper_node_type": wrapper_node_type}
            wrapper_name = str(item.get("wrapper_name") or "").strip()
            if wrapper_name:
                wrapper_payload["wrapper_name"] = wrapper_name
            normalized.append(wrapper_payload)
        return normalized

    def normalize_post_node_chain(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            node_type = str(item.get("node_type") or "").strip().lower()
            if node_type not in self._ALLOWED_PLAN_POST_NODE_TYPES:
                continue
            node_payload: dict[str, Any] = {"node_type": node_type}
            if node_type == "having":
                having = []
                for condition in item.get("having", []):
                    if not isinstance(condition, dict):
                        continue
                    metric_name = str(condition.get("metric_name") or "").strip()
                    operator = str(condition.get("operator") or "").strip()
                    if not metric_name or not operator:
                        continue
                    having.append(
                        {
                            "metric_name": metric_name,
                            "operator": operator,
                            "value": condition.get("value"),
                        }
                    )
                if not having:
                    continue
                node_payload["having"] = having
            if node_type in {"sort", "window"}:
                order_by = []
                for spec in item.get("order_by", []):
                    if not isinstance(spec, dict):
                        continue
                    field_name = str(spec.get("field") or "").strip()
                    direction = str(spec.get("direction") or "").strip().upper()
                    if not field_name:
                        continue
                    if direction not in {"ASC", "DESC"}:
                        direction = "DESC"
                    order_by.append({"field": field_name, "direction": direction})
                if order_by:
                    node_payload["order_by"] = order_by
            if node_type == "limit":
                limit_value = self._positive_int(item.get("limit"))
                if limit_value <= 0:
                    continue
                node_payload["limit"] = limit_value
            if node_type == "window":
                partition_by = [
                    str(field_name).strip()
                    for field_name in item.get("partition_by", [])
                    if isinstance(field_name, str) and str(field_name).strip()
                ]
                if partition_by:
                    node_payload["partition_by"] = partition_by
                limit_value = self._positive_int(item.get("limit"))
                if limit_value > 0:
                    node_payload["limit"] = limit_value
                window_function = str(item.get("window_function") or "").strip().lower()
                if window_function in self._ALLOWED_PLAN_WINDOW_FUNCTIONS:
                    node_payload["window_function"] = window_function
                window_alias = str(item.get("window_alias") or "").strip()
                if window_alias:
                    node_payload["window_alias"] = window_alias
            normalized.append(node_payload)
        return normalized

    def normalize_candidate_logical_nodes(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, Any]] = []
        for index, item in enumerate(payload, start=1):
            if not isinstance(item, dict):
                continue
            node_id = str(item.get("node_id") or f"llm_node_{index}").strip()
            node_type = str(item.get("node_type") or "").strip().lower()
            if not node_id or node_type not in self._ALLOWED_LLM_LOGICAL_NODE_TYPES:
                continue
            node_payload: dict[str, Any] = {
                "node_id": node_id,
                "node_type": node_type,
                "description": str(item.get("description") or "").strip(),
                "inputs": [
                    str(input_id).strip()
                    for input_id in item.get("inputs", [])
                    if isinstance(input_id, str) and str(input_id).strip()
                ],
                "source_tables": [
                    str(table_name).strip()
                    for table_name in item.get("source_tables", [])
                    if isinstance(table_name, str) and str(table_name).strip()
                ],
                "metrics": [
                    str(metric_name).strip()
                    for metric_name in item.get("metrics", [])
                    if isinstance(metric_name, str) and str(metric_name).strip()
                ],
                "dimensions": [
                    str(dimension_name).strip()
                    for dimension_name in item.get("dimensions", [])
                    if isinstance(dimension_name, str) and str(dimension_name).strip()
                ],
                "group_by": [
                    str(dimension_name).strip()
                    for dimension_name in item.get("group_by", [])
                    if isinstance(dimension_name, str) and str(dimension_name).strip()
                ],
                "partition_by": [
                    str(field_name).strip()
                    for field_name in item.get("partition_by", [])
                    if isinstance(field_name, str) and str(field_name).strip()
                ],
                "comparison_basis": str(item.get("comparison_basis") or "").strip() or None,
                "time_range": item.get("time_range")
                if isinstance(item.get("time_range"), dict)
                else None,
                "metadata": self.normalize_logical_node_metadata(item.get("metadata")),
            }
            filters = self.normalize_logical_node_filters(item.get("filters"))
            if filters:
                node_payload["filters"] = filters
            having = self.normalize_post_node_chain(
                [{"node_type": "having", "having": item.get("having", [])}]
            )
            if having:
                node_payload["having"] = having[0].get("having", [])
            order_chain = self.normalize_post_node_chain(
                [
                    {
                        "node_type": "window" if node_type == "window" else "sort",
                        "order_by": item.get("order_by", []),
                        "partition_by": item.get("partition_by", []),
                        "limit": item.get("limit"),
                        "window_function": item.get("metadata", {}).get("window_function")
                        if isinstance(item.get("metadata"), dict)
                        else item.get("window_function"),
                        "window_alias": item.get("metadata", {}).get("window_alias")
                        if isinstance(item.get("metadata"), dict)
                        else item.get("window_alias"),
                    }
                ]
            )
            if order_chain:
                order_payload = order_chain[0]
                if order_payload.get("order_by"):
                    node_payload["order_by"] = order_payload["order_by"]
                if node_type == "window":
                    if order_payload.get("partition_by"):
                        node_payload["partition_by"] = order_payload["partition_by"]
                    if order_payload.get("limit"):
                        node_payload["limit"] = order_payload["limit"]
                    if order_payload.get("window_function"):
                        node_payload.setdefault("metadata", {})["window_function"] = order_payload[
                            "window_function"
                        ]
                    if order_payload.get("window_alias"):
                        node_payload.setdefault("metadata", {})["window_alias"] = order_payload[
                            "window_alias"
                        ]
            if node_type == "limit":
                limit_value = self._positive_int(item.get("limit"))
                if limit_value > 0:
                    node_payload["limit"] = limit_value
            normalized.append(node_payload)
        return normalized

    def normalize_logical_node_filters(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            dimension_name = str(item.get("dimension_name") or item.get("field") or "").strip()
            operator = str(item.get("operator") or "").strip()
            if not dimension_name or not operator:
                continue
            normalized.append(
                {
                    "dimension_name": dimension_name,
                    "operator": operator,
                    "value": item.get("value"),
                }
            )
        return normalized

    @staticmethod
    def _positive_int(value: Any) -> int:
        try:
            return int(value) if value is not None else 0
        except (TypeError, ValueError):
            return 0
