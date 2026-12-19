from __future__ import annotations

from typing import Any

from app.application.governance_labels import (
    governance_stage_label,
    governance_status_label,
)
from app.application.operations.export_formatters import (
    format_boolean_metric,
    format_elapsed_metric,
    format_named_count_summary,
    format_named_metric,
    format_rate_metric,
)
from app.models.constants import REPAIR_CATEGORY_LABELS, RESULT_QUALITY_WARNING_LABELS
from app.models.operation_schemas import (
    AccessControlBriefingRead,
    AccessControlHandoffRead,
    DeliveryCenterBriefingRead,
    DeliveryCenterHandoffRead,
    RuntimeFeedbackBriefingRead,
    RuntimeFeedbackHandoffRead,
    SystemRuntimeBriefingRead,
    SystemRuntimeHandoffRead,
    TaskCenterBriefingRead,
    TaskCenterHandoffRead,
    TrainingOpsBriefingRead,
    TrainingOpsHandoffRead,
)
from app.query_runtime.failure_attribution import (
    FAILURE_STAGE_LABELS,
    FailureAttributionStage,
    normalize_failure_stage_distribution,
)

SYSTEM_RUNTIME_REPAIR_CATEGORY_LABELS = REPAIR_CATEGORY_LABELS

FAILURE_STAGE_DISPLAY_LABELS: dict[str, str] = {
    stage.value: label for stage, label in FAILURE_STAGE_LABELS.items()
}
FAILURE_STAGE_DISPLAY_ORDER = tuple(stage.value for stage in FailureAttributionStage)

TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS: dict[str, str] = {
    "trace_events": "Trace 事件",
    "semantic_context": "语义上下文",
    "sql_generation_provenance": "SQL 生成证据",
    "safety_decisions": "安全决策",
    "repair_attempts": "修复尝试",
}
TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER = tuple(TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS)

TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS: dict[str, str] = {
    "fill_trace_events": "补齐 Trace 事件",
    "fill_semantic_context": "补齐语义上下文",
    "fill_sql_generation_provenance": "补齐 SQL 生成证据",
    "fill_safety_decisions": "补齐安全决策",
    "fill_repair_attempts": "补齐修复尝试",
}
TRUSTED_OBSERVABILITY_REVIEW_ACTION_ORDER = tuple(TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS)

TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS: dict[str, str] = {
    "semantic_matched_metric_count": "命中指标",
    "semantic_matched_dimension_count": "命中维度",
    "semantic_matched_term_count": "业务术语",
    "semantic_time_rule_count": "时间规则",
    "semantic_sensitive_field_count": "敏感字段",
    "semantic_role_policy_count": "权限策略",
    "semantic_schema_warning_count": "Schema 告警",
}
TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER = tuple(
    TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS
)

RESULT_QUALITY_REVIEW_ACTION_LABELS: dict[str, str] = {
    "result_quality_review": "结果质量复核",
    "mark_for_revision": "标记为修订样本",
}
RESULT_QUALITY_REVIEW_ACTION_ORDER = tuple(RESULT_QUALITY_REVIEW_ACTION_LABELS)

OPERATIONAL_TARGET_LABELS: dict[str, str] = {
    "overview": "总览",
    "workbench": "查询工作台",
    "runtime-feedback": "运行反馈",
    "training-ops": "训练运营",
    "delivery-center": "交付中心",
    "access-control": "权限治理",
    "tasks": "后台任务",
    "system-runtime": "系统运行",
    "audit": "审计中心",
    "semantic": "语义层",
    "local-llm": "本地模型服务",
}

OPERATIONAL_MARKDOWN_FIELD_LABELS: dict[str, str] = {
    "result_quality_feedback_record_count": "结果质量反馈记录",
    "result_quality_needs_review_record_count": "结果质量待复核记录",
    "result_quality_review_action_record_count": "结果质量复核动作记录",
    "result_quality_review_clear": "结果质量复核已清除",
    "result_quality_warning_label_distribution": "结果质量复核标签",
    "result_quality_review_action_distribution": "结果质量复核动作",
    "failed_trace_stage_distribution": "失败阶段分布",
    "trusted_observability_observed_record_count": "可信观测已覆盖记录",
    "trusted_observability_observed_rate": "可信观测覆盖率",
    "trusted_observability_missing_record_count": "可信观测缺失记录",
    "trusted_observability_coverage_clear": "可信观测覆盖已清除",
    "trusted_observability_semantic_evidence_record_count": "可信观测语义证据记录",
    "trusted_observability_evidence_type_distribution": "可信观测证据类型",
    "trusted_observability_missing_evidence_distribution": "可信观测缺失证据",
    "trusted_observability_review_action_distribution": "可信观测审查动作",
    "trusted_observability_semantic_evidence_count_distribution": "可信观测语义证据",
    "runtime_feedback_result_quality_quarantine_clear": "运行反馈结果质量隔离已清除",
    "runtime_feedback_skipped_result_quality_needs_review_count": "运行反馈隔离待复核记录",
    "runtime_feedback_skipped_result_quality_warning_code_distribution": "运行反馈隔离复核信号",
    "runtime_feedback_skipped_result_quality_warning_label_distribution": "运行反馈隔离复核标签",
    "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": "运行反馈隔离失败阶段分布",
    "release_scorecard_runtime_feedback_trusted_observability_missing_record_count": "发布门禁运行反馈可信观测缺失记录",
    "release_scorecard_runtime_feedback_trusted_observability_coverage_clear": "发布门禁运行反馈可信观测已清除",
    "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution": "发布门禁运行反馈可信观测证据类型",
    "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution": "发布门禁运行反馈可信观测缺失证据",
    "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution": "发布门禁运行反馈语义证据",
    "release_scorecard_runtime_feedback_result_quality_status": "发布门禁运行反馈结果质量状态",
    "release_scorecard_runtime_feedback_quarantined_needs_review_count": "发布门禁隔离待复核记录",
    "release_scorecard_runtime_feedback_result_quality_quarantine_clear": "发布门禁结果质量隔离已清除",
    "release_scorecard_runtime_feedback_warning_code_distribution": "发布门禁结果质量复核信号",
    "release_scorecard_runtime_feedback_warning_label_distribution": "发布门禁结果质量复核标签",
    "release_scorecard_runtime_feedback_failed_trace_stage_distribution": "发布门禁结果质量失败阶段分布",
    "latest_training_execution_state_observed": "最近训练执行状态已记录",
    "latest_training_execution_evidence_observed": "最近训练执行证据已确认",
    "latest_training_execution_confirmed": "最近训练执行已确认",
    "release_scorecard_runtime_feedback_model_backed_preflight_ready": "发布门禁运行反馈模型预检通过",
    "release_scorecard_runtime_feedback_model_backed_preflight_backend_mode": "发布门禁运行反馈模型后端",
    "release_scorecard_runtime_feedback_model_backed_preflight_message": "发布门禁运行反馈模型预检说明",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": "发布门禁运行反馈远程 API 配置",
    "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": "发布门禁运行反馈远程 API 连通性",
}


class OperationalMarkdownRenderer:
    def _evidence_summary_dict(self, evidence_summary: Any) -> dict[str, Any]:
        if isinstance(evidence_summary, dict):
            return evidence_summary
        model_dump = getattr(evidence_summary, "model_dump", None)
        if callable(model_dump):
            payload = model_dump(mode="json")
            return payload if isinstance(payload, dict) else {}
        return {}

    def _format_target_label(self, value: Any) -> str:
        text = str(value or "").strip()
        if not text:
            return "总览"
        return OPERATIONAL_TARGET_LABELS.get(text, text)

    def _append_recommended_commands_section(
        self, lines: list[str], recommended_commands: list[dict[str, Any]]
    ) -> None:
        lines.append("## 推荐命令")
        if recommended_commands:
            for item in recommended_commands:
                label = str(item.get("label") or "推荐命令").strip() or "推荐命令"
                command = str(item.get("command") or "").strip()
                reason = str(item.get("reason") or "").strip()
                lines.append(f"- {label}：`{command}`")
                if reason:
                    lines.append(f"  - {reason}")
        else:
            lines.append("- 当前没有推荐命令。")
        lines.append("")

    def render_system_runtime_briefing_markdown(self, briefing: SystemRuntimeBriefingRead) -> str:
        lines = [
            "# InsightSQL 系统运行简报",
            "",
            f"- 导出时间：{briefing.exported_at.isoformat()}",
            f"- 当前阶段：{governance_stage_label(briefing.current_stage)}",
            "",
            "## 阶段摘要",
        ]
        for item in briefing.stage_summary:
            lines.extend(
                [
                    f"### {item.get('label', item.get('key', '阶段'))}",
                    f"- 状态：{self._format_status_label(item.get('status'))}",
                    f"- 说明：{item.get('detail', item.get('value', ''))}",
                    "",
                ]
            )
        if not briefing.stage_summary:
            lines.extend(["- 当前没有额外阶段摘要。", ""])

        lines.append("## 当前阻塞")
        if briefing.blockers:
            for item in briefing.blockers:
                lines.extend(
                    [
                        f"### {item.get('title') or item.get('label') or '阻塞项'}",
                        f"- 等级：{item.get('level', 'info')}",
                        f"- 说明：{item.get('description', item.get('message', ''))}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前没有明显阻塞项。", ""])

        lines.append("## 下一步动作")
        if briefing.next_actions:
            for item in briefing.next_actions:
                lines.append(
                    f"- {item.get('label', item.get('key', 'action'))}：{item.get('reason', item.get('description', ''))}"
                )
        else:
            lines.append("- 当前没有额外下一步动作。")
        lines.append("")

        self._append_recommended_commands_section(lines, briefing.recommended_commands)

        lines.append("## 关键入口")
        for key, value in briefing.endpoints.items():
            lines.append(f"- {key}: {value}")
        if not briefing.endpoints:
            lines.append("- 当前没有额外入口。")
        lines.append("")

        self._append_system_runtime_performance_section(lines, briefing.metrics)

        lines.append("## 核心指标")
        for key, value in briefing.metrics.items():
            if key in self._system_runtime_performance_metric_keys():
                continue
            lines.append(
                f"- {self._format_markdown_key(key)}: "
                f"{self._format_markdown_value(key, value, briefing.metrics)}"
            )
        if not any(
            key not in self._system_runtime_performance_metric_keys() for key in briefing.metrics
        ):
            lines.append("- 当前没有额外核心指标。")
        lines.append("")
        return "\n".join(lines)

    def render_system_runtime_handoff_markdown(self, handoff: SystemRuntimeHandoffRead) -> str:
        lines = [
            "# InsightSQL 系统运行交接单",
            "",
            f"- 导出时间：{handoff.exported_at.isoformat()}",
            f"- 当前阶段：{governance_stage_label(handoff.briefing.current_stage)}",
            "",
            "## 运行高亮",
        ]
        if handoff.operational_highlights:
            for item in handoff.operational_highlights:
                lines.extend(
                    [
                        f"### {item.get('title', item.get('key', 'highlight'))}",
                        f"- 说明：{item.get('detail', '')}",
                        f"- 建议跳转：{self._format_target_label(item.get('target', 'overview'))}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前没有额外运行高亮。", ""])

        lines.append("## 导出目标")
        if handoff.export_targets:
            for item in handoff.export_targets:
                lines.append(f"- {item.get('label', '导出目标')}：{item.get('path', '')}")
        else:
            lines.append("- 当前没有导出目标。")
        lines.append("")

        self._append_system_runtime_performance_section(lines, handoff.briefing.metrics)

        evidence_summary = self._evidence_summary_dict(handoff.evidence_summary)

        lines.append("## 核心摘要")
        for key, value in evidence_summary.items():
            if key in self._system_runtime_performance_metric_keys():
                continue
            lines.append(
                f"- {self._format_markdown_key(key)}: "
                f"{self._format_markdown_value(key, value, evidence_summary)}"
            )
        if not any(
            key not in self._system_runtime_performance_metric_keys()
            for key in evidence_summary
        ):
            lines.append("- 当前没有额外核心摘要。")
        lines.append("")
        return "\n".join(lines)

    def render_training_ops_briefing_markdown(self, briefing: TrainingOpsBriefingRead) -> str:
        return self._render_briefing_markdown(
            title="InsightSQL 训练运营简报",
            exported_at=briefing.exported_at,
            current_stage=briefing.current_stage,
            stage_summary=briefing.stage_summary,
            blockers=briefing.blockers,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            target_sections=[("报告目标", briefing.report_targets, "报告")],
            metrics=briefing.metrics,
        )

    def render_training_ops_handoff_markdown(self, handoff: TrainingOpsHandoffRead) -> str:
        return self._render_handoff_markdown(
            title="InsightSQL 训练运营交接单",
            exported_at=handoff.exported_at,
            current_stage=handoff.briefing.current_stage,
            highlight_heading="运营高亮",
            highlights=handoff.operational_highlights,
            highlight_default_target="training-ops",
            export_targets=handoff.export_targets,
            evidence_summary=handoff.evidence_summary,
        )

    def render_runtime_feedback_briefing_markdown(
        self, briefing: RuntimeFeedbackBriefingRead
    ) -> str:
        return self._render_briefing_markdown(
            title="InsightSQL 运行反馈简报",
            exported_at=briefing.exported_at,
            current_stage=briefing.current_stage,
            stage_summary=briefing.stage_summary,
            blockers=briefing.blockers,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            target_sections=[],
            metrics=briefing.metrics,
        )

    def render_runtime_feedback_handoff_markdown(self, handoff: RuntimeFeedbackHandoffRead) -> str:
        return self._render_handoff_markdown(
            title="InsightSQL 运行反馈交接单",
            exported_at=handoff.exported_at,
            current_stage=handoff.briefing.current_stage,
            highlight_heading="反馈高亮",
            highlights=handoff.operational_highlights,
            highlight_default_target="runtime-feedback",
            export_targets=handoff.export_targets,
            evidence_summary=handoff.evidence_summary,
        )

    def render_access_control_briefing_markdown(self, briefing: AccessControlBriefingRead) -> str:
        return self._render_briefing_markdown(
            title="InsightSQL 权限治理简报",
            exported_at=briefing.exported_at,
            current_stage=briefing.current_stage,
            stage_summary=briefing.stage_summary,
            blockers=briefing.blockers,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            target_sections=[],
            metrics=briefing.metrics,
        )

    def render_access_control_handoff_markdown(self, handoff: AccessControlHandoffRead) -> str:
        return self._render_handoff_markdown(
            title="InsightSQL 权限治理交接单",
            exported_at=handoff.exported_at,
            current_stage=handoff.briefing.current_stage,
            highlight_heading="治理高亮",
            highlights=handoff.operational_highlights,
            highlight_default_target="access-control",
            export_targets=handoff.export_targets,
            evidence_summary=handoff.evidence_summary,
        )

    def render_task_center_briefing_markdown(self, briefing: TaskCenterBriefingRead) -> str:
        return self._render_briefing_markdown(
            title="InsightSQL 后台任务简报",
            exported_at=briefing.exported_at,
            current_stage=briefing.current_stage,
            stage_summary=briefing.stage_summary,
            blockers=briefing.blockers,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            target_sections=[],
            metrics=briefing.metrics,
        )

    def render_task_center_handoff_markdown(self, handoff: TaskCenterHandoffRead) -> str:
        return self._render_handoff_markdown(
            title="InsightSQL 后台任务交接单",
            exported_at=handoff.exported_at,
            current_stage=handoff.briefing.current_stage,
            highlight_heading="任务高亮",
            highlights=handoff.operational_highlights,
            highlight_default_target="tasks",
            export_targets=handoff.export_targets,
            evidence_summary=handoff.evidence_summary,
        )

    def render_delivery_center_briefing_markdown(self, briefing: DeliveryCenterBriefingRead) -> str:
        return self._render_briefing_markdown(
            title="InsightSQL 交付中心简报",
            exported_at=briefing.exported_at,
            current_stage=briefing.current_stage,
            stage_summary=briefing.stage_summary,
            blockers=briefing.blockers,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            target_sections=[
                ("文档目标", briefing.documentation_targets, "文档"),
                ("报告目标", briefing.report_targets, "报告"),
            ],
            metrics=briefing.metrics,
        )

    def render_delivery_center_handoff_markdown(self, handoff: DeliveryCenterHandoffRead) -> str:
        return self._render_handoff_markdown(
            title="InsightSQL 交付中心交接单",
            exported_at=handoff.exported_at,
            current_stage=handoff.briefing.current_stage,
            highlight_heading="交付高亮",
            highlights=handoff.operational_highlights,
            highlight_default_target="delivery-center",
            export_targets=handoff.export_targets,
            evidence_summary=handoff.evidence_summary,
        )

    def render_operational_share_markdown(
        self,
        *,
        title: str,
        exported_at: Any,
        current_stage: str,
        headline: str,
        summary_items: list[tuple[str, Any]],
        landing_paths: list[dict[str, Any]],
        operational_highlights: list[dict[str, Any]],
        next_actions: list[dict[str, Any]],
        recommended_commands: list[dict[str, Any]],
        copy_snippet: str,
        export_targets: list[dict[str, Any]],
    ) -> str:
        exported_at_text = (
            exported_at.isoformat() if hasattr(exported_at, "isoformat") else str(exported_at)
        )
        lines = [
            f"# {title}",
            "",
            f"- 导出时间：{exported_at_text}",
            f"- 当前阶段：{governance_stage_label(current_stage)}",
            "",
            "## 一页摘要",
            f"- 核心说明：{headline}",
        ]
        for label, value in summary_items:
            lines.append(f"- {label}：{value}")
        lines.extend(["", "## 分享落点"])
        if landing_paths:
            for item in landing_paths:
                raw_follow_up = item.get("follow_up")
                follow_up = raw_follow_up if isinstance(raw_follow_up, list) else []
                lines.extend(
                    [
                        f"### {item.get('label', item.get('key', '分享路径'))}",
                        f"- 先看：{item.get('entrypoint', '待记录')}",
                        f"- 再看：{'、'.join(str(value) for value in follow_up if isinstance(value, str) and value) or '无'}",
                        f"- 说明：{item.get('reason', '')}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前还没有可推荐的分享落点。", ""])

        lines.append("## 当前重点")
        if operational_highlights:
            for item in operational_highlights[:4]:
                lines.append(
                    f"- {item.get('title', item.get('key', '高亮'))}：{item.get('detail', '')}"
                )
        else:
            lines.append("- 当前没有额外运营高亮。")
        lines.append("")

        lines.append("## 下一步动作")
        if next_actions:
            for item in next_actions[:4]:
                lines.append(
                    f"- {item.get('label', item.get('key', 'action'))}：{item.get('reason', item.get('description', ''))}"
                )
        else:
            lines.append("- 当前没有额外下一步动作。")
        lines.append("")

        self._append_recommended_commands_section(lines, recommended_commands)

        lines.extend(["## 可复制同步文案", "```text", copy_snippet, "```", "", "## 附件索引"])
        if export_targets:
            for item in export_targets:
                description = str(item.get("description", "") or "")
                filename = str(item.get("filename", "") or "")
                label = str(item.get("label", item.get("key", "导出目标")) or "导出目标")
                if description:
                    lines.append(f"- {label}：{filename}；{description}")
                else:
                    lines.append(f"- {label}：{filename}")
        else:
            lines.append("- 当前没有额外附件索引。")
        lines.append("")
        return "\n".join(lines)

    def _render_briefing_markdown(
        self,
        *,
        title: str,
        exported_at: Any,
        current_stage: str,
        stage_summary: list[dict[str, Any]],
        blockers: list[dict[str, Any]],
        next_actions: list[dict[str, Any]],
        recommended_commands: list[dict[str, Any]],
        target_sections: list[tuple[str, list[dict[str, Any]], str]],
        metrics: dict[str, Any],
    ) -> str:
        lines = [
            f"# {title}",
            "",
            f"- 导出时间：{exported_at.isoformat()}",
            f"- 当前阶段：{governance_stage_label(current_stage)}",
            "",
            "## 阶段摘要",
        ]
        for item in stage_summary:
            lines.extend(
                [
                    f"### {item.get('label', item.get('key', '阶段'))}",
                    f"- 说明：{item.get('detail', item.get('value', ''))}",
                    "",
                ]
            )
        if not stage_summary:
            lines.extend(["- 当前无额外阶段摘要。", ""])

        lines.append("## 当前阻塞")
        if blockers:
            for item in blockers:
                lines.extend(
                    [
                        f"### {item.get('title') or item.get('label') or '阻塞项'}",
                        f"- 等级：{item.get('level', 'info')}",
                        f"- 说明：{item.get('description', item.get('message', ''))}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前没有明显阻塞项。", ""])

        lines.append("## 下一步动作")
        if next_actions:
            for item in next_actions:
                lines.append(
                    f"- {item.get('label', item.get('key', 'action'))}：{item.get('reason', item.get('description', ''))}"
                )
        else:
            lines.append("- 当前没有额外下一步动作。")
        lines.append("")

        self._append_recommended_commands_section(lines, recommended_commands)

        for title_text, targets, default_label in target_sections:
            lines.append(f"## {title_text}")
            if targets:
                for item in targets:
                    lines.append(f"- {item.get('label', default_label)}：{item.get('path', '')}")
            else:
                lines.append(f"- 当前没有{default_label}目标。")
            lines.append("")

        lines.append("## 核心指标")
        for key, value in metrics.items():
            lines.append(
                f"- {self._format_markdown_key(key)}: "
                f"{self._format_markdown_value(key, value, metrics)}"
            )
        if not metrics:
            lines.append("- 当前没有额外核心指标。")
        lines.append("")
        return "\n".join(lines)

    def _render_handoff_markdown(
        self,
        *,
        title: str,
        exported_at: Any,
        current_stage: str,
        highlight_heading: str,
        highlights: list[dict[str, Any]],
        highlight_default_target: str,
        export_targets: list[dict[str, Any]],
        evidence_summary: Any,
    ) -> str:
        evidence_summary = self._evidence_summary_dict(evidence_summary)
        lines = [
            f"# {title}",
            "",
            f"- 导出时间：{exported_at.isoformat()}",
            f"- 当前阶段：{governance_stage_label(current_stage)}",
            "",
            f"## {highlight_heading}",
        ]
        if highlights:
            for item in highlights:
                lines.extend(
                    [
                        f"### {item.get('title', item.get('key', 'highlight'))}",
                        f"- 说明：{item.get('detail', '')}",
                        f"- 建议跳转：{self._format_target_label(item.get('target', highlight_default_target))}",
                        "",
                    ]
                )
        else:
            lines.extend([f"- 当前没有额外{highlight_heading}。", ""])

        lines.append("## 导出目标")
        if export_targets:
            for item in export_targets:
                lines.append(f"- {item.get('label', '导出目标')}：{item.get('path', '')}")
        else:
            lines.append("- 当前没有导出目标。")
        lines.append("")

        lines.append("## 核心摘要")
        for key, value in evidence_summary.items():
            lines.append(
                f"- {self._format_markdown_key(key)}: "
                f"{self._format_markdown_value(key, value, evidence_summary)}"
            )
        if not evidence_summary:
            lines.append("- 当前没有额外核心摘要。")
        lines.append("")
        return "\n".join(lines)

    def _format_status_label(self, value: Any) -> str:
        return governance_status_label(value)

    def _format_markdown_value(
        self,
        key: str,
        value: Any,
        sibling_values: dict[str, Any],
    ) -> Any:
        if isinstance(value, bool):
            return format_boolean_metric(value)
        if key.endswith("_status"):
            return self._format_status_label(value)
        if key.endswith("_warning_code_distribution"):
            label_distribution_key = (
                key.removesuffix("_warning_code_distribution")
                + "_warning_label_distribution"
            )
            label_distribution = sibling_values.get(label_distribution_key)
            if isinstance(label_distribution, dict) and label_distribution:
                return self._format_count_distribution(label_distribution)
            return self._format_count_distribution(
                value,
                labels=RESULT_QUALITY_WARNING_LABELS,
                order=tuple(RESULT_QUALITY_WARNING_LABELS),
                unknown_label="未登记复核信号",
            )
        if key.endswith("_warning_label_distribution"):
            return self._format_count_distribution(value)
        if key.endswith("_failed_trace_stage_distribution") or key == "failed_trace_stage_distribution":
            return self._format_failure_stage_distribution(value)
        if key.endswith("trusted_observability_evidence_type_distribution"):
            return self._format_count_distribution(
                value,
                labels=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
                order=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER,
                unknown_label="未登记观测证据",
            )
        if key.endswith("trusted_observability_missing_evidence_distribution"):
            return self._format_count_distribution(
                value,
                labels=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_LABELS,
                order=TRUSTED_OBSERVABILITY_EVIDENCE_TYPE_ORDER,
                unknown_label="未登记观测证据",
            )
        if key.endswith("trusted_observability_review_action_distribution"):
            return self._format_count_distribution(
                value,
                labels=TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS,
                order=TRUSTED_OBSERVABILITY_REVIEW_ACTION_ORDER,
                unknown_label="未登记审查动作",
            )
        if key.endswith("trusted_observability_semantic_evidence_count_distribution"):
            return self._format_count_distribution(
                value,
                labels=TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_LABELS,
                order=TRUSTED_OBSERVABILITY_SEMANTIC_EVIDENCE_ORDER,
                unknown_label="未登记语义证据",
            )
        if key.endswith("result_quality_review_action_distribution"):
            return self._format_count_distribution(
                value,
                labels=RESULT_QUALITY_REVIEW_ACTION_LABELS,
                order=RESULT_QUALITY_REVIEW_ACTION_ORDER,
                unknown_label="未登记复核动作",
            )
        return value

    def _format_markdown_key(self, key: str) -> str:
        if key in OPERATIONAL_MARKDOWN_FIELD_LABELS:
            return OPERATIONAL_MARKDOWN_FIELD_LABELS[key]
        return key.replace("_", " ")

    def _format_failure_stage_distribution(self, value: Any) -> str:
        return self._format_count_distribution(
            normalize_failure_stage_distribution(value),
            labels=FAILURE_STAGE_DISPLAY_LABELS,
            order=FAILURE_STAGE_DISPLAY_ORDER,
            unknown_label="未知阶段",
        )

    def _format_count_distribution(
        self,
        value: Any,
        *,
        labels: dict[str, str] | None = None,
        order: tuple[str, ...] = (),
        unknown_label: str | None = None,
    ) -> str:
        if not isinstance(value, dict):
            return str(value)
        labels = labels or {}
        totals: dict[str, int] = {}
        positions: dict[str, int] = {}

        def append(raw_key: Any, raw_count: Any) -> None:
            try:
                count = int(raw_count or 0)
            except (TypeError, ValueError):
                return
            if count <= 0:
                return
            raw_text = str(raw_key)
            label = labels.get(raw_text) or unknown_label or raw_text
            if label not in positions:
                positions[label] = len(positions)
            totals[label] = totals.get(label, 0) + count

        seen_keys: set[str] = set()
        for raw_key in order:
            if raw_key in value:
                append(raw_key, value[raw_key])
                seen_keys.add(str(raw_key))
        for raw_key, raw_count in value.items():
            raw_text = str(raw_key)
            if raw_text in seen_keys:
                continue
            append(raw_key, raw_count)

        if not totals:
            return "无"
        return "，".join(
            f"{label}: {totals[label]}"
            for label in sorted(totals, key=lambda item: positions[item])
        )

    def _append_system_runtime_performance_section(
        self, lines: list[str], metrics: dict[str, Any]
    ) -> None:
        lines.extend(
            [
                "## 运行性能",
                f"- 最近会话样本：{metrics.get('recent_timing_sample_count', 0)}",
                f"- 平均 SQL 草案耗时：{format_elapsed_metric(metrics.get('avg_time_to_sql_draft_ms'))}",
                f"- 平均首次结果耗时：{format_elapsed_metric(metrics.get('avg_time_to_first_result_ms'))}",
                f"- 平均完整完成耗时：{format_elapsed_metric(metrics.get('avg_time_to_completion_ms'))}",
                f"- 平均真实执行耗时：{format_elapsed_metric(metrics.get('avg_execution_elapsed_ms'))}",
                f"- SQL 草案 5s 达标率：{format_rate_metric(metrics.get('sql_draft_sla_rate_pct'))}",
                f"- 首次结果 10s 达标率：{format_rate_metric(metrics.get('first_result_sla_rate_pct'))}",
                f"- 完整完成 25s 达标率：{format_rate_metric(metrics.get('completion_sla_rate_pct'))}",
                f"- 修复激活会话：{metrics.get('repair_activation_session_count', 0)}",
                f"- 修复激活率：{format_rate_metric(metrics.get('repair_activation_rate_pct'))}",
                f"- 修复已恢复会话：{metrics.get('repair_recovered_session_count', 0)}",
                f"- 修复恢复率：{format_rate_metric(metrics.get('repair_recovery_rate_pct'))}",
                f"- 修复后待跟进会话：{metrics.get('repair_pending_followup_session_count', 0)}",
                f"- 审批前修复激活会话：{metrics.get('preflight_repair_activation_session_count', 0)}",
                f"- 审批前修复恢复会话：{metrics.get('preflight_repair_recovered_session_count', 0)}",
                f"- 审批前修复恢复率：{format_rate_metric(metrics.get('preflight_repair_recovery_rate_pct'))}",
                f"- 执行期修复激活会话：{metrics.get('runtime_repair_activation_session_count', 0)}",
                f"- 执行期修复恢复会话：{metrics.get('runtime_repair_recovered_session_count', 0)}",
                f"- 执行期修复恢复率：{format_rate_metric(metrics.get('runtime_repair_recovery_rate_pct'))}",
                f"- 审批前预修复会话：{metrics.get('preflight_repair_session_count', 0)}",
                f"- 执行期修复会话：{metrics.get('runtime_repair_session_count', 0)}",
                f"- 修复热点：{format_named_count_summary(metrics.get('repair_category_counts'), SYSTEM_RUNTIME_REPAIR_CATEGORY_LABELS)}",
                f"- 当前首要修复类型：{format_named_metric(metrics.get('top_runtime_repair_category') or metrics.get('top_repair_category'), SYSTEM_RUNTIME_REPAIR_CATEGORY_LABELS)}",
                f"- 事件总线配置：{metrics.get('event_broker_configured_backend', '待记录')}",
                f"- 事件总线当前生效：{metrics.get('event_broker_active_backend', '待记录')}",
                f"- 多实例广播能力：{format_boolean_metric(metrics.get('event_broker_supports_multi_instance'))}",
                f"- Redis 探测状态：{format_boolean_metric(metrics.get('event_broker_redis_checked'))}",
                f"- Redis 当前可用：{format_boolean_metric(metrics.get('event_broker_redis_available'))}",
                f"- 事件总线回退次数：{metrics.get('event_broker_failure_count', 0)}",
                f"- 最近事件总线错误：{metrics.get('event_broker_last_error') or '待记录'}",
                f"- 调度器启用状态：{format_boolean_metric(metrics.get('scheduler_enabled'))}",
                f"- 调度器配置模式：{metrics.get('scheduler_configured_backend', '待记录')}",
                f"- 调度器当前生效：{metrics.get('scheduler_active_backend', '待记录')}",
                f"- 调度器运行中：{format_boolean_metric(metrics.get('scheduler_running'))}",
                f"- APScheduler 可用：{format_boolean_metric(metrics.get('scheduler_apscheduler_available'))}",
                f"- 调度轮询间隔：{metrics.get('scheduler_poll_seconds', '待记录')}s",
                f"- 调度累计 tick：{metrics.get('scheduler_total_tick_count', 0)}",
                f"- 调度累计执行规则：{metrics.get('scheduler_total_dispatch_count', 0)}",
                f"- 调度累计失败：{metrics.get('scheduler_total_failure_count', 0)}",
                f"- 最近调度 tick 耗时：{format_elapsed_metric(metrics.get('scheduler_last_tick_duration_ms'))}",
                f"- 最近调度扫描规则：{metrics.get('scheduler_last_rule_scan_count', 0)}",
                f"- 最近调度执行规则：{metrics.get('scheduler_last_dispatch_rule_count', 0)}",
                f"- 最近调度失败：{metrics.get('scheduler_last_failure_count', 0)}",
                f"- 调度 owner：{metrics.get('scheduler_owner_id') or '待记录'}",
                f"- 最近 tick owner：{metrics.get('scheduler_last_tick_owner_id') or '待记录'}",
                f"- 调度锁跳过次数：{metrics.get('scheduler_lock_skip_count', 0)}",
                "",
            ]
        )

    def _system_runtime_performance_metric_keys(self) -> set[str]:
        return {
            "recent_timing_sample_count",
            "timed_sql_draft_sample_count",
            "timed_first_result_sample_count",
            "timed_completion_sample_count",
            "avg_time_to_sql_draft_ms",
            "avg_time_to_first_result_ms",
            "avg_time_to_completion_ms",
            "avg_execution_elapsed_ms",
            "sql_draft_sla_rate_pct",
            "first_result_sla_rate_pct",
            "completion_sla_rate_pct",
            "repair_activation_session_count",
            "repair_activation_rate_pct",
            "repair_recovered_session_count",
            "repair_recovery_rate_pct",
            "repair_pending_followup_session_count",
            "preflight_repair_activation_session_count",
            "preflight_repair_recovered_session_count",
            "preflight_repair_recovery_rate_pct",
            "runtime_repair_activation_session_count",
            "runtime_repair_recovered_session_count",
            "runtime_repair_recovery_rate_pct",
            "preflight_repair_session_count",
            "runtime_repair_session_count",
            "failed_session_count",
            "approval_pending_session_count",
            "approval_review_required_session_count",
            "approval_high_risk_session_count",
            "approval_high_scan_session_count",
            "approval_sensitive_session_count",
            "approval_runtime_binding_session_count",
            "approval_join_path_risk_session_count",
            "slow_completion_session_count",
            "long_approval_wait_session_count",
            "repair_category_counts",
            "preflight_repair_category_counts",
            "runtime_repair_category_counts",
            "top_repair_category",
            "top_runtime_repair_category",
            "event_broker_configured_backend",
            "event_broker_active_backend",
            "event_broker_status_reason",
            "event_broker_supports_multi_instance",
            "event_broker_redis_checked",
            "event_broker_redis_available",
            "event_broker_failure_count",
            "event_broker_last_error",
            "scheduler_enabled",
            "scheduler_configured_backend",
            "scheduler_active_backend",
            "scheduler_running",
            "scheduler_apscheduler_available",
            "scheduler_apscheduler_running",
            "scheduler_thread_alive",
            "scheduler_poll_seconds",
            "scheduler_total_tick_count",
            "scheduler_total_dispatch_count",
            "scheduler_total_failure_count",
            "scheduler_last_tick_started_at",
            "scheduler_last_tick_finished_at",
            "scheduler_last_tick_duration_ms",
            "scheduler_last_rule_scan_count",
            "scheduler_last_dispatch_rule_count",
            "scheduler_last_failure_count",
            "scheduler_last_failed_rule_id",
            "scheduler_owner_id",
            "scheduler_last_tick_owner_id",
            "scheduler_lock_skip_count",
            "scheduler_status_reason",
            "scheduler_last_error",
            "scheduler_last_error_at",
        }
