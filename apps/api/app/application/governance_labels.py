from __future__ import annotations

from typing import Any

FULL_VERIFY_STEP_LABELS: dict[str, str] = {
    "backend_unit_tests": "后端单测",
    "schema_sync": "前后端 Schema 同步",
    "export_ir_schema": "IR Schema 导出",
    "validate_ir_datasets": "IR 数据集校验",
    "evaluation_smoke_suite": "SME 冒烟评测",
    "demo_enterprise_evaluation_suite": "Demo Enterprise 评测",
    "frontend_api_type_contract_check": "前端 API 类型契约检查",
    "frontend_lint": "前端静态检查",
    "frontend_unit_tests": "前端单测",
    "frontend_build": "前端生产构建",
    "docker_validate": "容器联调验收",
    "report_artifact_hygiene": "报告产物卫生检查",
    "governance_secret_hygiene": "治理密钥泄漏检查",
    "governance_human_report_key_hygiene": "治理人读报告 raw key 检查",
    "governance_artifact_noise_hygiene": "治理产物噪音文案检查",
    "governance_artifact_reference_hygiene": "治理产物引用检查",
    "openapi_response_content_hygiene": "OpenAPI 响应内容契约检查",
    "artifact_location_hygiene": "产物目录位置检查",
    "python_bytecode_artifact_hygiene": "Python 字节码产物检查",
    "runtime_feedback_export_refresh": "运行反馈资产刷新",
    "runtime_feedback_gap_trace_freshness": "运行反馈缺口报告 Trace 新鲜度检查",
    "holdout_gap_blocked_flag_consistency": "留出集缺口阻断标记一致性检查",
    "release_recommended_action_command_hygiene": "发布建议命令可执行性检查",
    "final_training_ops_refresh": "最终训练运营刷新",
    "post_release_runtime_feedback_gap_trace_freshness": "发布后运行反馈缺口报告 Trace 新鲜度检查",
    "post_release_holdout_gap_blocked_flag_consistency": "发布后留出集缺口阻断标记一致性检查",
    "post_release_report_artifact_hygiene": "发布后报告产物卫生检查",
    "post_release_artifact_location_hygiene": "发布后产物目录位置检查",
    "post_release_python_bytecode_artifact_hygiene": "发布后 Python 字节码产物检查",
    "post_release_governance_secret_hygiene": "发布后治理密钥泄漏检查",
    "post_release_governance_human_report_key_hygiene": "发布后治理人读报告 raw key 检查",
    "post_release_governance_artifact_noise_hygiene": "发布后治理产物噪音文案检查",
    "post_release_governance_artifact_reference_hygiene": "发布后治理引用检查",
    "post_release_openapi_response_content_hygiene": "发布后 OpenAPI 响应内容契约检查",
}

TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS: dict[str, str] = {
    "trace_events": "Trace 事件",
    "semantic_context": "语义上下文",
    "sql_generation_provenance": "SQL 生成证据",
    "safety_decisions": "安全决策",
    "repair_attempts": "修复尝试",
}

TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS: dict[str, str] = {
    "fill_trace_events": "补齐 Trace 事件",
    "fill_semantic_context": "补齐语义上下文",
    "fill_sql_generation_provenance": "补齐 SQL 生成证据",
    "fill_safety_decisions": "补齐安全决策",
    "fill_repair_attempts": "补齐修复尝试",
}

TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS: dict[str, str] = {
    "semantic_matched_metric_count": "命中指标",
    "semantic_matched_dimension_count": "命中维度",
    "semantic_matched_term_count": "业务术语",
    "semantic_time_rule_count": "时间规则",
    "semantic_sensitive_field_count": "敏感字段",
    "semantic_role_policy_count": "权限策略",
    "semantic_schema_warning_count": "Schema 告警",
}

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

GOVERNANCE_STAGE_LABELS: dict[str, str] = {
    "acceptance_attention": "验收需关注",
    "acceptance_ready": "验收就绪",
    "collecting": "采集中",
    "delivery_ready": "交付就绪",
    "ready_for_preference_tuning": "可进入偏好训练",
    "ready_for_training": "可进入训练",
    "release_quality_review_required": "需复核发布质量",
    "report_freshness_review_required": "需复核报告新鲜度",
    "security_baseline_review_required": "需复核安全基线",
    "snapshot_resync_required": "需重新同步快照",
    "warming_up": "预热中",
}

GOVERNANCE_STATUS_LABELS: dict[str, str] = {
    "attention": "需关注",
    "blocked": "阻断",
    "clear": "已清除",
    "missing": "未记录",
    "ready": "就绪",
    "review": "需复核",
    "unknown": "未知",
}


def full_verify_step_label(step_name: str) -> str:
    return FULL_VERIFY_STEP_LABELS.get(step_name, step_name)


def governance_stage_label(stage: str | None) -> str:
    text = stage.strip() if isinstance(stage, str) else ""
    if not text:
        return "待同步"
    return GOVERNANCE_STAGE_LABELS.get(text, text)


def governance_status_label(status: Any) -> str:
    text = status.strip() if isinstance(status, str) else ""
    if not text:
        return "未知"
    return GOVERNANCE_STATUS_LABELS.get(text, text)


def runtime_feedback_provider_label(provider: Any) -> str:
    text = provider.strip() if isinstance(provider, str) else ""
    if not text:
        return "未记录"
    return RUNTIME_FEEDBACK_PROVIDER_LABELS.get(text, text)


def trusted_observability_evidence_type_labels() -> dict[str, str]:
    return dict(TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS)


def trusted_observability_review_action_labels() -> dict[str, str]:
    return dict(TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS)


def trusted_observability_semantic_evidence_labels() -> dict[str, str]:
    return dict(TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS)
