"""Drilldown dimension and runtime-binding rules for SQL compilation."""

from __future__ import annotations

from typing import Any

from app.models.query_contracts import (
    RuntimeBinding,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLDrilldownContextPolicy:
    @staticmethod
    def resolve_dimension(
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> str | None:
        metric_name = request.metrics[0] if request.metrics else None
        primary_dimension = request.dimensions[0] if request.dimensions else None
        if metric_name and primary_dimension:
            for rule in semantic.drilldown_rules:
                if rule.metric_name != metric_name or primary_dimension not in rule.dimensions:
                    continue
                dimension_index = rule.dimensions.index(primary_dimension)
                if dimension_index + 1 < len(rule.dimensions):
                    return rule.dimensions[dimension_index + 1]
        if primary_dimension:
            dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
            primary = dimension_map.get(primary_dimension)
            if primary and primary.drilldown_to:
                return primary.drilldown_to[0]
        return None

    @staticmethod
    def build_runtime_bindings(
        step: Any,
        request: StructuredQueryRequest,
    ) -> list[RuntimeBinding]:
        if step.step_type != "drilldown" or not request.dimensions:
            return []
        metadata = getattr(step, "metadata", None)
        dependency_contract = (
            metadata.get("dependency_contract") if isinstance(metadata, dict) else []
        )
        depends_on = list(step.depends_on or ["main"])
        binding_dimensions = list(step.binding_dimensions or request.dimensions[:1])
        runtime_bindings: list[RuntimeBinding] = []
        if isinstance(dependency_contract, list):
            for item in dependency_contract:
                if not isinstance(item, dict):
                    continue
                source_step_id = str(item.get("source_step_id") or "").strip()
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                if not source_step_id or not binding_dimension:
                    continue
                runtime_bindings.append(
                    RuntimeBinding(
                        source_step_id=source_step_id,
                        source_field=binding_dimension,
                        target_dimension_name=binding_dimension,
                        description=str(
                            item.get("description")
                            or f"根据 {source_step_id} 的首行结果聚焦 {binding_dimension}"
                        ),
                    )
                )
        if runtime_bindings:
            return runtime_bindings
        for source_step_id, dimension_name in zip(depends_on, binding_dimensions, strict=False):
            runtime_bindings.append(
                RuntimeBinding(
                    source_step_id=source_step_id,
                    source_field=dimension_name,
                    target_dimension_name=dimension_name,
                    description=f"根据 {source_step_id} 的首行结果聚焦 {dimension_name}",
                )
            )
        return runtime_bindings
