from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.models.semantic_schemas import (
    SemanticConfig,
)


@dataclass(frozen=True)
class SemanticSlotArbitrationSpec:
    """Configuration for one semantic list slot arbitration rule."""

    attr_name: str
    override_key: str
    semantic_items: list[Any]
    slot_name: str
    merge_extra_assumption: str
    replace_assumption_if_empty: str
    replace_assumption_if_present: str


@dataclass(frozen=True)
class ScalarSlotArbitrationSpec:
    """Configuration for one scalar slot arbitration rule."""

    attr_name: str
    slot_name: str
    override_present: bool
    assumption_text: str | None


@dataclass(frozen=True)
class ConditionSlotArbitrationSpec:
    """Configuration for one condition-list slot arbitration rule."""

    attr_name: str
    slot_name: str
    signature_builder: Callable[[Any], tuple[Any, str, str]]
    assumption_text: str
    merge_metrics_from_metric_filters: bool


def build_semantic_slot_arbitration_specs(
    semantic: SemanticConfig,
) -> tuple[SemanticSlotArbitrationSpec, ...]:
    return (
        SemanticSlotArbitrationSpec(
            attr_name="metrics",
            override_key="metric",
            semantic_items=list(semantic.metrics),
            slot_name="metrics",
            merge_extra_assumption="LLM 融合理解补充了额外指标",
            replace_assumption_if_empty="LLM 融合理解补充了核心指标",
            replace_assumption_if_present="LLM 融合理解校正核心指标",
        ),
        SemanticSlotArbitrationSpec(
            attr_name="dimensions",
            override_key="dimension",
            semantic_items=list(semantic.dimensions),
            slot_name="dimensions",
            merge_extra_assumption="LLM 融合理解补充了额外维度",
            replace_assumption_if_empty="LLM 融合理解补充了分析维度",
            replace_assumption_if_present="LLM 融合理解校正分析维度",
        ),
    )


def build_scalar_slot_arbitration_specs(
    overrides: dict[str, str],
) -> tuple[ScalarSlotArbitrationSpec, ...]:
    return (
        ScalarSlotArbitrationSpec(
            attr_name="time_range",
            slot_name="time_range",
            override_present=bool(
                overrides.get("time_range_start") and overrides.get("time_range_end")
            ),
            assumption_text="LLM 融合理解补充了时间范围",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="business_object",
            slot_name="business_object",
            override_present=bool(overrides.get("business_object")),
            assumption_text="LLM 融合理解补充了业务主体",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="result_limit",
            slot_name="result_limit",
            override_present=bool(overrides.get("result_limit")),
            assumption_text="LLM 融合理解补充了结果数量约束",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="partition_dimensions",
            slot_name="partition_dimensions",
            override_present=bool(overrides.get("partition_dimensions")),
            assumption_text="LLM 融合理解补充了分组排名维度",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="ranking_order",
            slot_name="ranking_order",
            override_present=bool(overrides.get("ranking_order")),
            assumption_text="LLM 融合理解补充了排名方向",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="ranking_window_function",
            slot_name="ranking_window_function",
            override_present=bool(overrides.get("ranking_window_function")),
            assumption_text="LLM 融合理解补充了排名并列策略",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="comparison_basis",
            slot_name="comparison_basis",
            override_present=False,
            assumption_text="LLM 融合理解补充了对比基线",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="drilldown_target",
            slot_name="drilldown_target",
            override_present=False,
            assumption_text="LLM 融合理解补充了下钻目标",
        ),
        ScalarSlotArbitrationSpec(
            attr_name="aggregation_mode",
            slot_name="aggregation_mode",
            override_present=False,
            assumption_text=None,
        ),
        ScalarSlotArbitrationSpec(
            attr_name="evidence_expectation",
            slot_name="evidence_expectation",
            override_present=False,
            assumption_text=None,
        ),
    )


def build_condition_slot_arbitration_specs() -> tuple[ConditionSlotArbitrationSpec, ...]:
    return (
        ConditionSlotArbitrationSpec(
            attr_name="filters",
            slot_name="filters",
            signature_builder=lambda item: (
                item.dimension_name,
                str(item.operator or "="),
                str(item.value),
            ),
            assumption_text="LLM 融合理解补充了过滤条件",
            merge_metrics_from_metric_filters=False,
        ),
        ConditionSlotArbitrationSpec(
            attr_name="metric_filters",
            slot_name="metric_filters",
            signature_builder=lambda item: (
                item.metric_name,
                str(item.operator or "="),
                str(item.value),
            ),
            assumption_text="LLM 融合理解补充了指标阈值条件",
            merge_metrics_from_metric_filters=True,
        ),
    )
