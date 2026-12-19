"""Materialize LLM planning step candidates into PlanStep contracts."""

from __future__ import annotations

from typing import Any

from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer
from app.domain.planning.plan_step_contract_policy import PlanningStepContractPolicy
from app.models.query_contracts import (
    PlanStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanningLLMPlanStepMaterializer:
    """Validate and materialize LLM candidate steps."""

    _ALLOWED_STEP_TYPES = {"main", "comparison", "comparison_rollup", "drilldown", "aggregate"}

    def __init__(
        self,
        normalizer: PlanningLLMCandidateNormalizer,
        step_contract_policy: PlanningStepContractPolicy | None = None,
    ) -> None:
        self.normalizer = normalizer
        self.step_contract_policy = step_contract_policy or PlanningStepContractPolicy()

    def materialize(
        self,
        candidate: dict[str, Any],
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> tuple[list[PlanStep], list[str]]:
        errors: list[str] = []
        payload = candidate.get("steps", [])
        if not isinstance(payload, list) or not payload:
            return [], ["LLM plan candidate 未返回有效 steps。"]
        step_ids: set[str] = set()
        known_dimensions = {dimension.name for dimension in semantic.dimensions}
        known_metrics = {metric.name for metric in semantic.metrics} | {"record_count"}
        steps: list[PlanStep] = []
        for index, item in enumerate(payload, start=1):
            if not isinstance(item, dict):
                errors.append(f"第 {index} 个 planning step 不是对象。")
                continue
            step_id = str(item.get("step_id") or "").strip()
            step_type = str(item.get("step_type") or "").strip()
            if not step_id:
                errors.append(f"第 {index} 个 planning step 缺少 step_id。")
                continue
            if step_id in step_ids:
                errors.append(f"planning step_id 重复：{step_id}。")
                continue
            if step_type not in self._ALLOWED_STEP_TYPES:
                errors.append(f"planning step {step_id} 使用了不支持的 step_type：{step_type}。")
                continue
            if step_type == "comparison" and not (
                str(request.comparison_basis or "").strip()
                or str(item.get("comparison_basis") or "").strip()
            ):
                errors.append(f"planning step {step_id} 为 comparison，必须提供 comparison_basis。")
                continue
            depends_on = [
                str(dep).strip()
                for dep in item.get("depends_on", [])
                if isinstance(dep, str) and str(dep).strip()
            ]
            missing_dependencies = [dep for dep in depends_on if dep not in step_ids]
            if missing_dependencies:
                errors.append(
                    f"planning step {step_id} 依赖了尚未定义的步骤：{'、'.join(missing_dependencies)}。"
                )
                continue
            binding_dimensions = [
                str(dimension).strip()
                for dimension in item.get("binding_dimensions", [])
                if isinstance(dimension, str) and str(dimension).strip()
            ]
            unknown_binding_dimensions = [
                dimension for dimension in binding_dimensions if dimension not in known_dimensions
            ]
            if unknown_binding_dimensions:
                errors.append(
                    f"planning step {step_id} 绑定了不存在的维度：{'、'.join(unknown_binding_dimensions)}。"
                )
                continue
            target_dimension = str(item.get("target_dimension") or "").strip() or None
            if target_dimension and target_dimension not in known_dimensions:
                errors.append(
                    f"planning step {step_id} 指向了不存在的 target_dimension：{target_dimension}。"
                )
                continue
            metadata = (
                dict(item.get("metadata", {})) if isinstance(item.get("metadata"), dict) else {}
            )
            dependency_contract_errors = self.validate_dependency_contract(
                metadata.get("dependency_contract"),
                depends_on=depends_on,
                known_dimensions=known_dimensions,
                known_step_ids=step_ids,
                step_id=step_id,
            )
            if dependency_contract_errors:
                errors.extend(dependency_contract_errors)
                continue
            post_node_errors = self.validate_post_node_chain(
                metadata.get("post_node_chain"),
                known_dimensions=known_dimensions,
                known_metrics=known_metrics,
                step_id=step_id,
            )
            if post_node_errors:
                errors.extend(post_node_errors)
                continue
            if depends_on and not metadata.get("dependency_contract"):
                metadata["dependency_contract"] = (
                    self.step_contract_policy.default_step_dependency_contract(
                        step_type=step_type,
                        depends_on=depends_on,
                        binding_dimensions=binding_dimensions,
                        target_dimension=target_dimension,
                    )
                )
            time_range = (
                item.get("time_range")
                if isinstance(item.get("time_range"), dict)
                else request.time_range
            )
            step_name = str(item.get("name") or step_id).strip() or step_id
            goal = str(item.get("goal") or "").strip() or f"执行 {step_name}"
            steps.append(
                PlanStep(
                    step_id=step_id,
                    name=step_name,
                    goal=goal,
                    step_type=step_type,
                    depends_on=depends_on,
                    binding_dimensions=binding_dimensions,
                    target_dimension=target_dimension,
                    time_range=time_range,
                    metadata=metadata,
                )
            )
            step_ids.add(step_id)
        if not steps:
            return [], errors or ["LLM plan candidate 未生成可用 step。"]
        first_step = steps[0]
        if first_step.step_id != "main" or first_step.step_type != "main":
            errors.append("LLM plan candidate 的首个步骤必须是 main/main。")
        return steps, errors

    def validate_dependency_contract(
        self,
        payload: Any,
        *,
        depends_on: list[str],
        known_dimensions: set[str],
        known_step_ids: set[str],
        step_id: str,
    ) -> list[str]:
        dependency_contract = self.normalizer.normalize_dependency_contract(payload)
        if not dependency_contract:
            return []
        errors: list[str] = []
        allowed_source_steps = set(depends_on)
        for item in dependency_contract:
            source_step_id = str(item.get("source_step_id") or "").strip()
            if source_step_id not in known_step_ids:
                errors.append(
                    f"planning step {step_id} 的 dependency_contract 引用了尚未定义的步骤：{source_step_id}。"
                )
            elif source_step_id not in allowed_source_steps:
                errors.append(
                    f"planning step {step_id} 的 dependency_contract 引用了未声明在 depends_on 中的步骤：{source_step_id}。"
                )
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if binding_dimension and binding_dimension not in known_dimensions:
                errors.append(
                    f"planning step {step_id} 的 dependency_contract 使用了不存在的维度：{binding_dimension}。"
                )
        return errors

    def validate_post_node_chain(
        self,
        payload: Any,
        *,
        known_dimensions: set[str],
        known_metrics: set[str],
        step_id: str,
    ) -> list[str]:
        post_node_chain = self.normalizer.normalize_post_node_chain(payload)
        if not post_node_chain:
            return []
        errors: list[str] = []
        known_order_fields = set(known_dimensions) | set(known_metrics)
        window_index = next(
            (
                index
                for index, node in enumerate(post_node_chain)
                if str(node.get("node_type") or "").strip().lower() == "window"
            ),
            -1,
        )
        for index, node in enumerate(post_node_chain, start=1):
            node_type = str(node.get("node_type") or "").strip().lower()
            is_last = index == len(post_node_chain)
            if node_type == "having":
                unknown_metrics = [
                    item["metric_name"]
                    for item in node.get("having", [])
                    if isinstance(item, dict)
                    and str(item.get("metric_name") or "").strip() not in known_metrics
                ]
                if unknown_metrics:
                    errors.append(
                        f"planning step {step_id} 的 post_node_chain.having 引用了不存在的指标：{'、'.join(unknown_metrics)}。"
                    )
            if node_type in {"sort", "window"}:
                order_fields = [
                    str(item.get("field") or "").strip()
                    for item in node.get("order_by", [])
                    if isinstance(item, dict) and str(item.get("field") or "").strip()
                ]
                unknown_order_fields = [
                    field_name for field_name in order_fields if field_name not in known_order_fields
                ]
                if unknown_order_fields:
                    errors.append(
                        f"planning step {step_id} 的 post_node_chain.{node_type} 使用了不存在的排序字段：{'、'.join(unknown_order_fields)}。"
                    )
            if node_type == "limit" and not is_last:
                errors.append(
                    f"planning step {step_id} 的 post_node_chain 中，limit 必须是最后一个节点。"
                )
            if node_type == "window":
                partition_by = [
                    str(field_name).strip()
                    for field_name in node.get("partition_by", [])
                    if isinstance(field_name, str) and str(field_name).strip()
                ]
                unknown_partitions = [
                    field_name for field_name in partition_by if field_name not in known_dimensions
                ]
                if unknown_partitions:
                    errors.append(
                        f"planning step {step_id} 的 post_node_chain.window 使用了不存在的 PARTITION BY 维度：{'、'.join(unknown_partitions)}。"
                    )
                if not node.get("order_by"):
                    errors.append(
                        f"planning step {step_id} 的 post_node_chain.window 缺少 ORDER BY。"
                    )
                if not node.get("limit"):
                    errors.append(
                        f"planning step {step_id} 的 post_node_chain.window 缺少有效 limit。"
                    )
                trailing_node_types = [
                    str(item.get("node_type") or "").strip().lower()
                    for item in post_node_chain[window_index + 1 :]
                    if isinstance(item, dict)
                ]
                if trailing_node_types and trailing_node_types not in (
                    ["sort"],
                    ["limit"],
                    ["sort", "limit"],
                ):
                    errors.append(
                        f"planning step {step_id} 的 post_node_chain 中，window 后仅允许继续跟 sort / limit。"
                    )
        return errors
