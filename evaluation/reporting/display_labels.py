from __future__ import annotations

from typing import Any

from app.application.governance_labels import (
    trusted_observability_evidence_type_labels,
    trusted_observability_review_action_labels,
    trusted_observability_semantic_evidence_labels,
)
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.query_runtime.failure_attribution import FailureAttributionStage

FAILURE_STAGE_LABELS: dict[str, str] = {
    FailureAttributionStage.UNDERSTANDING.value: "意图理解",
    FailureAttributionStage.SEMANTIC_GROUNDING.value: "语义定位",
    FailureAttributionStage.PLANNING.value: "查询规划",
    FailureAttributionStage.SQL_GENERATION.value: "SQL 生成",
    FailureAttributionStage.SQL_SAFETY.value: "SQL 安全",
    FailureAttributionStage.SQL_EXECUTION.value: "SQL 执行",
    FailureAttributionStage.REPAIR.value: "自动修复",
    FailureAttributionStage.VISUALIZATION.value: "可视化",
    FailureAttributionStage.INSIGHT.value: "洞察生成",
    FailureAttributionStage.RESULT_VALIDATION.value: "结果校验",
    FailureAttributionStage.SEMANTIC_MISMATCH.value: "语义不一致",
    FailureAttributionStage.UNKNOWN.value: "未知阶段",
}

FAILURE_STAGE_ORDER = tuple(FAILURE_STAGE_LABELS)

RUNTIME_FEEDBACK_TYPE_LABELS: dict[str, str] = {
    "result_quality": "结果质量",
    "visualization_preference": "图表偏好",
    "workflow": "工作流体验",
    "ui_experience": "页面交互",
}

RUNTIME_FEEDBACK_TYPE_ORDER = tuple(RUNTIME_FEEDBACK_TYPE_LABELS)

RUNTIME_FEEDBACK_PROVIDER_LABELS: dict[str, str] = {
    "api": "统一远程 API",
    "local_api": "本地/API 路由",
    "compatible_api": "兼容 API",
    "local_hybrid_api": "本地混合 API",
    "local": "本地模型",
    "heuristic": "规则引擎",
    "heuristic_fast_path": "规则快速路径",
    "fallback": "回退链路",
    "policy_guard": "策略阻断",
    "openai": "OpenAI",
    "deepseek": "DeepSeek",
    "unknown": "未知",
}

RUNTIME_FEEDBACK_PROVIDER_ORDER = tuple(RUNTIME_FEEDBACK_PROVIDER_LABELS)

MODEL_ROUTE_THRESHOLD_LABELS: dict[str, str] = {
    "local_llm_route_score_max": "本地模型路由分数上限",
    "hybrid_strong_model_threshold": "混合模式强模型阈值",
    "local_hybrid_strong_model_threshold": "本地混合强模型阈值",
}

MODEL_ROUTE_THRESHOLD_ORDER = tuple(MODEL_ROUTE_THRESHOLD_LABELS)

MODEL_ROUTE_CASE_LABELS: dict[str, str] = {
    "understanding_low_complexity": "低复杂度意图理解",
    "understanding_clarification_retry": "意图理解追问重试",
    "insight_high_complexity": "高复杂度洞察生成",
    "insight_retry": "洞察重试",
}

MODEL_ROUTE_CASE_ORDER = tuple(MODEL_ROUTE_CASE_LABELS)

INSIGHT_EVIDENCE_CALIBRATION_CASE_LABELS: dict[str, str] = {
    "supported_row_reason": "行证据支持原因",
    "unsupported_row_reason": "行证据不支持原因",
    "contextual_suggestion": "上下文建议证据",
    "report_reference_suggestion": "报告引用建议",
}

INSIGHT_EVIDENCE_CALIBRATION_CASE_ORDER = tuple(INSIGHT_EVIDENCE_CALIBRATION_CASE_LABELS)

INSIGHT_EVIDENCE_VALIDATION_FIELD_LABELS: dict[str, str] = {
    "supported_item_count": "支持项",
    "contextual_support_item_count": "上下文支持项",
    "downgraded_item_count": "降级项",
    "dropped_reference_count": "丢弃引用",
}

INSIGHT_EVIDENCE_VALIDATION_FIELD_ORDER = tuple(INSIGHT_EVIDENCE_VALIDATION_FIELD_LABELS)

TRAINING_EXPERIMENT_CLASSIFICATION_LABELS: dict[str, str] = {
    "smoke_or_artifact_check": "冒烟/产物检查",
    "real_training_experiment": "真实训练实验",
}

TRAINING_EXPERIMENT_CLASSIFICATION_ORDER = tuple(TRAINING_EXPERIMENT_CLASSIFICATION_LABELS)

TRAINING_DATA_SOURCE_LABELS: dict[str, str] = {
    "base": "基础样本",
    "demo_enterprise": "Demo 企业样本",
    "runtime_feedback": "运行反馈",
}

TRAINING_DATA_SOURCE_ORDER = tuple(TRAINING_DATA_SOURCE_LABELS)

MODEL_BACKED_QUESTION_SOURCE_LABELS: dict[str, str] = {
    "candidate_pool": "当前候选池",
    "approved_holdout_dataset": "已批准评测集",
    "none": "未形成",
    "": "未记录",
}

MODEL_BACKED_QUESTION_SOURCE_ORDER = tuple(MODEL_BACKED_QUESTION_SOURCE_LABELS)

EVALUATION_LAYER_LABELS: dict[str, str] = {
    "synthetic_suite": "合成回归集",
    "demo_enterprise_suite": "Demo 企业回归集",
    "real_holdout_eval": "真实留出集评测",
    "demo_holdout_eval": "Demo 留出集评测",
}

EVALUATION_LAYER_ORDER = tuple(EVALUATION_LAYER_LABELS)

EVALUATION_EVIDENCE_TIER_LABELS: dict[str, str] = {
    "internal_regression": "内部回归",
    "enterprise_demo_regression": "Demo 企业回归",
    "external_holdout": "真实留出",
    "demo_holdout": "Demo 留出",
}

EVALUATION_EVIDENCE_TIER_ORDER = tuple(EVALUATION_EVIDENCE_TIER_LABELS)

HOLDOUT_REVIEW_STATUS_LABELS: dict[str, str] = {
    "approved": "已批准",
    "rejected": "已拒绝",
    "pending": "待审核",
}

HOLDOUT_REVIEW_STATUS_ORDER = tuple(HOLDOUT_REVIEW_STATUS_LABELS)

RUNTIME_FEEDBACK_TAG_LABELS: dict[str, str] = {
    "runtime": "运行态",
    "workflow": "工作流体验",
    "visual_override": "图表调整",
    "chart": "图表",
    "insight": "洞察",
    "accepted": "保留结果",
    "revision": "需要修订",
    "handoff": "交接",
    "metric_mismatch": "指标口径不准",
    "dimension_mismatch": "维度选择不准",
    "sql_issue": "SQL 可疑",
    "weak_evidence": "洞察证据不足",
    "chart_preference": "图表偏好",
    "repair_helpful": "修复有帮助",
    "latency": "响应偏慢",
    "needs_followup": "需要追问",
    "result_quality": "结果质量",
    "bootstrap": "Bootstrap 样本",
}

RUNTIME_FEEDBACK_TAG_ORDER = tuple(RUNTIME_FEEDBACK_TAG_LABELS)

TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS = (
    trusted_observability_evidence_type_labels()
)

TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER = tuple(
    TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS
)

TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS = (
    trusted_observability_review_action_labels()
)

TRUSTED_OBSERVABILITY_REVIEW_ACTION_ORDER = tuple(
    f"fill_{key}" for key in TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER
)

TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS = (
    trusted_observability_semantic_evidence_labels()
)

TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER = tuple(
    TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS
)

EVALUATION_STAGE_SUCCESS_LABELS: dict[str, str] = {
    "understanding": "意图理解",
    "planning": "查询规划",
    "compilation": "SQL 编译",
    "repair": "自动修复",
    "execution": "SQL 执行",
    "result_validation": "结果校验",
    "result_end_to_end": "结果端到端",
    "contract_end_to_end": "契约端到端",
    "end_to_end": "整体端到端",
}

EVALUATION_STAGE_SUCCESS_ORDER = tuple(EVALUATION_STAGE_SUCCESS_LABELS)

FIRST_BLOCKING_STAGE_RATE_LABELS: dict[str, str] = {
    "pass": "通过",
    **FAILURE_STAGE_LABELS,
}

FIRST_BLOCKING_STAGE_RATE_ORDER = ("pass", *FAILURE_STAGE_ORDER)

FAILURE_ROOT_CAUSE_LABELS: dict[str, str] = {
    "PASS": "通过",
    "E-evaluation": "评测执行异常",
    "U-understanding": "意图理解失败",
    "U-grounding": "语义定位失败",
    "P-planning": "查询规划失败",
    "C-compilation": "SQL 编译失败",
    "C-contract-drift": "SQL 契约漂移",
    "C-dependency-drift": "依赖契约漂移",
    "C-sql-generation": "SQL 生成失败",
    "S-safety": "SQL 安全拦截",
    "X-execution": "SQL 执行失败",
    "R-repair": "自动修复失败",
    "V-visualization": "可视化失败",
    "I-insight": "洞察生成失败",
    "M-semantic-mismatch": "语义不一致",
    "E-result-mismatch": "结果不一致",
    "unknown": "未知原因",
}

FAILURE_ROOT_CAUSE_ORDER = tuple(FAILURE_ROOT_CAUSE_LABELS)

SLOT_DECISION_SOURCE_LABELS: dict[str, str] = {
    "heuristic_fallback": "规则回退",
    "heuristic": "规则引擎",
    "llm_candidate": "LLM 候选",
    "context_inheritance": "上下文继承",
    "manual_override": "人工覆盖",
    "clarification": "用户澄清",
    "unknown": "未知",
}

SLOT_DECISION_SOURCE_ORDER = tuple(SLOT_DECISION_SOURCE_LABELS)

ARBITRATION_REJECTION_REASON_LABELS: dict[str, str] = {
    "implicit_global_top_one": "隐式全局 Top1",
    "low_confidence": "低置信度",
    "semantic_mismatch": "语义不一致",
    "duplicate_candidate": "候选重复",
    "unsupported_slot": "不支持槽位",
    "unknown": "未知",
}

ARBITRATION_REJECTION_REASON_ORDER = tuple(ARBITRATION_REJECTION_REASON_LABELS)

SQL_JOIN_BUCKET_LABELS: dict[str, str] = {
    "join_0": "无 Join",
    "join_1": "单 Join",
    "join_2_plus": "2+ Join",
}

SQL_JOIN_BUCKET_ORDER = tuple(SQL_JOIN_BUCKET_LABELS)

SQL_OPERATOR_BUCKET_LABELS: dict[str, str] = {
    "simple": "简单查询",
    "multitable": "多表",
    "having": "HAVING",
    "window": "窗口函数",
    "cte": "CTE",
    "subquery": "子查询",
    "having+cte": "HAVING + CTE",
    "multitable+cte": "多表 + CTE",
    "multitable+having": "多表 + HAVING",
    "multitable+window": "多表 + 窗口函数",
    "multitable+subquery": "多表 + 子查询",
}

SQL_OPERATOR_BUCKET_ORDER = tuple(SQL_OPERATOR_BUCKET_LABELS)

SQL_NESTED_BUCKET_LABELS: dict[str, str] = {
    "flat": "扁平查询",
    "wrapper_only": "仅 Wrapper",
    "wrapper_and_post": "Wrapper + 后处理",
    "post_chain_only": "仅后处理链",
}

SQL_NESTED_BUCKET_ORDER = tuple(SQL_NESTED_BUCKET_LABELS)

GROUNDING_EVIDENCE_STATUS_LABELS: dict[str, str] = {
    "grounded": "已定位",
    "missing_grounded_table": "缺少定位表",
    "missing_grounded_field": "缺少定位字段",
    "within_budget": "证据预算内",
    "trimmed": "已裁剪",
}

GROUNDING_EVIDENCE_STATUS_ORDER = tuple(GROUNDING_EVIDENCE_STATUS_LABELS)

REPAIR_FAILURE_FAMILY_LABELS: dict[str, str] = {
    "schema_reference": "Schema 引用",
    "sql_syntax": "SQL 语法",
    "contract_drift": "契约漂移",
    "runtime_binding": "运行绑定",
    "operator_chain": "算子链",
    "empty_result": "空结果",
    "semantic_result": "语义结果",
    "compilation": "SQL 编译",
    "unknown": "未知",
}

REPAIR_FAILURE_FAMILY_ORDER = tuple(REPAIR_FAILURE_FAMILY_LABELS)

REPAIR_CATEGORY_LABELS: dict[str, str] = {
    "missing_column": "缺失字段",
    "missing_table": "缺失表",
    "join_path": "Join 路径",
    "runtime_binding": "运行绑定",
    "operator_chain": "算子链",
    "filter_relaxation": "过滤放宽",
    "sql_syntax": "SQL 语法",
    "empty_result": "空结果",
    "semantic_mismatch": "语义不一致",
    "unknown": "未知",
}

REPAIR_CATEGORY_ORDER = tuple(REPAIR_CATEGORY_LABELS)

REPAIR_LAYER_LABELS: dict[str, str] = {
    "semantic_fix": "语义层修复",
    "compiler_fix": "编译器修复",
    "runtime_fix": "运行态修复",
    "user_input": "用户补充",
    "no_fix": "未修复",
    "unknown": "未知",
}

REPAIR_LAYER_ORDER = tuple(REPAIR_LAYER_LABELS)


def _positive_int(value: Any) -> int:
    try:
        count = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return max(count, 0)


def _distribution_entries(
    distribution: dict[str, int],
    *,
    order: tuple[str, ...],
) -> list[tuple[str, int]]:
    entries = [
        (str(key), _positive_int(value))
        for key, value in distribution.items()
        if _positive_int(value) > 0
    ]

    def sort_key(item: tuple[str, int]) -> tuple[int, str]:
        key = item[0]
        try:
            return (order.index(key), "")
        except ValueError:
            return (len(order), key)

    return sorted(entries, key=sort_key)


def _rate_distribution_entries(
    distribution: dict[str, float],
    *,
    order: tuple[str, ...],
) -> list[tuple[str, float]]:
    entries: list[tuple[str, float]] = []
    for key, value in distribution.items():
        try:
            rate = float(value)
        except (TypeError, ValueError):
            continue
        entries.append((str(key), rate))

    def sort_key(item: tuple[str, float]) -> tuple[int, str]:
        key = item[0]
        try:
            return (order.index(key), "")
        except ValueError:
            return (len(order), key)

    return sorted(entries, key=sort_key)


def format_labeled_distribution(
    distribution: dict[str, int],
    *,
    labels: dict[str, str],
    order: tuple[str, ...],
    empty_text: str = "无",
) -> str:
    entries = _distribution_entries(distribution, order=order)
    if not entries:
        return empty_text
    return " · ".join(f"{labels.get(key, key)}: {count}" for key, count in entries)


def format_labeled_rate_distribution(
    distribution: dict[str, float],
    *,
    labels: dict[str, str],
    order: tuple[str, ...],
    empty_text: str = "无",
) -> str:
    entries = _rate_distribution_entries(distribution, order=order)
    if not entries:
        return empty_text
    return " · ".join(f"{labels.get(key, key)}: {rate:.4f}" for key, rate in entries)


def format_plain_distribution(
    distribution: dict[str, int],
    *,
    empty_text: str = "无",
) -> str:
    return format_labeled_distribution(
        distribution,
        labels={},
        order=(),
        empty_text=empty_text,
    )


def format_failure_stage_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=FAILURE_STAGE_LABELS,
        order=FAILURE_STAGE_ORDER,
    )


def format_runtime_feedback_type_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=RUNTIME_FEEDBACK_TYPE_LABELS,
        order=RUNTIME_FEEDBACK_TYPE_ORDER,
    )


def format_runtime_feedback_provider_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=RUNTIME_FEEDBACK_PROVIDER_LABELS,
        order=RUNTIME_FEEDBACK_PROVIDER_ORDER,
    )


def format_model_route_threshold_label(threshold_key: str) -> str:
    return MODEL_ROUTE_THRESHOLD_LABELS.get(threshold_key, threshold_key)


def format_model_route_case_label(case_id: str) -> str:
    return MODEL_ROUTE_CASE_LABELS.get(case_id, case_id)


def format_insight_evidence_calibration_case_label(case_id: str) -> str:
    return INSIGHT_EVIDENCE_CALIBRATION_CASE_LABELS.get(case_id, case_id)


def format_insight_evidence_validation_field_label(field_key: str) -> str:
    return INSIGHT_EVIDENCE_VALIDATION_FIELD_LABELS.get(field_key, field_key)


def format_training_experiment_classification_label(classification: str) -> str:
    return TRAINING_EXPERIMENT_CLASSIFICATION_LABELS.get(classification, classification)


def format_training_data_source_label(source_key: str) -> str:
    return TRAINING_DATA_SOURCE_LABELS.get(source_key, source_key)


def format_model_backed_question_source_label(source_key: str) -> str:
    return MODEL_BACKED_QUESTION_SOURCE_LABELS.get(source_key, source_key or "未记录")


def format_evaluation_layer_label(layer_key: str) -> str:
    return EVALUATION_LAYER_LABELS.get(layer_key, layer_key)


def format_evaluation_evidence_tier_label(tier_key: str) -> str:
    return EVALUATION_EVIDENCE_TIER_LABELS.get(tier_key, tier_key)


def format_boolean_label(
    value: Any,
    *,
    true_label: str = "是",
    false_label: str = "否",
    none_label: str = "未知",
) -> str:
    if isinstance(value, bool):
        return true_label if value else false_label
    if value is None:
        return none_label
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "yes"}:
            return true_label
        if normalized in {"false", "no"}:
            return false_label
        if not normalized:
            return none_label
    return str(value)


def format_holdout_review_status_label(status: str) -> str:
    return HOLDOUT_REVIEW_STATUS_LABELS.get(status, status)


def format_runtime_feedback_tag_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=RUNTIME_FEEDBACK_TAG_LABELS,
        order=RUNTIME_FEEDBACK_TAG_ORDER,
    )


def format_trusted_observability_evidence_distribution(
    distribution: dict[str, int],
) -> str:
    return format_labeled_distribution(
        distribution,
        labels=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
        order=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER,
    )


def format_trusted_observability_review_action_distribution(
    distribution: dict[str, int],
) -> str:
    return format_labeled_distribution(
        distribution,
        labels=TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS,
        order=TRUSTED_OBSERVABILITY_REVIEW_ACTION_ORDER,
    )


def format_trusted_observability_semantic_evidence_distribution(
    distribution: dict[str, int],
) -> str:
    return format_labeled_distribution(
        distribution,
        labels=TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS,
        order=TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER,
    )


def format_evaluation_stage_success_funnel(distribution: dict[str, float]) -> str:
    return format_labeled_rate_distribution(
        distribution,
        labels=EVALUATION_STAGE_SUCCESS_LABELS,
        order=EVALUATION_STAGE_SUCCESS_ORDER,
    )


def format_first_blocking_stage_rate_distribution(distribution: dict[str, float]) -> str:
    return format_labeled_rate_distribution(
        distribution,
        labels=FIRST_BLOCKING_STAGE_RATE_LABELS,
        order=FIRST_BLOCKING_STAGE_RATE_ORDER,
    )


def format_failure_root_cause_rate_distribution(distribution: dict[str, float]) -> str:
    return format_labeled_rate_distribution(
        distribution,
        labels=FAILURE_ROOT_CAUSE_LABELS,
        order=FAILURE_ROOT_CAUSE_ORDER,
    )


def format_result_quality_warning_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=RESULT_QUALITY_WARNING_LABELS,
        order=tuple(RESULT_QUALITY_WARNING_LABELS),
    )


def format_sql_join_bucket_rate_distribution(distribution: dict[str, float]) -> str:
    return format_labeled_rate_distribution(
        distribution,
        labels=SQL_JOIN_BUCKET_LABELS,
        order=SQL_JOIN_BUCKET_ORDER,
    )


def format_sql_operator_bucket_rate_distribution(distribution: dict[str, float]) -> str:
    return format_labeled_rate_distribution(
        distribution,
        labels=SQL_OPERATOR_BUCKET_LABELS,
        order=SQL_OPERATOR_BUCKET_ORDER,
    )


def format_sql_nested_bucket_rate_distribution(distribution: dict[str, float]) -> str:
    return format_labeled_rate_distribution(
        distribution,
        labels=SQL_NESTED_BUCKET_LABELS,
        order=SQL_NESTED_BUCKET_ORDER,
    )


def format_slot_decision_source_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=SLOT_DECISION_SOURCE_LABELS,
        order=SLOT_DECISION_SOURCE_ORDER,
    )


def format_arbitration_rejection_reason_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=ARBITRATION_REJECTION_REASON_LABELS,
        order=ARBITRATION_REJECTION_REASON_ORDER,
    )


def format_grounding_evidence_status_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=GROUNDING_EVIDENCE_STATUS_LABELS,
        order=GROUNDING_EVIDENCE_STATUS_ORDER,
    )


def format_repair_failure_family_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=REPAIR_FAILURE_FAMILY_LABELS,
        order=REPAIR_FAILURE_FAMILY_ORDER,
    )


def format_repair_category_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=REPAIR_CATEGORY_LABELS,
        order=REPAIR_CATEGORY_ORDER,
    )


def format_repair_layer_distribution(distribution: dict[str, int]) -> str:
    return format_labeled_distribution(
        distribution,
        labels=REPAIR_LAYER_LABELS,
        order=REPAIR_LAYER_ORDER,
    )
