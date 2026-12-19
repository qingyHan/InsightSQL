from __future__ import annotations

from enum import StrEnum
from typing import Any


class FailureAttributionStage(StrEnum):
    """Canonical failure stages shared by runtime, feedback, and evaluation."""

    UNDERSTANDING = "understanding"
    SEMANTIC_GROUNDING = "semantic_grounding"
    PLANNING = "planning"
    SQL_GENERATION = "sql_generation"
    SQL_SAFETY = "sql_safety"
    SQL_EXECUTION = "sql_execution"
    REPAIR = "repair"
    VISUALIZATION = "visualization"
    INSIGHT = "insight"
    RESULT_VALIDATION = "result_validation"
    SEMANTIC_MISMATCH = "semantic_mismatch"
    UNKNOWN = "unknown"


FAILED_TRACE_STATUSES = {"failed", "blocked"}

FAILURE_STAGE_LABELS = {
    FailureAttributionStage.UNDERSTANDING: "意图理解",
    FailureAttributionStage.SEMANTIC_GROUNDING: "语义定位",
    FailureAttributionStage.PLANNING: "查询规划",
    FailureAttributionStage.SQL_GENERATION: "SQL 生成",
    FailureAttributionStage.SQL_SAFETY: "SQL 安全",
    FailureAttributionStage.SQL_EXECUTION: "SQL 执行",
    FailureAttributionStage.REPAIR: "自动修复",
    FailureAttributionStage.VISUALIZATION: "可视化",
    FailureAttributionStage.INSIGHT: "洞察生成",
    FailureAttributionStage.RESULT_VALIDATION: "结果校验",
    FailureAttributionStage.SEMANTIC_MISMATCH: "语义不一致",
    FailureAttributionStage.UNKNOWN: "未知阶段",
}

_FAILURE_STAGE_ALIASES = {
    "understanding": FailureAttributionStage.UNDERSTANDING,
    "role_scope": FailureAttributionStage.SEMANTIC_GROUNDING,
    "grounding": FailureAttributionStage.SEMANTIC_GROUNDING,
    "semantic_grounding": FailureAttributionStage.SEMANTIC_GROUNDING,
    "semantic": FailureAttributionStage.SEMANTIC_GROUNDING,
    "planning": FailureAttributionStage.PLANNING,
    "query_planning": FailureAttributionStage.PLANNING,
    "sql_generation": FailureAttributionStage.SQL_GENERATION,
    "preflight": FailureAttributionStage.SQL_SAFETY,
    "approval": FailureAttributionStage.SQL_SAFETY,
    "safety": FailureAttributionStage.SQL_SAFETY,
    "sql_safety": FailureAttributionStage.SQL_SAFETY,
    "execution_prepare": FailureAttributionStage.SQL_EXECUTION,
    "execution": FailureAttributionStage.SQL_EXECUTION,
    "sql_execution": FailureAttributionStage.SQL_EXECUTION,
    "repair": FailureAttributionStage.REPAIR,
    "visualization": FailureAttributionStage.VISUALIZATION,
    "chart": FailureAttributionStage.VISUALIZATION,
    "insight": FailureAttributionStage.INSIGHT,
    "post_processing": FailureAttributionStage.RESULT_VALIDATION,
    "result_quality": FailureAttributionStage.RESULT_VALIDATION,
    "result_validation": FailureAttributionStage.RESULT_VALIDATION,
    "semantic_mismatch": FailureAttributionStage.SEMANTIC_MISMATCH,
}


def normalize_failure_stage(value: Any) -> str:
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not text:
        return FailureAttributionStage.UNKNOWN.value
    return _FAILURE_STAGE_ALIASES.get(text, FailureAttributionStage.UNKNOWN).value


def normalize_failure_stage_distribution(value: Any) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    normalized: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        try:
            count = int(raw_count or 0)
        except (TypeError, ValueError):
            continue
        if count <= 0:
            continue
        stage = normalize_failure_stage(raw_key)
        normalized[stage] = normalized.get(stage, 0) + count
    return dict(sorted(normalized.items()))


def failure_stage_catalog() -> list[dict[str, str]]:
    return [
        {"key": stage.value, "label": label}
        for stage, label in FAILURE_STAGE_LABELS.items()
    ]


def is_failed_trace_status(value: Any) -> bool:
    return str(value or "").strip().lower() in FAILED_TRACE_STATUSES


def failure_stage_from_trace_event(event: Any) -> str | None:
    if not isinstance(event, dict):
        return None
    if not is_failed_trace_status(event.get("status")):
        return None
    return normalize_failure_stage(event.get("stage"))
