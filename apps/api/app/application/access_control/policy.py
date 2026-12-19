from __future__ import annotations

from typing import Any

from app.models.enums import UserRole

ROLE_LABELS: dict[str, str] = {
    UserRole.ADMIN.value: "管理员",
    UserRole.ANALYST.value: "分析师",
    UserRole.AUDITOR.value: "审计员",
    UserRole.BUSINESS_USER.value: "业务用户",
}

WORKSPACE_LABELS: dict[str, str] = {
    "datasource": "数据源",
    "delivery-center": "交付中心",
    "semantic": "语义层",
    "workbench": "查询工作台",
    "task-center": "任务中心",
    "alerts": "主动洞察",
    "audit": "审计中心",
    "local-llm": "模型运行时",
    "runtime-feedback": "运行反馈",
    "training-ops": "训练准备",
    "system-runtime": "系统运行",
    "access-control": "权限中心",
}

ACCESS_LEVEL_LABELS: dict[str, str] = {
    "read": "查看",
    "operate": "操作",
    "write": "管理",
}

ACCESS_LEVEL_ORDER = {"read": 1, "operate": 2, "write": 3}

ACCESS_FEATURES: list[dict[str, Any]] = [
    {
        "key": "delivery_center.observe",
        "label": "查看交付中心总览",
        "workspace": "delivery-center",
        "description": "查看项目验收、交接文档、报告快照和归档导出入口。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
            UserRole.BUSINESS_USER.value: "read",
        },
    },
    {
        "key": "delivery_center.refresh",
        "label": "刷新交付中心快照",
        "workspace": "delivery-center",
        "description": "按当前系统库重导出反馈与训练运营快照，更新交付中心摘要。",
        "roles": {UserRole.ADMIN.value: "operate"},
    },
    {
        "key": "datasource.view",
        "label": "查看数据源清单与同步状态",
        "workspace": "datasource",
        "description": "查看数据源列表、连接状态和 schema 同步时间。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
            UserRole.BUSINESS_USER.value: "read",
        },
    },
    {
        "key": "datasource.manage",
        "label": "新增与维护数据源",
        "workspace": "datasource",
        "description": "创建数据源、修改连接信息并执行初始化动作。",
        "roles": {UserRole.ADMIN.value: "write"},
    },
    {
        "key": "semantic.govern",
        "label": "治理语义层配置",
        "workspace": "semantic",
        "description": "维护指标、维度、敏感字段、下钻规则与 role_policies。",
        "roles": {
            UserRole.ADMIN.value: "write",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "workbench.query",
        "label": "发起与审批查询",
        "workspace": "workbench",
        "description": "在查询工作台发起问题、澄清、审批并继续追问。",
        "roles": {
            UserRole.ADMIN.value: "operate",
            UserRole.ANALYST.value: "operate",
            UserRole.BUSINESS_USER.value: "operate",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "task_center.observe",
        "label": "查看任务中心队列与执行结果",
        "workspace": "task-center",
        "description": "查看后台查询执行、巡检任务、失败记录和队列积压状态。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
            UserRole.BUSINESS_USER.value: "read",
        },
    },
    {
        "key": "alerts.observe",
        "label": "查看告警与巡检结果",
        "workspace": "alerts",
        "description": "查看监控规则输出、告警状态和运行摘要。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "alerts.manage",
        "label": "处理巡检规则与告警",
        "workspace": "alerts",
        "description": "创建规则、手动执行巡检、确认或关闭告警。",
        "roles": {
            UserRole.ADMIN.value: "write",
            UserRole.ANALYST.value: "operate",
        },
    },
    {
        "key": "audit.review",
        "label": "查看审计日志",
        "workspace": "audit",
        "description": "按数据源、实体和角色复核治理和执行痕迹。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "local_llm.observe",
        "label": "查看模型运行配置",
        "workspace": "local-llm",
        "description": "查看当前模型提供方、运行模式、配置状态和连通性验证结果。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "local_llm.switch",
        "label": "切换运行时模型模式",
        "workspace": "local-llm",
        "description": "切换系统支持的模型运行模式并保留配置审计记录。",
        "roles": {UserRole.ADMIN.value: "write"},
    },
    {
        "key": "runtime_feedback.observe",
        "label": "查看运行反馈总览",
        "workspace": "runtime-feedback",
        "description": "查看反馈记录、偏好样本、修订反馈与图表切换信号。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "runtime_feedback.refresh",
        "label": "刷新反馈运营资产",
        "workspace": "runtime-feedback",
        "description": "在线重刷反馈看板、训练候选包与下游训练运营资产。",
        "roles": {UserRole.ADMIN.value: "operate"},
    },
    {
        "key": "training_ops.observe",
        "label": "查看训练准备摘要",
        "workspace": "training-ops",
        "description": "查看就绪状态、合并训练资产、留出集和治理报告汇总。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
        },
    },
    {
        "key": "training_ops.refresh",
        "label": "刷新训练治理资产",
        "workspace": "training-ops",
        "description": "在线或离线刷新训练、治理、留出集和就绪快照。",
        "roles": {UserRole.ADMIN.value: "operate"},
    },
    {
        "key": "system_runtime.observe",
        "label": "查看系统运行总览",
        "workspace": "system-runtime",
        "description": "查看事件总线、调度器、SLA 和主链健康状态。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
            UserRole.BUSINESS_USER.value: "read",
        },
    },
    {
        "key": "access_control.observe",
        "label": "查看权限治理总览",
        "workspace": "access-control",
        "description": "查看角色矩阵、role_policies、敏感字段和治理缺口。",
        "roles": {
            UserRole.ADMIN.value: "read",
            UserRole.ANALYST.value: "read",
            UserRole.AUDITOR.value: "read",
            UserRole.BUSINESS_USER.value: "read",
        },
    },
]
