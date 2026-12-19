"""Materialize LLM logical node candidates into LogicalPlan contracts."""

from __future__ import annotations

from typing import Any, cast

from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer
from app.domain.planning.logical_plan_join_validator import PlanningLogicalPlanJoinValidator
from app.domain.semantic.join_path_policy import JoinPathPolicy
from app.models.query_contracts import (
    LogicalPlan,
    LogicalPlanNode,
    LogicalPlanNodeType,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningLLMLogicalPlanMaterializer:
    """Validate and materialize LLM logical_nodes into a LogicalPlan."""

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
    _ALLOWED_LLM_LOGICAL_NODE_TYPES = _COMPILER_SUPPORTED_NODE_TYPES | {"cte", "subquery"}
    _ALLOWED_PLAN_WINDOW_FUNCTIONS = {"row_number", "rank", "dense_rank"}

    def __init__(
        self,
        normalizer: PlanningLLMCandidateNormalizer,
        join_path_policy: JoinPathPolicy,
        join_validator: PlanningLogicalPlanJoinValidator | None = None,
    ) -> None:
        self.normalizer = normalizer
        self.join_path_policy = join_path_policy
        self.join_validator = join_validator or PlanningLogicalPlanJoinValidator(join_path_policy)

    def materialize(
        self,
        candidate: dict[str, Any],
        *,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        semantic: SemanticConfig,
        strategy: str,
        notes: list[str] | None = None,
    ) -> tuple[LogicalPlan | None, list[str]]:
        payload = candidate.get("logical_nodes")
        if not isinstance(payload, list) or not payload:
            return None, []
        errors: list[str] = []
        candidate_steps_payload = candidate.get("steps", [])
        candidate_step_ids = {
            str(step.get("step_id") or "").strip()
            for step in candidate_steps_payload
            if isinstance(step, dict) and str(step.get("step_id") or "").strip()
        }
        discovered_step_ids = self.discover_candidate_step_ids(payload)
        known_steps = candidate_step_ids or discovered_step_ids
        step_comparison_basis = {
            str(item.get("step_id") or "").strip(): str(item.get("comparison_basis") or "").strip()
            for item in candidate_steps_payload
            if isinstance(item, dict)
            and str(item.get("step_id") or "").strip()
            and str(item.get("comparison_basis") or "").strip()
        }
        allowed_tables = self._allowed_tables(request, grounded_context)
        known_dimensions = {dimension.name for dimension in semantic.dimensions}
        known_metrics = {metric.name for metric in semantic.metrics} | {"record_count"}
        step_dependency_map = self._step_dependency_map(candidate_steps_payload)
        required_step_coverage = (
            candidate_step_ids
            and {
                str(step.get("step_id") or "").strip()
                for step in candidate_steps_payload
                if isinstance(step, dict)
                and str(step.get("step_id") or "").strip()
                and self.step_requires_logical_node(str(step.get("step_type") or "").strip())
            }
            or known_steps
        )
        nodes: list[LogicalPlanNode] = []
        known_node_ids: set[str] = set()
        known_node_step_map: dict[str, str] = {}
        known_order_fields = known_dimensions | known_metrics
        covered_step_ids: set[str] = set()
        for index, item in enumerate(payload, start=1):
            node, node_errors, step_id = self._materialize_node(
                item,
                index=index,
                request=request,
                allowed_tables=allowed_tables,
                known_steps=known_steps,
                known_dimensions=known_dimensions,
                known_metrics=known_metrics,
                known_order_fields=known_order_fields,
                known_node_ids=known_node_ids,
                known_node_step_map=known_node_step_map,
                step_dependency_map=step_dependency_map,
                step_comparison_basis=step_comparison_basis,
            )
            if node_errors:
                errors.extend(node_errors)
                continue
            if node is None or not step_id:
                continue
            nodes.append(node)
            known_node_ids.add(node.node_id)
            known_node_step_map[node.node_id] = step_id
            covered_step_ids.add(step_id)
        if errors:
            return None, errors
        if not nodes:
            return None, errors or ["LLM planning candidate 未生成可用 logical_nodes。"]
        missing_step_coverage = sorted(required_step_coverage - covered_step_ids)
        if missing_step_coverage:
            errors.append(
                "LLM logical_nodes 未覆盖以下 SQL step：" + "、".join(missing_step_coverage) + "。"
            )
            return None, errors
        root_node_id = str(candidate.get("root_node_id") or "").strip() or nodes[-1].node_id
        return (
            LogicalPlan(
                strategy=strategy,
                root_node_id=root_node_id,
                nodes=nodes,
                notes=[
                    "当前 logical_plan 来自 LLM operator-level planning candidate。",
                    *([f"LLM notes: {'；'.join(notes)}"] if notes else []),
                ],
            ),
            [],
        )

    def _materialize_node(
        self,
        item: Any,
        *,
        index: int,
        request: StructuredQueryRequest,
        allowed_tables: set[str],
        known_steps: set[str],
        known_dimensions: set[str],
        known_metrics: set[str],
        known_order_fields: set[str],
        known_node_ids: set[str],
        known_node_step_map: dict[str, str],
        step_dependency_map: dict[str, set[str]],
        step_comparison_basis: dict[str, str],
    ) -> tuple[LogicalPlanNode | None, list[str], str | None]:
        if not isinstance(item, dict):
            return None, [f"第 {index} 个 logical node 不是对象。"], None
        node_id = str(item.get("node_id") or "").strip()
        node_type = str(item.get("node_type") or "").strip().lower()
        if not node_id:
            return None, [f"第 {index} 个 logical node 缺少 node_id。"], None
        if node_id in known_node_ids:
            return None, [f"LLM logical node_id 重复：{node_id}。"], None
        if node_type not in self._ALLOWED_LLM_LOGICAL_NODE_TYPES:
            return None, [f"LLM logical node {node_id} 使用了不支持的 node_type：{node_type}。"], None
        inputs = self._string_list(item.get("inputs"))
        missing_inputs = [input_id for input_id in inputs if input_id not in known_node_ids]
        if missing_inputs:
            return (
                None,
                [f"LLM logical node {node_id} 依赖了尚未定义的输入节点：{'、'.join(missing_inputs)}。"],
                None,
            )
        source_tables = self._string_list(item.get("source_tables"))
        unknown_tables = [
            table_name
            for table_name in source_tables
            if allowed_tables and table_name not in allowed_tables
        ]
        if unknown_tables:
            return (
                None,
                [f"LLM logical node {node_id} 使用了不在 grounding 范围内的表：{'、'.join(unknown_tables)}。"],
                None,
            )
        metrics = self._string_list(item.get("metrics"))
        unknown_metrics = [metric_name for metric_name in metrics if metric_name not in known_metrics]
        if unknown_metrics:
            return None, [f"LLM logical node {node_id} 使用了不存在的指标：{'、'.join(unknown_metrics)}。"], None
        dimensions = self._string_list(item.get("dimensions"))
        group_by = self._string_list(item.get("group_by"))
        partition_by = self._string_list(item.get("partition_by"))
        unknown_dimensions = [
            dimension_name
            for dimension_name in [*dimensions, *group_by, *partition_by]
            if dimension_name not in known_dimensions
        ]
        if unknown_dimensions:
            return (
                None,
                [f"LLM logical node {node_id} 使用了不存在的维度：{'、'.join(sorted(set(unknown_dimensions)))}。"],
                None,
            )
        filters = self.normalizer.normalize_logical_node_filters(item.get("filters"))
        unknown_filter_dimensions = [
            str(filter_item.get("dimension_name") or "").strip()
            for filter_item in filters
            if str(filter_item.get("dimension_name") or "").strip() not in known_dimensions
        ]
        if unknown_filter_dimensions:
            return (
                None,
                [f"LLM logical node {node_id} 的 filters 使用了不存在的维度：{'、'.join(sorted(set(unknown_filter_dimensions)))}。"],
                None,
            )
        having_payload = self.normalizer.normalize_post_node_chain(
            [{"node_type": "having", "having": item.get("having", [])}]
        )
        having = having_payload[0].get("having", []) if having_payload else []
        unknown_having_metrics = [
            str(condition.get("metric_name") or "").strip()
            for condition in having
            if str(condition.get("metric_name") or "").strip() not in known_metrics
        ]
        if unknown_having_metrics:
            return (
                None,
                [f"LLM logical node {node_id} 的 having 使用了不存在的指标：{'、'.join(sorted(set(unknown_having_metrics)))}。"],
                None,
            )
        order_by = self._normalize_order_by(item.get("order_by"))
        unknown_order_fields = [
            spec["field"] for spec in order_by if spec["field"] not in known_order_fields
        ]
        if unknown_order_fields:
            return (
                None,
                [f"LLM logical node {node_id} 的 order_by 使用了不存在的字段：{'、'.join(sorted(set(unknown_order_fields)))}。"],
                None,
            )
        metadata = self.normalizer.normalize_logical_node_metadata(item.get("metadata"))
        step_id = self._resolve_step_id(metadata, known_steps)
        if not step_id:
            return None, [f"LLM logical node {node_id} 缺少 metadata.step_id。"], None
        if step_id not in known_steps:
            return None, [f"LLM logical node {node_id} 引用了不存在的 step_id：{step_id}。"], None
        dependency_errors = self.validate_dependency_contract(
            metadata.get("dependency_contract"),
            node_id=node_id,
            known_step_ids=known_steps,
            known_dimensions=known_dimensions,
        )
        if dependency_errors:
            return None, dependency_errors, None
        cross_step_errors = self.validate_cross_step_inputs(
            node_id=node_id,
            step_id=step_id,
            inputs=inputs,
            known_node_step_map=known_node_step_map,
            step_dependency_map=step_dependency_map,
            dependency_contract=metadata.get("dependency_contract"),
        )
        if cross_step_errors:
            return None, cross_step_errors, None
        join_errors = self.validate_join_requirements(
            node_id=node_id,
            node_type=node_type,
            source_tables=source_tables,
            inputs=inputs,
            metadata=metadata,
        )
        if join_errors:
            return None, join_errors, None
        if node_type == "window":
            window_function = str(metadata.get("window_function") or "").strip().lower()
            if window_function and window_function not in self._ALLOWED_PLAN_WINDOW_FUNCTIONS:
                return (
                    None,
                    [f"LLM logical node {node_id} 使用了不支持的 window_function：{window_function}。"],
                    None,
                )
        comparison_basis = (
            str(item.get("comparison_basis") or "").strip()
            or step_comparison_basis.get(step_id, "")
            or str(request.comparison_basis or "").strip()
        )
        if node_type == "compare" and not comparison_basis:
            return None, [f"LLM logical node {node_id} 为 compare，必须提供 comparison_basis。"], None
        limit, limit_errors = self._normalize_limit(item.get("limit"), node_id=node_id)
        if limit_errors:
            return None, limit_errors, None
        return (
            LogicalPlanNode(
                node_id=node_id,
                node_type=cast(LogicalPlanNodeType, node_type),
                description=str(item.get("description") or "").strip(),
                inputs=inputs,
                source_tables=source_tables,
                metrics=metrics,
                dimensions=dimensions,
                filters=filters,
                having=having,
                group_by=group_by,
                partition_by=partition_by,
                order_by=order_by,
                time_range=item.get("time_range") if isinstance(item.get("time_range"), dict) else None,
                comparison_basis=comparison_basis or None,
                limit=limit,
                metadata=metadata,
            ),
            [],
            step_id,
        )

    @staticmethod
    def discover_candidate_step_ids(payload: Any) -> set[str]:
        if not isinstance(payload, list):
            return set()
        step_ids: set[str] = set()
        for item in payload:
            if not isinstance(item, dict):
                continue
            metadata = item.get("metadata")
            if not isinstance(metadata, dict):
                continue
            step_id = str(metadata.get("step_id") or "").strip()
            if step_id:
                step_ids.add(step_id)
        return step_ids

    def validate_join_requirements(
        self,
        *,
        node_id: str,
        node_type: str,
        source_tables: list[str],
        inputs: list[str],
        metadata: dict[str, Any],
    ) -> list[str]:
        return self.join_validator.validate(
            node_id=node_id,
            node_type=node_type,
            source_tables=source_tables,
            inputs=inputs,
            metadata=metadata,
            node_label="LLM logical node",
        )

    @staticmethod
    def step_requires_logical_node(step_type: str) -> bool:
        normalized = str(step_type or "").strip().lower()
        return normalized in {"main", "comparison", "drilldown", "aggregate", "comparison_rollup"}

    def validate_dependency_contract(
        self,
        payload: Any,
        *,
        node_id: str,
        known_step_ids: set[str],
        known_dimensions: set[str],
    ) -> list[str]:
        dependency_contract = self.normalizer.normalize_dependency_contract(payload)
        if not dependency_contract:
            return []
        errors: list[str] = []
        for item in dependency_contract:
            source_step_id = str(item.get("source_step_id") or "").strip()
            if source_step_id and known_step_ids and source_step_id not in known_step_ids:
                errors.append(
                    f"LLM logical node {node_id} 的 dependency_contract 引用了不存在的 step：{source_step_id}。"
                )
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if binding_dimension and binding_dimension not in known_dimensions:
                errors.append(
                    f"LLM logical node {node_id} 的 dependency_contract 使用了不存在的维度：{binding_dimension}。"
                )
        return errors

    def validate_cross_step_inputs(
        self,
        *,
        node_id: str,
        step_id: str,
        inputs: list[str],
        known_node_step_map: dict[str, str],
        step_dependency_map: dict[str, set[str]],
        dependency_contract: Any = None,
    ) -> list[str]:
        if not inputs:
            return []
        allowed_source_steps = set(step_dependency_map.get(step_id, set()))
        allowed_source_steps.update(
            str(item.get("source_step_id") or "").strip()
            for item in self.normalizer.normalize_dependency_contract(dependency_contract)
            if str(item.get("source_step_id") or "").strip()
        )
        errors: list[str] = []
        for input_id in inputs:
            source_step_id = known_node_step_map.get(input_id)
            if not source_step_id or source_step_id == step_id:
                continue
            if source_step_id not in allowed_source_steps:
                errors.append(
                    f"LLM logical node {node_id} 通过输入节点 {input_id} 引用了未声明在 step.depends_on 中的上游步骤：{source_step_id}。"
                )
        return errors

    @staticmethod
    def _allowed_tables(
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
    ) -> set[str]:
        candidate_table_names = {
            str(table.get("name"))
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        }
        required_tables = {
            str(item)
            for item in grounded_context.get("required_tables", [])
            if isinstance(item, str) and item
        }
        return (
            candidate_table_names
            | required_tables
            | ({str(request.business_object)} if request.business_object else set())
        )

    @staticmethod
    def _step_dependency_map(candidate_steps_payload: Any) -> dict[str, set[str]]:
        if not isinstance(candidate_steps_payload, list):
            return {}
        return {
            str(step.get("step_id") or "").strip(): {
                str(dep).strip()
                for dep in step.get("depends_on", [])
                if isinstance(dep, str) and str(dep).strip()
            }
            for step in candidate_steps_payload
            if isinstance(step, dict) and str(step.get("step_id") or "").strip()
        }

    @staticmethod
    def _string_list(payload: Any) -> list[str]:
        if not isinstance(payload, list):
            return []
        return [
            str(item).strip()
            for item in payload
            if isinstance(item, str) and str(item).strip()
        ]

    @staticmethod
    def _normalize_order_by(payload: Any) -> list[dict[str, str]]:
        if not isinstance(payload, list):
            return []
        return [
            {
                "field": str(spec.get("field") or "").strip(),
                "direction": str(spec.get("direction") or "DESC").strip().upper(),
            }
            for spec in payload
            if isinstance(spec, dict) and str(spec.get("field") or "").strip()
        ]

    @staticmethod
    def _resolve_step_id(metadata: dict[str, Any], known_steps: set[str]) -> str:
        step_id = str(metadata.get("step_id") or "").strip()
        if not step_id and len(known_steps) == 1 and "main" in known_steps:
            metadata["step_id"] = "main"
            step_id = "main"
        return step_id

    @staticmethod
    def _normalize_limit(value: Any, *, node_id: str) -> tuple[int | None, list[str]]:
        try:
            limit = int(value) if value is not None else None
        except (TypeError, ValueError):
            limit = None
        if limit is not None and limit <= 0:
            return None, [f"LLM logical node {node_id} 的 limit 必须为正整数。"]
        return limit, []
