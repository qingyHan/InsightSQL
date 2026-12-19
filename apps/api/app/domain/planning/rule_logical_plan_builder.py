from __future__ import annotations

from typing import Any, cast

from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer
from app.domain.planning.plan_step_contract_policy import PlanningStepContractPolicy
from app.domain.planning.understanding_guardrail_policy import (
    PlanningUnderstandingGuardrailPolicy,
)
from app.models.enums import IntentType
from app.models.query_contracts import (
    LogicalPlan,
    LogicalPlanNode,
    LogicalPlanNodeType,
    PlanStep,
    StructuredQueryRequest,
)


class PlanningRuleLogicalPlanBuilder:
    """Build the rule-based operator graph for a query plan."""

    _ALLOWED_PLAN_STEP_NODE_HINTS = {"group_by", "aggregate", "compare", "sort", "limit", "window"}
    _ALLOWED_PLAN_WRAPPER_NODE_TYPES = {"cte", "subquery"}
    _ALLOWED_PLAN_POST_NODE_TYPES = {"having", "sort", "limit", "window"}
    _ALLOWED_PLAN_WINDOW_FUNCTIONS = {"row_number", "rank", "dense_rank"}

    def __init__(
        self,
        *,
        normalizer: PlanningLLMCandidateNormalizer | None = None,
        step_contract_policy: PlanningStepContractPolicy | None = None,
        understanding_guardrail_policy: PlanningUnderstandingGuardrailPolicy | None = None,
    ) -> None:
        self.normalizer = normalizer or PlanningLLMCandidateNormalizer()
        self.step_contract_policy = step_contract_policy or PlanningStepContractPolicy()
        self.understanding_guardrail_policy = (
            understanding_guardrail_policy or PlanningUnderstandingGuardrailPolicy()
        )

    def build(
        self,
        request: StructuredQueryRequest,
        grounded_context: dict[str, Any],
        steps: list[PlanStep],
        *,
        strategy: str,
    ) -> LogicalPlan:
        nodes: list[LogicalPlanNode] = []
        required_tables = [
            str(item)
            for item in grounded_context.get("required_tables", [])
            if isinstance(item, str) and item
        ]
        join_path_candidates = (
            grounded_context.get("join_path_candidates", [])
            if isinstance(grounded_context.get("join_path_candidates"), list)
            else []
        )
        join_path_candidates = grounded_context.get("join_path_candidates", [])
        low_confidence_slots = (
            self.understanding_guardrail_policy.understanding_low_confidence_slots(
                grounded_context
            )
        )
        window_guardrail_metadata = (
            self.understanding_guardrail_policy.window_ranking_guardrail_metadata(
                request,
                low_confidence_slots,
            )
        )
        main_step = steps[0] if steps else None
        main_step_metadata = (
            main_step.metadata
            if main_step is not None and isinstance(getattr(main_step, "metadata", None), dict)
            else {}
        )
        main_dependency_contract = self._step_dependency_contract(main_step)
        main_node_type = "aggregate"
        if main_step is not None:
            hinted_main_node_type = self._logical_node_type_for_step(main_step)
            if hinted_main_node_type in {"aggregate", "group_by"}:
                main_node_type = hinted_main_node_type
        main_wrapper_node_chain = self._logical_wrapper_nodes_for_step(main_step)

        scan_node_id = "scan_main"
        nodes.append(
            LogicalPlanNode(
                node_id=scan_node_id,
                node_type="scan",
                description="扫描本次请求涉及的核心业务表",
                source_tables=required_tables,
                metadata={
                    "step_id": "main",
                    "step_type": "main",
                    "candidate_table_count": len(grounded_context.get("candidate_tables", [])),
                },
            )
        )

        current_node_id = scan_node_id
        if len(required_tables) > 1:
            join_node_id = "join_main"
            nodes.append(
                LogicalPlanNode(
                    node_id=join_node_id,
                    node_type="join",
                    description="按照 grounding 阶段筛出的关联路径组合多表上下文",
                    inputs=[current_node_id],
                    source_tables=required_tables,
                    metadata={
                        "step_id": "main",
                        "step_type": "main",
                        "join_path_candidates": join_path_candidates,
                    },
                )
            )
            current_node_id = join_node_id

        if request.time_range or request.filters:
            filter_node_id = "filter_main"
            nodes.append(
                LogicalPlanNode(
                    node_id=filter_node_id,
                    node_type="filter",
                    description="施加时间范围与维度过滤条件",
                    inputs=[current_node_id],
                    source_tables=required_tables,
                    filters=[
                        {
                            "dimension_name": item.dimension_name,
                            "operator": item.operator,
                            "value": item.value,
                        }
                        for item in request.filters
                    ],
                    time_range=request.time_range,
                    metadata={
                        "step_id": "main",
                        "step_type": "main",
                    },
                )
            )
            current_node_id = filter_node_id

        if main_wrapper_node_chain:
            for wrapper_index, wrapper_payload in enumerate(main_wrapper_node_chain, start=1):
                wrapper_node_type = wrapper_payload["wrapper_node_type"]
                wrapper_node_id = (
                    f"main_{wrapper_node_type}"
                    if len(main_wrapper_node_chain) == 1
                    else f"main_{wrapper_node_type}_{wrapper_index}"
                )
                wrapper_metadata: dict[str, Any] = {
                    "step_id": "main",
                    "step_type": "main",
                    "wrapper_index": wrapper_index,
                }
                if main_dependency_contract:
                    wrapper_metadata["dependency_contract"] = main_dependency_contract
                wrapper_name = str(wrapper_payload.get("wrapper_name") or "").strip()
                if wrapper_name:
                    key = "cte_name" if wrapper_node_type == "cte" else "subquery_alias"
                    wrapper_metadata[key] = wrapper_name
                nodes.append(
                    LogicalPlanNode(
                        node_id=wrapper_node_id,
                        node_type=cast(LogicalPlanNodeType, wrapper_node_type),
                        description="主查询的 wrapper 节点",
                        inputs=[current_node_id],
                        source_tables=required_tables,
                        metrics=list(request.metrics),
                        dimensions=list(request.dimensions),
                        group_by=list(request.dimensions),
                        time_range=request.time_range,
                        comparison_basis=request.comparison_basis,
                        metadata=wrapper_metadata,
                    )
                )
                current_node_id = wrapper_node_id

        aggregate_node_id = "aggregate_main"
        nodes.append(
            LogicalPlanNode(
                node_id=aggregate_node_id,
                node_type=cast(LogicalPlanNodeType, main_node_type),
                description="生成主查询所需的指标聚合结果",
                inputs=[current_node_id],
                source_tables=required_tables,
                metrics=list(request.metrics),
                dimensions=list(request.dimensions),
                group_by=list(request.dimensions),
                time_range=request.time_range,
                comparison_basis=request.comparison_basis,
                metadata={
                    "step_id": "main",
                    "step_type": "main",
                    **(
                        {"node_type_hint": main_step_metadata.get("node_type_hint")}
                        if main_step_metadata.get("node_type_hint")
                        else {}
                    ),
                    **(
                        {"wrapper_node_type": main_step_metadata.get("wrapper_node_type")}
                        if main_step_metadata.get("wrapper_node_type")
                        else {}
                    ),
                    **(
                        {"wrapper_node_chain": main_step_metadata.get("wrapper_node_chain")}
                        if main_step_metadata.get("wrapper_node_chain")
                        else {}
                    ),
                    **(
                        {"dependency_contract": main_dependency_contract}
                        if main_dependency_contract
                        else {}
                    ),
                    **(
                        {"understanding_guardrail": window_guardrail_metadata}
                        if window_guardrail_metadata
                        else {}
                    ),
                },
            )
        )
        current_node_id = aggregate_node_id

        if request.metric_filters:
            having_node_id = "having_main"
            nodes.append(
                LogicalPlanNode(
                    node_id=having_node_id,
                    node_type="having",
                    description="按指标阈值条件筛选聚合结果",
                    inputs=[aggregate_node_id],
                    source_tables=required_tables,
                    metrics=list(request.metrics),
                    dimensions=list(request.dimensions),
                    group_by=list(request.dimensions),
                    having=[
                        {
                            "metric_name": item.metric_name,
                            "operator": item.operator,
                            "value": item.value,
                        }
                        for item in request.metric_filters
                    ],
                    time_range=request.time_range,
                    comparison_basis=request.comparison_basis,
                    metadata={
                        "step_id": "main",
                        "step_type": "main",
                    },
                )
            )
            current_node_id = having_node_id

        last_node_by_step: dict[str, str] = {"main": aggregate_node_id}
        if request.metric_filters:
            last_node_by_step["main"] = current_node_id
        main_post_node_chain = self._logical_post_nodes_for_step(main_step)
        ranking_window_function = request.ranking_window_function or "row_number"
        window_ranking_requested = bool(
            request.ranking_window_function
            or (request.partition_dimensions and request.result_limit)
        )
        suppress_window_ranking = (
            self.understanding_guardrail_policy.should_suppress_window_ranking(
                request,
                low_confidence_slots,
            )
        )
        if suppress_window_ranking:
            main_post_node_chain = [
                item
                for item in main_post_node_chain
                if str(item.get("node_type") or "").strip().lower() != "window"
            ]
        if (
            window_ranking_requested
            and not any(
                str(item.get("node_type") or "").strip().lower() == "window"
                for item in main_post_node_chain
            )
            and not suppress_window_ranking
        ):
            main_post_node_chain = [
                {
                    "node_type": "window",
                    "order_by": [
                        {"field": request.metrics[0], "direction": request.ranking_order or "desc"}
                    ]
                    if request.metrics
                    else [],
                    "partition_by": list(request.partition_dimensions),
                    "window_function": ranking_window_function,
                    **({"limit": request.result_limit} if request.result_limit else {}),
                },
                *main_post_node_chain,
            ]
        base_requires_window_ranking = bool(
            request.intent_type == IntentType.RANKING
            and request.metrics
            and (
                window_ranking_requested
                or (
                    request.result_limit
                    and (
                        request.partition_dimensions
                        or ranking_window_function in {"rank", "dense_rank"}
                    )
                )
            )
        )
        requires_window_ranking = bool(base_requires_window_ranking and not suppress_window_ranking)
        suppress_ranking_sort_limit = bool(suppress_window_ranking and request.partition_dimensions)
        ranking_direction = request.ranking_order or "desc"
        if main_post_node_chain:
            current_node_id = self._append_logical_post_node_chain(
                nodes,
                step_id="main",
                step_type="main",
                goal="主查询后置算子链",
                current_node_id=current_node_id,
                source_tables=required_tables,
                metrics=list(request.metrics),
                dimensions=list(request.dimensions),
                time_range=request.time_range,
                comparison_basis=request.comparison_basis,
                post_node_chain=main_post_node_chain,
                dependency_contract=main_dependency_contract,
                understanding_guardrail=window_guardrail_metadata,
            )
            last_node_by_step["main"] = current_node_id
        else:
            if requires_window_ranking:
                window_node_id = "window_main"
                nodes.append(
                    LogicalPlanNode(
                        node_id=window_node_id,
                        node_type="window",
                        description="按分组维度生成组内排名结果",
                        inputs=[current_node_id],
                        source_tables=required_tables,
                        metrics=list(request.metrics),
                        dimensions=list(request.dimensions),
                        group_by=list(request.dimensions),
                        partition_by=list(request.partition_dimensions),
                        order_by=[{"field": request.metrics[0], "direction": ranking_direction}],
                        time_range=request.time_range,
                        comparison_basis=request.comparison_basis,
                        limit=request.result_limit,
                        metadata={
                            "step_id": "main",
                            "step_type": "main",
                            "window_function": ranking_window_function,
                            "window_alias": "__rank",
                            "window_filter_operator": "<=",
                            "window_filter_value": request.result_limit,
                            "sort_reason": "partitioned_ranking"
                            if request.partition_dimensions
                            else "ranking_with_ties",
                            **(
                                {"understanding_guardrail": window_guardrail_metadata}
                                if window_guardrail_metadata
                                else {}
                            ),
                        },
                    )
                )
                current_node_id = window_node_id
                last_node_by_step["main"] = window_node_id
            elif request.intent_type == IntentType.RANKING and request.metrics:
                sort_node_id = "sort_main"
                nodes.append(
                    LogicalPlanNode(
                        node_id=sort_node_id,
                        node_type="sort",
                        description="按核心指标排序，突出排名结果",
                        inputs=[current_node_id],
                        source_tables=required_tables,
                        metrics=list(request.metrics),
                        dimensions=list(request.dimensions),
                        group_by=list(request.dimensions),
                        order_by=[{"field": request.metrics[0], "direction": ranking_direction}],
                        time_range=request.time_range,
                        comparison_basis=request.comparison_basis,
                        metadata={
                            "step_id": "main",
                            "step_type": "main",
                            "sort_reason": "ranking",
                            **(
                                {"understanding_guardrail": window_guardrail_metadata}
                                if window_guardrail_metadata
                                else {}
                            ),
                        },
                    )
                )
                current_node_id = sort_node_id
                last_node_by_step["main"] = sort_node_id
            if (
                request.result_limit
                and not requires_window_ranking
                and not suppress_ranking_sort_limit
            ):
                limit_node_id = "limit_main"
                nodes.append(
                    LogicalPlanNode(
                        node_id=limit_node_id,
                        node_type="limit",
                        description="按结果数量约束截断最终输出",
                        inputs=[current_node_id],
                        source_tables=required_tables,
                        limit=request.result_limit,
                        metadata={
                            "step_id": "main",
                            "step_type": "main",
                            **(
                                {"understanding_guardrail": window_guardrail_metadata}
                                if window_guardrail_metadata
                                else {}
                            ),
                        },
                    )
                )
                current_node_id = limit_node_id
                last_node_by_step["main"] = limit_node_id
        for step in steps[1:]:
            upstream_inputs = [
                last_node_by_step[dependency]
                for dependency in step.depends_on
                if dependency in last_node_by_step
            ] or [aggregate_node_id]
            node_type = self._logical_node_type_for_step(step)
            wrapper_node_chain = self._logical_wrapper_nodes_for_step(step)
            dependency_contract = self._step_dependency_contract(step)
            current_inputs = list(upstream_inputs)
            if wrapper_node_chain:
                for wrapper_index, wrapper_payload in enumerate(wrapper_node_chain, start=1):
                    wrapper_node_type = wrapper_payload["wrapper_node_type"]
                    wrapper_node_id = (
                        f"{step.step_id}_{wrapper_node_type}"
                        if len(wrapper_node_chain) == 1
                        else f"{step.step_id}_{wrapper_node_type}_{wrapper_index}"
                    )
                    step_wrapper_metadata: dict[str, Any] = {
                        "step_id": step.step_id,
                        "target_dimension": step.target_dimension,
                        "step_type": step.step_type,
                        "wrapper_index": wrapper_index,
                    }
                    if dependency_contract:
                        step_wrapper_metadata["dependency_contract"] = dependency_contract
                    wrapper_name = str(wrapper_payload.get("wrapper_name") or "").strip()
                    if wrapper_name:
                        key = "cte_name" if wrapper_node_type == "cte" else "subquery_alias"
                        step_wrapper_metadata[key] = wrapper_name
                    nodes.append(
                        LogicalPlanNode(
                            node_id=wrapper_node_id,
                            node_type=cast(LogicalPlanNodeType, wrapper_node_type),
                            description=f"{step.goal} 的 {wrapper_node_type} wrapper",
                            inputs=current_inputs,
                            source_tables=required_tables,
                            metrics=list(request.metrics),
                            dimensions=list(step.binding_dimensions or request.dimensions),
                            group_by=list(step.binding_dimensions or request.dimensions),
                            time_range=step.time_range or request.time_range,
                            comparison_basis=request.comparison_basis,
                            metadata=step_wrapper_metadata,
                        )
                    )
                    current_inputs = [wrapper_node_id]
            nodes.append(
                LogicalPlanNode(
                    node_id=f"{step.step_id}_node",
                    node_type=cast(LogicalPlanNodeType, node_type),
                    description=step.goal,
                    inputs=current_inputs,
                    source_tables=required_tables,
                    metrics=list(request.metrics),
                    dimensions=list(step.binding_dimensions or request.dimensions),
                    group_by=list(step.binding_dimensions or request.dimensions),
                    time_range=step.time_range or request.time_range,
                    comparison_basis=request.comparison_basis,
                    metadata={
                        "step_id": step.step_id,
                        "target_dimension": step.target_dimension,
                        "step_type": step.step_type,
                        **(
                            {"node_type_hint": step.metadata.get("node_type_hint")}
                            if isinstance(step.metadata, dict)
                            and step.metadata.get("node_type_hint")
                            else {}
                        ),
                        **(
                            {"wrapper_node_type": step.metadata.get("wrapper_node_type")}
                            if isinstance(step.metadata, dict)
                            and step.metadata.get("wrapper_node_type")
                            else {}
                        ),
                        **(
                            {"wrapper_node_chain": step.metadata.get("wrapper_node_chain")}
                            if isinstance(step.metadata, dict)
                            and step.metadata.get("wrapper_node_chain")
                            else {}
                        ),
                        **(
                            {"dependency_contract": dependency_contract}
                            if dependency_contract
                            else {}
                        ),
                    },
                )
            )
            current_step_node_id = f"{step.step_id}_node"
            post_node_chain = self._logical_post_nodes_for_step(step)
            if post_node_chain:
                current_step_node_id = self._append_logical_post_node_chain(
                    nodes,
                    step_id=step.step_id,
                    step_type=step.step_type,
                    goal=step.goal,
                    current_node_id=current_step_node_id,
                    source_tables=required_tables,
                    metrics=list(request.metrics),
                    dimensions=list(step.binding_dimensions or request.dimensions),
                    time_range=step.time_range or request.time_range,
                    comparison_basis=request.comparison_basis,
                    post_node_chain=post_node_chain,
                    dependency_contract=dependency_contract,
                )
            last_node_by_step[step.step_id] = current_step_node_id

        root_node_id = nodes[-1].node_id if nodes else None
        notes = [
            "当前 logical_plan 为规划表达层，执行由 QueryPlan/确定性模板链承接。",
        ]
        if len(required_tables) > 1 and not join_path_candidates:
            notes.append("当前未找到明确 join path 候选，后续 compiler 需要显式补齐校验。")
        if suppress_window_ranking and request.intent_type == IntentType.RANKING:
            notes.append(
                "理解阶段的分组维度或排名槽位仍低置信，当前暂不自动进入窗口排名 compiler 主链。"
            )
        return LogicalPlan(
            strategy=strategy,
            root_node_id=root_node_id,
            nodes=nodes,
            notes=notes,
        )

    def _logical_node_type_for_step(self, step: PlanStep) -> str:
        node_type_hint = (
            str(step.metadata.get("node_type_hint") or "").strip().lower()
            if isinstance(step.metadata, dict)
            else ""
        )
        if node_type_hint in self._ALLOWED_PLAN_STEP_NODE_HINTS:
            return node_type_hint
        if step.step_type == "comparison":
            return "compare"
        if step.step_type in {"aggregate", "comparison_rollup"}:
            return "aggregate"
        if step.step_type == "drilldown":
            return "group_by"
        return "aggregate"

    def _logical_wrapper_node_type_for_step(self, step: PlanStep) -> str | None:
        if not isinstance(step.metadata, dict):
            return None
        wrapper_node_type = str(step.metadata.get("wrapper_node_type") or "").strip().lower()
        if wrapper_node_type in self._ALLOWED_PLAN_WRAPPER_NODE_TYPES:
            return wrapper_node_type
        return None

    def logical_wrapper_nodes_for_step(self, step: PlanStep | None) -> list[dict[str, str]]:
        return self._logical_wrapper_nodes_for_step(step)

    def _logical_wrapper_nodes_for_step(self, step: PlanStep | None) -> list[dict[str, str]]:
        if step is None or not isinstance(step.metadata, dict):
            return []
        wrapper_chain = step.metadata.get("wrapper_node_chain")
        if isinstance(wrapper_chain, list):
            normalized = self.normalizer.normalize_wrapper_node_chain(wrapper_chain)
            if normalized:
                return normalized
        wrapper_node_type = self._logical_wrapper_node_type_for_step(step)
        if not wrapper_node_type:
            return []
        wrapper_payload = {"wrapper_node_type": wrapper_node_type}
        wrapper_name = str(step.metadata.get("wrapper_name") or "").strip()
        if wrapper_name:
            wrapper_payload["wrapper_name"] = wrapper_name
        return [wrapper_payload]

    def logical_post_nodes_for_step(self, step: PlanStep | None) -> list[dict[str, Any]]:
        return self._logical_post_nodes_for_step(step)

    def _logical_post_nodes_for_step(self, step: PlanStep | None) -> list[dict[str, Any]]:
        if step is None or not isinstance(step.metadata, dict):
            return []
        payload = step.metadata.get("post_node_chain")
        if isinstance(payload, list):
            return self.normalizer.normalize_post_node_chain(payload)
        return []

    def _append_logical_post_node_chain(
        self,
        nodes: list[LogicalPlanNode],
        *,
        step_id: str,
        step_type: str,
        goal: str,
        current_node_id: str,
        source_tables: list[str],
        metrics: list[str],
        dimensions: list[str],
        time_range: dict[str, Any] | None,
        comparison_basis: str | None,
        post_node_chain: list[dict[str, Any]],
        dependency_contract: list[dict[str, Any]] | None = None,
        understanding_guardrail: dict[str, Any] | None = None,
    ) -> str:
        order_by_fallback = [{"field": metrics[0], "direction": "DESC"}] if metrics else []
        for index, payload in enumerate(post_node_chain, start=1):
            node_type = str(payload.get("node_type") or "").strip().lower()
            if node_type not in self._ALLOWED_PLAN_POST_NODE_TYPES:
                continue
            node_id = f"{step_id}_{node_type}_{index}"
            metadata: dict[str, Any] = {
                "step_id": step_id,
                "step_type": step_type,
                "post_node_index": index,
            }
            if dependency_contract:
                metadata["dependency_contract"] = dependency_contract
            if understanding_guardrail:
                metadata["understanding_guardrail"] = understanding_guardrail
            if node_type == "window":
                window_function = (
                    str(payload.get("window_function") or "row_number").strip().lower()
                )
                if window_function in self._ALLOWED_PLAN_WINDOW_FUNCTIONS:
                    metadata["window_function"] = window_function
                metadata["window_alias"] = (
                    str(payload.get("window_alias") or "__rank").strip() or "__rank"
                )
            nodes.append(
                LogicalPlanNode(
                    node_id=node_id,
                    node_type=cast(LogicalPlanNodeType, node_type),
                    description=f"{goal} 的 {node_type} 后置算子",
                    inputs=[current_node_id],
                    source_tables=source_tables,
                    metrics=list(metrics),
                    dimensions=list(dimensions),
                    group_by=list(dimensions),
                    having=[dict(item) for item in payload.get("having", [])]
                    if node_type == "having"
                    else [],
                    order_by=[
                        {
                            "field": str(item.get("field") or "").strip(),
                            "direction": str(item.get("direction") or "DESC").strip(),
                        }
                        for item in (payload.get("order_by") or order_by_fallback)
                        if isinstance(item, dict) and str(item.get("field") or "").strip()
                    ]
                    if node_type in {"sort", "window"}
                    else [],
                    partition_by=[
                        str(field_name).strip()
                        for field_name in payload.get("partition_by", [])
                        if isinstance(field_name, str) and str(field_name).strip()
                    ]
                    if node_type == "window"
                    else [],
                    limit=int(payload["limit"])
                    if node_type in {"limit", "window"} and payload.get("limit") is not None
                    else None,
                    time_range=time_range,
                    comparison_basis=comparison_basis,
                    metadata=metadata,
                )
            )
            current_node_id = node_id
        return current_node_id

    def _step_dependency_contract(self, step: PlanStep | None) -> list[dict[str, Any]]:
        if step is None:
            return []
        metadata = step.metadata if isinstance(step.metadata, dict) else {}
        payload = metadata.get("dependency_contract")
        if isinstance(payload, list):
            normalized = self.normalizer.normalize_dependency_contract(payload)
            if normalized:
                return normalized
        return self.step_contract_policy.default_step_dependency_contract(
            step_type=step.step_type,
            depends_on=list(step.depends_on or []),
            binding_dimensions=list(step.binding_dimensions or []),
            target_dimension=step.target_dimension,
        )
