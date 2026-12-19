"""Build access-control summaries, briefings, handoff payloads, and archives."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy.orm import Session, selectinload

from app.application.access_control import policy as access_policy
from app.application.access_control.dependencies import AccessControlBuilderDependencies
from app.application.datasource.policy import (
    datasource_data_role,
    requires_semantic_governance,
)
from app.core.request_context import RequestContext
from app.models.db import AuditLogModel, DatasourceModel
from app.models.enums import DatasourceStatus, UserRole
from app.models.operation_schemas import (
    AccessControlBriefingRead,
    AccessControlHandoffEvidenceSummaryRead,
    AccessControlHandoffRead,
    AccessControlSummaryRead,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

_ACCESS_CONTROL_ARCHIVE_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
)


def _redact_access_control_archive_secret_text(value: Any) -> str:
    redacted = str(value or "")
    for pattern in _ACCESS_CONTROL_ARCHIVE_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:access_control_archive_secret]", redacted)
    return redacted


def _access_control_archive_text_bytes(text: str) -> bytes:
    return _redact_access_control_archive_secret_text(text).encode("utf-8")


def _access_control_archive_json_bytes(payload: Any) -> str:
    return _redact_access_control_archive_secret_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str)
    )


def _format_access_level_label(value: str) -> str:
    return str(access_policy.ACCESS_LEVEL_LABELS.get(value, value))


def _int_value(value: object) -> int:
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip():
        return int(value)
    return 0


def _build_role_matrix() -> list[dict[str, Any]]:
    matrix: list[dict[str, Any]] = []
    for role in UserRole:
        features: list[dict[str, str]] = []
        workspace_access: dict[str, str] = {}
        for definition in access_policy.ACCESS_FEATURES:
            access_level = definition["roles"].get(role.value)
            if not isinstance(access_level, str) or not access_level:
                continue
            workspace = str(definition["workspace"])
            features.append(
                {
                    "key": str(definition["key"]),
                    "label": str(definition["label"]),
                    "workspace": workspace,
                    "workspace_label": access_policy.WORKSPACE_LABELS.get(workspace, workspace),
                    "access": access_level,
                    "access_label": _format_access_level_label(access_level),
                    "description": str(definition["description"]),
                }
            )
            current_level = workspace_access.get(workspace)
            if (
                current_level is None
                or access_policy.ACCESS_LEVEL_ORDER[access_level]
                > access_policy.ACCESS_LEVEL_ORDER[current_level]
            ):
                workspace_access[workspace] = access_level

        matrix.append(
            {
                "role": role.value,
                "label": access_policy.ROLE_LABELS.get(role.value, role.value),
                "workspace_count": len(workspace_access),
                "feature_count": len(features),
                "workspaces": [
                    {
                        "key": key,
                        "label": access_policy.WORKSPACE_LABELS.get(key, key),
                        "access": value,
                        "access_label": _format_access_level_label(value),
                    }
                    for key, value in sorted(
                        workspace_access.items(),
                        key=lambda item: (access_policy.WORKSPACE_LABELS.get(item[0], item[0]), item[0]),
                    )
                ],
                "features": sorted(
                    features,
                    key=lambda item: (
                        item["workspace_label"],
                        -access_policy.ACCESS_LEVEL_ORDER[item["access"]],
                        item["label"],
                    ),
                ),
            }
        )
    return matrix


def _policy_matches_actor(policy: Any, actor: RequestContext) -> bool:
    role = getattr(policy, "role", None)
    if role != actor.user_role.value:
        return False
    user_ids = list(getattr(policy, "user_ids", []) or [])
    if user_ids and actor.user_id not in user_ids:
        return False
    return True


def _summarize_datasource_policy(
    datasource: DatasourceModel, actor: RequestContext
) -> dict[str, Any]:
    data_role = datasource_data_role(datasource)
    semantic_governance_required = requires_semantic_governance(datasource)
    semantic = SemanticConfig()
    if datasource.semantic_model and isinstance(datasource.semantic_model.config_json, dict):
        semantic = SemanticConfig.model_validate(datasource.semantic_model.config_json)

    dimension_names = {item.name for item in semantic.dimensions}
    invalid_filters: list[dict[str, Any]] = []
    matched_policy_count = 0
    matched_filter_count = 0
    scoped_roles: set[str] = set()
    for role_policy in semantic.role_policies:
        if isinstance(role_policy.role, str) and role_policy.role:
            scoped_roles.add(role_policy.role)
        if _policy_matches_actor(role_policy, actor):
            matched_policy_count += 1
            matched_filter_count += len(role_policy.filters)
        for filter_definition in role_policy.filters:
            if filter_definition.dimension_name not in dimension_names:
                invalid_filters.append(
                    {
                        "role": role_policy.role,
                        "dimension_name": filter_definition.dimension_name,
                        "operator": filter_definition.operator,
                        "value": filter_definition.value,
                    }
                )

    mask_count = sum(1 for item in semantic.sensitive_fields if item.access.lower() == "mask")
    deny_count = sum(1 for item in semantic.sensitive_fields if item.access.lower() == "deny")

    issues: list[dict[str, str]] = []
    if semantic_governance_required and datasource.semantic_model is None:
        issues.append(
            {"severity": "high", "message": "尚未配置语义层，无法落地角色范围和敏感字段治理。"}
        )
    if semantic_governance_required and datasource.semantic_model is not None and not semantic.role_policies:
        issues.append({"severity": "high", "message": "语义层已存在，但还没有配置角色范围策略。"})
    if invalid_filters:
        issues.append(
            {
                "severity": "high",
                "message": f"存在 {len(invalid_filters)} 条角色范围过滤条件引用了不存在的维度。",
            }
        )
    if semantic_governance_required and datasource.semantic_model is not None and not semantic.sensitive_fields:
        issues.append(
            {"severity": "medium", "message": "尚未声明敏感字段规则，脱敏治理仍是空白。"}
        )
    if semantic_governance_required and datasource.semantic_model is not None and not semantic.default_entity_table:
        issues.append(
            {"severity": "medium", "message": "尚未设置默认业务实体，查询主入口仍不明确。"}
        )

    status = "ready"
    if any(item["severity"] == "high" for item in issues):
        status = "attention"
    elif issues:
        status = "review"

    return {
        "datasource_id": datasource.id,
        "datasource_name": datasource.name,
        "status": datasource.status,
        "data_role": data_role,
        "semantic_governance_required": semantic_governance_required,
        "coverage_status": status,
        "semantic_ready": datasource.semantic_model is not None,
        "metric_count": len(semantic.metrics),
        "dimension_count": len(semantic.dimensions),
        "role_policy_count": len(semantic.role_policies),
        "scoped_role_count": len(scoped_roles),
        "filter_count": sum(len(role_policy.filters) for role_policy in semantic.role_policies),
        "business_user_policy_count": sum(
            1
            for role_policy in semantic.role_policies
            if role_policy.role == UserRole.BUSINESS_USER.value
        ),
        "sensitive_field_count": len(semantic.sensitive_fields),
        "masked_sensitive_field_count": mask_count,
        "denied_sensitive_field_count": deny_count,
        "invalid_policy_count": len(invalid_filters),
        "invalid_filters": invalid_filters,
        "default_entity_table": semantic.default_entity_table,
        "matched_policy_count": matched_policy_count,
        "matched_filter_count": matched_filter_count,
        "issues": issues,
    }


def build_access_control_summary(
    dependencies: AccessControlBuilderDependencies,
    db: Session,
    actor: RequestContext,
) -> AccessControlSummaryRead:
    role_matrix = _build_role_matrix()
    # 多租户隔离：必须按 actor.tenant_id 过滤，否则跨租户暴露数据源/审计日志。
    datasources = (
        db.query(DatasourceModel)
        .filter(DatasourceModel.tenant_id == actor.tenant_id)
        .filter(DatasourceModel.status != DatasourceStatus.ARCHIVED.value)
        .options(selectinload(DatasourceModel.semantic_model))
        .order_by(DatasourceModel.created_at.asc())
        .all()
    )
    datasource_policies = [
        _summarize_datasource_policy(datasource, actor) for datasource in datasources
    ]
    # 添加 limit 防止审计日志过多导致 OOM；同步限定 tenant_id，
    # 避免审计日志跨租户外泄。
    access_audit_logs = (
        db.query(AuditLogModel)
        .filter(AuditLogModel.tenant_id == actor.tenant_id)
        .filter(AuditLogModel.entity_type.in_(["datasource", "semantic_model"]))
        .order_by(AuditLogModel.created_at.desc())
        .limit(500)  # 最多返回 500 条访问控制相关日志
        .all()
    )
    llm_audit_logs = (
        db.query(AuditLogModel)
        .filter(AuditLogModel.tenant_id == actor.tenant_id)
        .filter(AuditLogModel.entity_type == "query_session")
        .filter(
            AuditLogModel.action.in_(
                ["query_session.llm_understanding", "query_session.llm_insight"]
            )
        )
        .order_by(AuditLogModel.created_at.desc())
        .limit(200)
        .all()
    )
    llm_data_policy = dependencies.llm_data_policy_service.build_access_summary(llm_audit_logs)
    llm_policy_summary = (
        llm_data_policy.get("summary", {})
        if isinstance(llm_data_policy.get("summary"), dict)
        else {}
    )
    security_baseline = dependencies.security_baseline_service.build(
        datasources=datasources,
        access_audit_log_count=len(access_audit_logs),
        llm_policy_summary=llm_policy_summary,
    )
    security_summary = (
        security_baseline.get("summary", {})
        if isinstance(security_baseline.get("summary"), dict)
        else {}
    )

    actor_matrix = next(
        (item for item in role_matrix if item["role"] == actor.user_role.value), None
    ) or {
        "features": [],
        "workspaces": [],
        "feature_count": 0,
        "workspace_count": 0,
    }
    actor_scoped_datasources = sum(
        1 for item in datasource_policies if int(item["matched_policy_count"]) > 0
    )
    actor_scoped_filters = sum(int(item["matched_filter_count"]) for item in datasource_policies)

    overview = {
        "datasource_count": len(datasource_policies),
        "active_datasource_count": sum(
            1 for item in datasource_policies if item["status"] == "active"
        ),
        "semantic_ready_count": sum(1 for item in datasource_policies if item["semantic_ready"]),
        "semantic_governance_required_count": sum(
            1 for item in datasource_policies if item["semantic_governance_required"]
        ),
        "source_datasource_count": sum(
            1 for item in datasource_policies if not item["semantic_governance_required"]
        ),
        "datasource_without_semantic_count": sum(
            1
            for item in datasource_policies
            if item["semantic_governance_required"] and not item["semantic_ready"]
        ),
        "datasource_without_role_policy_count": sum(
            1
            for item in datasource_policies
            if item["semantic_governance_required"]
            and item["semantic_ready"]
            and int(item["role_policy_count"]) == 0
        ),
        "datasource_without_sensitive_policy_count": sum(
            1
            for item in datasource_policies
            if item["semantic_governance_required"]
            and item["semantic_ready"]
            and int(item["sensitive_field_count"]) == 0
        ),
        "policy_count": sum(int(item["role_policy_count"]) for item in datasource_policies),
        "scoped_role_count": sum(int(item["scoped_role_count"]) for item in datasource_policies),
        "filter_count": sum(int(item["filter_count"]) for item in datasource_policies),
        "business_user_policy_count": sum(
            int(item["business_user_policy_count"]) for item in datasource_policies
        ),
        "sensitive_field_count": sum(
            int(item["sensitive_field_count"]) for item in datasource_policies
        ),
        "masked_sensitive_field_count": sum(
            int(item["masked_sensitive_field_count"]) for item in datasource_policies
        ),
        "denied_sensitive_field_count": sum(
            int(item["denied_sensitive_field_count"]) for item in datasource_policies
        ),
        "invalid_policy_count": sum(
            int(item["invalid_policy_count"]) for item in datasource_policies
        ),
        "access_audit_log_count": len(access_audit_logs),
        "last_access_audit_at": access_audit_logs[0].created_at if access_audit_logs else None,
        "llm_policy_audited_event_count": int(
            llm_policy_summary.get("audited_event_count", 0) or 0
        ),
        "llm_policy_compliant_event_count": int(
            llm_policy_summary.get("compliant_event_count", 0) or 0
        ),
        "llm_policy_violation_count": int(llm_policy_summary.get("violation_count", 0) or 0),
        "llm_policy_last_checked_at": llm_policy_summary.get("last_checked_at"),
        "security_baseline_ready": bool(security_summary.get("ready", False)),
        "security_baseline_check_count": int(security_summary.get("check_count", 0) or 0),
        "security_baseline_ready_check_count": int(
            security_summary.get("ready_check_count", 0) or 0
        ),
        "configured_auth_mode": security_summary.get("auth_mode"),
        "auth_mode": actor.auth_mode,
        "client_header_auth_enabled": bool(
            security_summary.get("client_header_auth_enabled", False)
        ),
        "demo_session_available": bool(security_summary.get("demo_session_available", False)),
    }

    current_actor = {
        "user_id": actor.user_id,
        "user_role": actor.user_role.value,
        "tenant_id": actor.tenant_id,
        "auth_mode": actor.auth_mode,
        "role_label": access_policy.ROLE_LABELS.get(actor.user_role.value, actor.user_role.value),
        "workspace_count": int(actor_matrix["workspace_count"]),
        "feature_count": int(actor_matrix["feature_count"]),
        "scoped_datasource_count": actor_scoped_datasources,
        "scoped_filter_count": actor_scoped_filters,
        "workspaces": actor_matrix["workspaces"],
        "session_isolation_note": (
            "业务用户仍只能访问自己的查询会话，即使没有命中显式 role_policy。"
            if actor.user_role == UserRole.BUSINESS_USER
            else "管理员、分析师和审计员可以按角色进入不同治理或运行入口。"
        ),
        "auth_mode_note": (
            "当前身份来自服务端签名演示会话。"
            if actor.auth_mode == "demo_session"
            else "当前身份来自受信代理注入身份头，并经过共享密钥校验。"
            if actor.auth_mode == "trusted_proxy_headers"
            else "当前身份来自客户端直传头，仅适合开发联调。"
            if actor.auth_mode == "trusted_headers"
            else "当前身份来自默认演示回退，建议尽快替换成显式演示会话或受信认证代理。 "
        ).strip(),
    }

    blockers: list[dict[str, str]] = []
    if _int_value(overview.get("active_datasource_count")) == 0:
        blockers.append(
            {
                "key": "no_active_datasource",
                "level": "high",
                "title": "当前没有 active 数据源",
                "description": "权限治理要落地到真实数据范围前，至少需要一套 active 数据源与可用语义层。",
            }
        )
    if _int_value(overview.get("datasource_without_semantic_count")) > 0:
        blockers.append(
            {
                "key": "missing_semantic",
                "level": "high",
                "title": "部分数据源缺少语义层",
                "description": f"当前有 {overview['datasource_without_semantic_count']} 个数据源还没有语义层配置，权限范围与敏感字段治理无法真正生效。",
            }
        )
    if _int_value(overview.get("datasource_without_role_policy_count")) > 0:
        blockers.append(
            {
                "key": "missing_role_policies",
                "level": "high",
                "title": "角色范围策略仍未补齐",
                "description": f"当前有 {overview['datasource_without_role_policy_count']} 个数据源还没有配置角色范围策略，访问范围仍主要依赖默认入口约束。",
            }
        )
    if _int_value(overview.get("invalid_policy_count")) > 0:
        blockers.append(
            {
                "key": "invalid_role_filters",
                "level": "high",
                "title": "存在失效的角色过滤条件",
                "description": f"当前累计发现 {overview['invalid_policy_count']} 条过滤条件引用了不存在维度，继续保留会导致范围治理失真。",
            }
        )
    if _int_value(overview.get("datasource_without_sensitive_policy_count")) > 0:
        blockers.append(
            {
                "key": "missing_sensitive_fields",
                "level": "medium",
                "title": "敏感字段治理仍未覆盖完整",
                "description": f"当前有 {overview['datasource_without_sensitive_policy_count']} 个数据源尚未声明 sensitive_fields，脱敏与拒绝访问策略还不完整。",
            }
        )
    if _int_value(overview.get("llm_policy_violation_count")) > 0:
        blockers.append(
            {
                "key": "llm_policy_violation",
                "level": "high",
                "title": "LLM 出站策略存在告警",
                "description": f"最近审计中发现 {overview['llm_policy_violation_count']} 次可能超出最小外发原则的调用，需要优先复核理解/洞察阶段 payload。",
            }
        )
    if (
        not overview["security_baseline_ready"]
        and _int_value(security_summary.get("attention_check_count")) > 0
    ):
        blockers.append(
            {
                "key": "security_baseline_attention",
                "level": "medium",
                "title": "安全基线仍有待收口项",
                "description": "只读账号、敏感字段、模型最小外发、审计留痕或私有化预案中仍有待复核项，交付前需要逐项确认。",
            }
        )

    next_actions: list[dict[str, str]] = []
    if _int_value(overview.get("datasource_without_semantic_count")) > 0:
        next_actions.append(
            {
                "key": "complete_semantic_model",
                "label": "先补齐语义层基线",
                "target": "semantic",
                "reason": "先让每个要投入主链的数据源都有语义层，后续 role_policies 和敏感字段才有稳定挂点。",
            }
        )
    if (
        _int_value(overview.get("datasource_without_role_policy_count")) > 0
        or _int_value(overview.get("invalid_policy_count")) > 0
    ):
        next_actions.append(
            {
                "key": "repair_role_policies",
                "label": "补 role_policies 并修复失效过滤",
                "target": "semantic",
                "reason": "把角色范围真正写进语义层，而不是只停在前端入口隐藏或会话归属限制上。",
            }
        )
    if _int_value(overview.get("datasource_without_sensitive_policy_count")) > 0:
        next_actions.append(
            {
                "key": "review_sensitive_fields",
                "label": "补齐敏感字段与脱敏规则",
                "target": "semantic",
                "reason": "让审批、结果脱敏和审计说明都能引用统一的敏感字段策略。",
            }
        )
    if _int_value(overview.get("llm_policy_violation_count")) > 0:
        next_actions.append(
            {
                "key": "review_llm_egress_policy",
                "label": "复核 LLM 出站策略告警",
                "target": "audit",
                "reason": "出现策略告警时，应先确认是否引入了行级结果、样本值或未经摘要化的业务明细。",
            }
        )
    elif _int_value(overview.get("llm_policy_audited_event_count")) == 0:
        next_actions.append(
            {
                "key": "exercise_llm_policy_audit",
                "label": "跑一轮主链并生成 LLM 出站审计",
                "target": "workbench",
                "reason": "当前策略已经固化，但还需要至少一次真实理解/洞察链路来留下可复核的出站审计记录。",
            }
        )
    if not overview["security_baseline_ready"]:
        next_actions.append(
            {
                "key": "review_security_baseline",
                "label": "逐项复核安全基线",
                "target": "access-control",
                "reason": "把只读账号、敏感字段、结果行数限制、审计留痕和私有化预案统一收口到交付前检查视图里。",
            }
        )
    next_actions.append(
        {
            "key": "audit_access_governance",
            "label": "去审计中心复核治理痕迹",
            "target": "audit",
            "reason": "角色治理不是只看配置是否存在，还要确认配置变更和运行操作已经留下可复盘痕迹。",
        }
    )
    next_actions.append(
        {
            "key": "verify_main_chain",
            "label": "回查询工作台验证主链",
            "target": "workbench",
            "reason": "权限中心负责定义边界，但真正的结构收口仍要回到查询、审批和结果脱敏链上做验证。",
        }
    )

    return AccessControlSummaryRead(
        exported_at=datetime.now(UTC),
        current_actor=current_actor,
        overview=overview,
        llm_data_policy=llm_data_policy,
        security_baseline=security_baseline,
        role_matrix=role_matrix,
        datasource_policies=datasource_policies,
        blockers=blockers,
        next_actions=next_actions,
    )


def _summary_cache_key(actor: RequestContext) -> str:
    return f"{actor.tenant_id}:{actor.user_role.value}:{actor.user_id}"


def get_cached_access_control_summary(
    dependencies: AccessControlBuilderDependencies,
    db: Session,
    actor: RequestContext,
) -> AccessControlSummaryRead:
    cache_key = _summary_cache_key(actor)
    cached = dependencies.summary_cache.get(cache_key)
    if cached is not None:
        return cast(AccessControlSummaryRead, cached)
    summary = build_access_control_summary(dependencies, db, actor)
    dependencies.summary_cache.set(cache_key, summary)
    return summary


def build_access_control_briefing(summary: AccessControlSummaryRead) -> AccessControlBriefingRead:
    overview = summary.overview
    current_actor = summary.current_actor

    current_stage = "access_control_ready"
    if int(overview.get("active_datasource_count", 0) or 0) == 0:
        current_stage = "datasource_bootstrap_required"
    elif int(overview.get("datasource_without_semantic_count", 0) or 0) > 0:
        current_stage = "semantic_bootstrap_required"
    elif (
        int(overview.get("datasource_without_role_policy_count", 0) or 0) > 0
        or int(overview.get("invalid_policy_count", 0) or 0) > 0
    ):
        current_stage = "policy_hardening_required"
    elif int(overview.get("llm_policy_violation_count", 0) or 0) > 0:
        current_stage = "llm_policy_review_required"
    elif not bool(overview.get("security_baseline_ready", False)):
        current_stage = "security_baseline_review_required"
    elif int(overview.get("datasource_without_sensitive_policy_count", 0) or 0) > 0:
        current_stage = "sensitive_review_required"

    stage_summary = [
        {
            "key": "current_actor",
            "label": "当前角色范围",
            "status": "ready"
            if int(current_actor.get("workspace_count", 0) or 0) > 0
            else "attention",
            "detail": (
                f"当前身份 {current_actor.get('role_label', current_actor.get('user_role', 'unknown'))}，"
                f"可进入 {current_actor.get('workspace_count', 0)} 个工作区，"
                f"命中 {current_actor.get('scoped_datasource_count', 0)} 个数据源的显式 scope，"
                f"总计 {current_actor.get('scoped_filter_count', 0)} 条过滤条件。"
            ),
        },
        {
            "key": "semantic_governance",
            "label": "语义层权限策略",
            "status": (
                "attention"
                if int(overview.get("datasource_without_semantic_count", 0) or 0) > 0
                or int(overview.get("datasource_without_role_policy_count", 0) or 0) > 0
                or int(overview.get("invalid_policy_count", 0) or 0) > 0
                else "ready"
            ),
            "detail": (
                f"当前共有 {overview.get('semantic_ready_count', 0)} 个数据源具备语义层，"
                f"role_policies 共 {overview.get('policy_count', 0)} 条，"
                f"过滤条件共 {overview.get('filter_count', 0)} 条。"
            ),
        },
        {
            "key": "sensitive_fields",
            "label": "敏感字段治理",
            "status": "attention"
            if int(overview.get("datasource_without_sensitive_policy_count", 0) or 0) > 0
            else "ready",
            "detail": (
                f"当前声明敏感字段 {overview.get('sensitive_field_count', 0)} 个，"
                f"其中脱敏 {overview.get('masked_sensitive_field_count', 0)} 个，"
                f"拒绝访问 {overview.get('denied_sensitive_field_count', 0)} 个。"
            ),
        },
        {
            "key": "audit_trace",
            "label": "权限治理留痕",
            "status": "ready"
            if int(overview.get("access_audit_log_count", 0) or 0) > 0
            else "attention",
            "detail": (
                f"当前已记录 {overview.get('access_audit_log_count', 0)} 条数据源/语义层相关审计日志，"
                f"最近更新时间 {overview.get('last_access_audit_at') or '待记录'}。"
            ),
        },
        {
            "key": "llm_egress_policy",
            "label": "LLM 数据最小外发",
            "status": "attention"
            if int(overview.get("llm_policy_violation_count", 0) or 0) > 0
            else "ready",
            "detail": (
                f"当前已审计 {overview.get('llm_policy_audited_event_count', 0)} 次理解/洞察调用，"
                f"策略告警 {overview.get('llm_policy_violation_count', 0)} 次，"
                f"最近检查时间 {overview.get('llm_policy_last_checked_at') or '待生成'}。"
            ),
        },
        {
            "key": "security_baseline",
            "label": "交付前安全基线",
            "status": "attention"
            if not bool(overview.get("security_baseline_ready", False))
            else "ready",
            "detail": (
                f"当前安全基线通过 {overview.get('security_baseline_ready_check_count', 0)} / "
                f"{overview.get('security_baseline_check_count', 0)} 项检查，"
                f"建议在交付前统一复核只读账号、敏感字段、审计留痕和私有化预案。"
            ),
        },
    ]

    metrics = {
        **overview,
        "current_actor_role": current_actor.get("user_role", ""),
        "current_actor_workspace_count": current_actor.get("workspace_count", 0),
        "current_actor_feature_count": current_actor.get("feature_count", 0),
        "current_actor_scoped_datasource_count": current_actor.get("scoped_datasource_count", 0),
        "current_actor_scoped_filter_count": current_actor.get("scoped_filter_count", 0),
    }

    return AccessControlBriefingRead(
        exported_at=summary.exported_at,
        current_stage=current_stage,
        stage_summary=stage_summary,
        blockers=summary.blockers,
        next_actions=summary.next_actions,
        recommended_commands=[],
        metrics=metrics,
    )


def build_access_control_handoff(
    summary: AccessControlSummaryRead,
    briefing: AccessControlBriefingRead,
) -> AccessControlHandoffRead:
    overview = summary.overview
    current_actor = summary.current_actor

    operational_highlights: list[dict[str, str]] = []
    if int(current_actor.get("scoped_datasource_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "current_scope",
                "title": "当前角色已命中显式数据范围",
                "detail": (
                    f"当前身份 {current_actor.get('role_label', current_actor.get('user_role', 'unknown'))} "
                    f"已在 {current_actor.get('scoped_datasource_count', 0)} 个数据源上命中显式 role_policy，"
                    f"共附带 {current_actor.get('scoped_filter_count', 0)} 条过滤条件。"
                ),
                "target": "access-control",
            }
        )
    elif current_actor.get("user_role") == UserRole.BUSINESS_USER.value:
        operational_highlights.append(
            {
                "key": "business_user_scope",
                "title": "业务用户当前主要依赖会话归属隔离",
                "detail": "当前业务用户没有命中显式 role_policy 时，系统仍会限制其只能访问自己的查询会话，但建议继续把数据范围写进语义层。",
                "target": "semantic",
            }
        )
    if int(overview.get("datasource_without_semantic_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "semantic_gap",
                "title": "权限治理仍缺语义层挂点",
                "detail": f"仍有 {overview.get('datasource_without_semantic_count', 0)} 个数据源没有语义层，权限治理还不能完整下沉到业务对象层。",
                "target": "semantic",
            }
        )
    if int(overview.get("datasource_without_role_policy_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "policy_gap",
                "title": "部分数据源还没有角色范围策略",
                "detail": f"仍有 {overview.get('datasource_without_role_policy_count', 0)} 个数据源没有 role_policies，角色边界还没有完全从 UI 入口下沉到语义层。",
                "target": "semantic",
            }
        )
    if int(overview.get("invalid_policy_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "invalid_filters",
                "title": "存在失效的角色过滤条件",
                "detail": f"累计发现 {overview.get('invalid_policy_count', 0)} 条 role_policy 过滤条件引用了不存在维度，需要优先修复避免虚假的“已治理”错觉。",
                "target": "semantic",
            }
        )
    if int(overview.get("datasource_without_sensitive_policy_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "sensitive_gap",
                "title": "敏感字段治理仍未覆盖完整",
                "detail": f"仍有 {overview.get('datasource_without_sensitive_policy_count', 0)} 个数据源没有 sensitive_fields，脱敏与拒绝访问策略还需要补齐。",
                "target": "semantic",
            }
        )
    if int(overview.get("llm_policy_violation_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "llm_policy_alert",
                "title": "LLM 出站最小化策略存在告警",
                "detail": f"最近理解/洞察调用里发现 {overview.get('llm_policy_violation_count', 0)} 次策略告警，需要回审 payload 是否引入了行级数据或采样值。",
                "target": "audit",
            }
        )
    elif int(overview.get("llm_policy_audited_event_count", 0) or 0) > 0:
        operational_highlights.append(
            {
                "key": "llm_policy_ready",
                "title": "LLM 数据外发策略已进入可审计状态",
                "detail": f"当前已审计 {overview.get('llm_policy_audited_event_count', 0)} 次理解/洞察调用，最新快照未发现策略告警。",
                "target": "access-control",
            }
        )
    if not bool(overview.get("security_baseline_ready", False)):
        operational_highlights.append(
            {
                "key": "security_baseline_review",
                "title": "交付前安全基线仍需逐项复核",
                "detail": (
                    f"当前安全基线仅通过 {overview.get('security_baseline_ready_check_count', 0)} / "
                    f"{overview.get('security_baseline_check_count', 0)} 项检查，建议继续复核只读账号、敏感字段和私有化预案。"
                ),
                "target": "access-control",
            }
        )
    if not operational_highlights:
        operational_highlights.append(
            {
                "key": "access_ready",
                "title": "权限中心主结构已经闭合",
                "detail": "角色矩阵、语义层权限策略、敏感字段和导出交接已经形成统一入口，后续可以继续围绕真实业务策略做细化。",
                "target": "access-control",
            }
        )

    export_targets = [
        {
            "key": "share_md",
            "label": "权限治理分享摘要",
            "path": "/api/access-control/export/share.md",
            "filename": "access-control-share-latest.md",
            "description": "适合做权限策略阶段同步、项目汇报和跨角色说明。",
            "recommended_for": "status_sync,handoff",
        },
        {
            "key": "briefing_md",
            "label": "权限治理简报 MD",
            "path": "/api/access-control/export/briefing.md",
            "filename": "access-control-briefing-latest.md",
            "description": "聚焦当前 blocker、下一步动作和治理摘要。",
            "recommended_for": "review,operations",
        },
        {
            "key": "handoff_json",
            "label": "权限治理交接 JSON",
            "path": "/api/access-control/export/handoff",
            "filename": "access-control-handoff-latest.json",
            "description": "结构化权限治理快照，适合自动化处理和长期归档。",
            "recommended_for": "integration,archive",
        },
        {
            "key": "handoff_md",
            "label": "权限治理交接 MD",
            "path": "/api/access-control/export/handoff.md",
            "filename": "access-control-handoff-latest.md",
            "description": "适合治理交接、审计复核和阶段收口。",
            "recommended_for": "handoff,review",
        },
        {
            "key": "archive_manifest",
            "label": "权限治理归档清单",
            "path": "/api/access-control/export/archive-manifest",
            "filename": "access-control-archive-manifest-latest.json",
            "description": "说明归档包里的文件用途和推荐阅读顺序。",
            "recommended_for": "archive,handoff",
        },
        {
            "key": "archive_zip",
            "label": "权限治理归档 ZIP",
            "path": "/api/access-control/export/archive.zip",
            "filename": "access-control-archive-latest.zip",
            "description": "打包 summary、简报、交接单和分享摘要，适合直接交付。",
            "recommended_for": "archive,handoff",
        },
    ]

    evidence_summary = {
        **summary.overview,
        "current_actor_role": current_actor.get("user_role", ""),
        "current_actor_label": current_actor.get("role_label", ""),
        "current_actor_workspace_count": current_actor.get("workspace_count", 0),
        "current_actor_scoped_datasource_count": current_actor.get("scoped_datasource_count", 0),
        "current_actor_scoped_filter_count": current_actor.get("scoped_filter_count", 0),
        "role_matrix_role_count": len(summary.role_matrix),
        "security_baseline_ready": summary.security_baseline.get("summary", {}).get("ready", False)
        if isinstance(summary.security_baseline.get("summary"), dict)
        else False,
    }

    return AccessControlHandoffRead(
        exported_at=summary.exported_at,
        briefing=briefing,
        operational_highlights=operational_highlights,
        export_targets=export_targets,
        evidence_summary=AccessControlHandoffEvidenceSummaryRead.model_validate(
            evidence_summary
        ),
    )


def build_access_control_archive(
    dependencies: AccessControlBuilderDependencies,
    summary: AccessControlSummaryRead,
    briefing: AccessControlBriefingRead,
    handoff: AccessControlHandoffRead,
) -> bytes:
    share_markdown = dependencies.operational_export_service.render_share_markdown(
        "access_control", briefing, handoff
    )
    archive_manifest = dependencies.operational_export_service.build_archive_manifest(
        "access_control", briefing, handoff
    )
    archive_readme = dependencies.operational_export_service.render_archive_readme(archive_manifest)
    archive_buffer = io.BytesIO()
    with zipfile.ZipFile(archive_buffer, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.md", _access_control_archive_text_bytes(archive_readme))
        archive.writestr(
            "access-control-share-latest.md",
            _access_control_archive_text_bytes(share_markdown),
        )
        archive.writestr(
            "access-control-archive-manifest-latest.json",
            _access_control_archive_json_bytes(archive_manifest),
        )
        archive.writestr(
            "access-control-summary-latest.json",
            _access_control_archive_json_bytes(summary.model_dump(mode="json")),
        )
        archive.writestr(
            "access-control-briefing-latest.json",
            _access_control_archive_json_bytes(briefing.model_dump(mode="json")),
        )
        archive.writestr(
            "access-control-briefing-latest.md",
            _access_control_archive_text_bytes(
                dependencies.operational_export_service.render_briefing_markdown(
                    "access_control", briefing
                )
            ),
        )
        archive.writestr(
            "access-control-handoff-latest.json",
            _access_control_archive_json_bytes(handoff.model_dump(mode="json")),
        )
        archive.writestr(
            "access-control-handoff-latest.md",
            _access_control_archive_text_bytes(
                dependencies.operational_export_service.render_handoff_markdown(
                    "access_control", handoff
                )
            ),
        )
    archive_buffer.seek(0)
    return archive_buffer.read()
