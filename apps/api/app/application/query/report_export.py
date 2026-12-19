from __future__ import annotations

import json
import re
from collections.abc import Iterable
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any, cast
from zipfile import ZIP_DEFLATED, ZipFile

try:
    from jinja2 import Environment, FileSystemLoader, select_autoescape

    _JINJA2_AVAILABLE = True
except ImportError:
    _JINJA2_AVAILABLE = False

_TEMPLATE_DIR = Path(__file__).resolve().parents[2] / "templates"

_QUERY_ARCHIVE_SECRET_PATTERNS = (
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{10,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
)


def _redact_query_archive_secret_text(value: Any) -> str:
    redacted = "" if value is None else str(value)
    for pattern in _QUERY_ARCHIVE_SECRET_PATTERNS:
        redacted = pattern.sub("[redacted:query_archive_secret]", redacted)
    return redacted


def _redact_query_archive_secrets(value: Any) -> Any:
    if isinstance(value, str):
        return _redact_query_archive_secret_text(value)
    if isinstance(value, list):
        return [_redact_query_archive_secrets(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_query_archive_secrets(item) for item in value)
    if isinstance(value, dict):
        return {key: _redact_query_archive_secrets(item) for key, item in value.items()}
    return value


def _query_archive_text_bytes(value: str) -> str:
    return _redact_query_archive_secret_text(value)


def _query_archive_json_bytes(value: Any) -> str:
    value = _redact_query_archive_secrets(value)
    return json.dumps(value, ensure_ascii=False, indent=2)

from app.application.governance_labels import (  # noqa: E402
    governance_stage_label,
    governance_status_label,
    trusted_observability_evidence_type_labels,
)
from app.models.constants import (  # noqa: E402
    REPAIR_CATEGORY_LABELS,
    RESULT_QUALITY_WARNING_LABELS,
)
from app.models.query_contracts import (  # noqa: E402
    SqlDraft,
)
from app.models.query_session_schemas import (  # noqa: E402
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
)
from app.models.result_schemas import (  # noqa: E402
    ChartSpec,
    ExecutionDataset,
    ExecutionResult,
    InsightItem,
    InsightReport,
)

SESSION_PERFORMANCE_METRIC_KEYS = {
    "end_to_end_elapsed_ms",
    "time_to_understanding_ms",
    "time_to_sql_draft_ms",
    "time_to_first_result_ms",
    "time_to_completion_ms",
    "approval_wait_ms",
    "execution_elapsed_ms",
    "within_target_sql_draft",
    "within_target_first_result",
    "within_target_completion",
}

SESSION_DIAGNOSTIC_METRIC_KEYS = {
    "repair_attempt_count",
    "preflight_repair_attempt_count",
    "runtime_repair_attempt_count",
    "repair_category_counts",
    "top_repair_category",
    "top_repair_category_label",
    "latest_repair_status",
    "latest_repair_trigger",
    "latest_repair_categories",
    "latest_repair_category_labels",
    "failure_error_type",
    "failure_message",
    "dominant_latency_stage",
    "dominant_latency_stage_label",
    "dominant_latency_ms",
    "approval_review_required",
    "approval_attention_level",
    "approval_attention_level_label",
    "approval_step_count",
    "approval_target_table_count",
    "approval_high_risk_step_count",
    "approval_high_scan_step_count",
    "approval_sensitive_step_count",
    "approval_sensitive_field_count",
    "approval_runtime_binding_step_count",
    "approval_runtime_binding_count",
    "approval_join_path_risk_step_count",
    "approval_cross_table_metric_step_count",
}

SESSION_REPAIR_CATEGORY_LABELS = REPAIR_CATEGORY_LABELS
TRUSTED_OBSERVABILITY_SUMMARY_KEYS = {
    "trusted_observability_summary",
    "trusted_observability_evidence_type_distribution",
    "trusted_observability_missing_evidence_distribution",
}
TRUSTED_OBSERVABILITY_EVIDENCE_LABELS = trusted_observability_evidence_type_labels()


def _repair_attempt_payload(attempt: Any) -> dict[str, Any]:
    if isinstance(attempt, dict):
        return dict(attempt)
    model_dump = getattr(attempt, "model_dump", None)
    if callable(model_dump):
        payload = model_dump(mode="json")
        return payload if isinstance(payload, dict) else {}
    return {}


class ReportExportService:
    def redact_session_export_text(self, value: Any) -> str:
        return _redact_query_archive_secret_text(value)

    def redact_session_export_payload(self, value: Any) -> Any:
        return _redact_query_archive_secrets(value)

    def render_session_export_json(
        self,
        value: Any,
        *,
        indent: int | None = None,
        compact: bool = False,
    ) -> str:
        kwargs: dict[str, Any] = {"ensure_ascii": False}
        if indent is not None:
            kwargs["indent"] = indent
        if compact:
            kwargs["separators"] = (",", ":")
        return json.dumps(self.redact_session_export_payload(value), **kwargs)

    def render_session_briefing_markdown(self, briefing: QuerySessionBriefingRead) -> str:
        lines = [
            f"# InsightSQL 查询会话简报 - {briefing.session_id}",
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
                    f"- 状态：{governance_status_label(item.get('status'))}",
                    f"- 说明：{item.get('detail', '')}",
                    "",
                ]
            )

        lines.append("## 当前阻塞")
        if briefing.blockers:
            for item in briefing.blockers:
                lines.extend(
                    [
                        f"### {item.get('title') or item.get('label') or '阻塞项'}",
                        f"- 等级：{item.get('level', 'info')}",
                        f"- 说明：{item.get('description', '')}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前没有额外阻塞项。", ""])

        self._append_session_performance_section(lines, briefing.metrics)
        self._append_session_diagnostic_section(lines, briefing.metrics)

        lines.append("## 下一步动作")
        for item in briefing.next_actions:
            lines.extend(
                [
                    f"- {item.get('label', item.get('key', 'action'))}：{item.get('reason', '')}",
                ]
            )
        lines.append("")

        lines.append("## 推荐追问")
        if briefing.recommended_follow_ups:
            lines.extend([f"- {item}" for item in briefing.recommended_follow_ups])
        else:
            lines.append("- 当前没有可导出的推荐追问。")
        lines.append("")

        memory_summary = briefing.memory_summary or {}
        if memory_summary:
            lines.append("## 会话结构化记忆")
            lines.extend(
                [
                    f"- 租户：{memory_summary.get('tenant_id', 'default')}",
                    f"- 业务对象：{memory_summary.get('business_object') or '未识别'}",
                    f"- 指标：{', '.join(str(item) for item in memory_summary.get('metrics', []) or []) or '未识别'}",
                    f"- 维度：{', '.join(str(item) for item in memory_summary.get('dimensions', []) or []) or '未识别'}",
                    f"- 数据集/图表：{memory_summary.get('dataset_count', 0)} / {memory_summary.get('chart_count', 0)}",
                ]
            )
            next_step_hints = memory_summary.get("next_step_hints", [])
            if isinstance(next_step_hints, list) and next_step_hints:
                lines.append("- 下一步提示：")
                lines.extend(
                    f"  - {item.get('label', item.get('key', 'hint'))}：{item.get('reason', '')}"
                    for item in next_step_hints
                    if isinstance(item, dict)
                )
            lines.append("")

        lines.append("## 指标概览")
        for key, value in briefing.metrics.items():
            if key in SESSION_PERFORMANCE_METRIC_KEYS or key in SESSION_DIAGNOSTIC_METRIC_KEYS:
                continue
            lines.append(f"- {key}: {value}")
        if not any(
            key not in SESSION_PERFORMANCE_METRIC_KEYS and key not in SESSION_DIAGNOSTIC_METRIC_KEYS
            for key in briefing.metrics
        ):
            lines.append("- 当前没有额外非性能指标。")
        lines.append("")
        return self.redact_session_export_text("\n".join(lines))

    def render_session_handoff_markdown(self, handoff: QuerySessionHandoffRead) -> str:
        lines = [
            f"# InsightSQL 查询会话交接单 - {handoff.session_id}",
            "",
            f"- 导出时间：{handoff.exported_at.isoformat()}",
            f"- 当前阶段：{governance_stage_label(handoff.briefing.current_stage)}",
            "",
            "## 会话摘要",
        ]
        for key, value in handoff.evidence_summary.items():
            if key in SESSION_PERFORMANCE_METRIC_KEYS or key in TRUSTED_OBSERVABILITY_SUMMARY_KEYS:
                continue
            lines.append(f"- {key}: {value}")
        if not any(
            key not in SESSION_PERFORMANCE_METRIC_KEYS
            and key not in TRUSTED_OBSERVABILITY_SUMMARY_KEYS
            for key in handoff.evidence_summary
        ):
            lines.append("- 当前没有额外会话摘要。")
        lines.append("")

        self._append_session_performance_section(lines, handoff.briefing.metrics)
        self._append_session_diagnostic_section(lines, handoff.briefing.metrics)
        self._append_trusted_observability_section(lines, handoff.evidence_summary)

        lines.append("## 运营高亮")
        if handoff.operational_highlights:
            for item in handoff.operational_highlights:
                lines.extend(
                    [
                        f"### {item.get('title', item.get('key', 'highlight'))}",
                        f"- 说明：{item.get('detail', '')}",
                        f"- 建议跳转：{item.get('target', 'overview')}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前没有额外运营高亮。", ""])

        lines.append("## 反馈亮点")
        if handoff.feedback_highlights:
            for item in handoff.feedback_highlights:
                lines.extend(
                    [
                        f"### {item.get('feedback_type', 'feedback')}",
                        f"- helpful: {item.get('helpful', False)}",
                        f"- rating: {item.get('rating', '')}",
                        f"- comment: {item.get('comment', '')}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前没有已沉淀的反馈亮点。", ""])

        lines.append("## 建议导出目标")
        for item in handoff.export_targets:
            lines.extend(
                [
                    f"- {item.get('label', item.get('key', 'export'))}：{item.get('filename', '')}",
                ]
            )
        lines.append("")

        lines.append("## 下一步动作")
        if handoff.briefing.next_actions:
            for item in handoff.briefing.next_actions:
                lines.append(f"- {item.get('label', 'action')}：{item.get('reason', '')}")
        else:
            lines.append("- 当前没有额外下一步动作。")
        lines.append("")
        return self.redact_session_export_text("\n".join(lines))

    def render_session_share_markdown(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> str:
        insight_summary = str(
            handoff.evidence_summary.get("insight_summary")
            or session.understanding_summary
            or "当前暂无稳定洞察摘要，可优先查看 HTML/PDF 报告。"
        )
        share_paths = self._build_session_share_landing_paths(handoff)
        share_snippet = self._build_session_share_snippet(session, briefing, handoff)
        lines = [
            f"# InsightSQL 查询会话分享摘要 - {session.id}",
            "",
            f"- 导出时间：{handoff.exported_at.isoformat()}",
            f"- 当前阶段：{governance_stage_label(briefing.current_stage)}",
            f"- 原始问题：{session.raw_question}",
            "",
            "## 一页摘要",
            f"- 核心结论：{insight_summary}",
            f"- 数据集数量：{handoff.evidence_summary.get('dataset_count', 0)}",
            f"- 图表数量：{handoff.evidence_summary.get('chart_count', 0)}",
            f"- 反馈数量：{handoff.evidence_summary.get('feedback_count', 0)}",
            f"- 完整完成 25s 目标：{self._format_target_status(briefing.metrics.get('within_target_completion'))}",
            "",
        ]
        result_quality_summary = self._build_result_quality_summary(session.follow_up_context)
        if result_quality_summary["available"]:
            lines.append("## 结果可信证据")
            lines.extend(f"- {line}" for line in result_quality_summary["summary_lines"])
            warning_labels = result_quality_summary["warning_labels"]
            if warning_labels:
                lines.append(f"- 复核信号：{' / '.join(warning_labels)}")
            else:
                lines.append("- 复核信号：当前无额外复核信号。")
            lines.append("")

        self._append_trusted_observability_section(lines, handoff.evidence_summary)

        lines.append("## 分享落点")
        if share_paths:
            for item in share_paths:
                follow_up = item.get("follow_up") if isinstance(item.get("follow_up"), list) else []
                lines.extend(
                    [
                        f"### {item.get('label', item.get('key', '分享路径'))}",
                        f"- 先看：{item.get('entrypoint', '待记录')}",
                        f"- 再看：{'、'.join(str(value) for value in follow_up if isinstance(value, str) and value) or '无'}",  # type: ignore[union-attr]
                        f"- 说明：{item.get('reason', '')}",
                        "",
                    ]
                )
        else:
            lines.extend(["- 当前还没有可推荐的分享落点。", ""])

        lines.append("## 当前重点")
        if handoff.operational_highlights:
            for item in handoff.operational_highlights[:4]:
                lines.append(
                    f"- {item.get('title', item.get('key', '高亮'))}：{item.get('detail', '')}"
                )
        else:
            lines.append("- 当前没有额外运营高亮。")
        lines.append("")

        lines.append("## 下一步动作")
        if briefing.next_actions:
            for item in briefing.next_actions[:3]:
                lines.append(
                    f"- {item.get('label', item.get('key', 'action'))}：{item.get('reason', '')}"
                )
        else:
            lines.append("- 当前没有额外下一步动作。")
        lines.append("")

        lines.extend(
            [
                "## 可复制同步文案",
                "```text",
                share_snippet,
                "```",
                "",
                "## 附件索引",
            ]
        )
        for item in handoff.export_targets:
            description = str(item.get("description", "") or "")
            filename = str(item.get("filename", "") or "")
            label = str(item.get("label", item.get("key", "导出目标")) or "导出目标")
            if description:
                lines.append(f"- {label}：{filename}；{description}")
            else:
                lines.append(f"- {label}：{filename}")
        if not handoff.export_targets:
            lines.append("- 当前没有额外附件索引。")
        lines.append("")
        return self.redact_session_export_text("\n".join(lines))

    def build_session_archive_manifest(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> dict[str, Any]:
        session_id_short = session.id[:8]
        landing_paths = self._build_session_share_landing_paths(handoff)
        artifacts = [
            {
                "key": item.get("key", "artifact"),
                "label": item.get("label", item.get("key", "导出项")),
                "filename": item.get("filename", ""),
                "path": item.get("path", ""),
                "description": item.get("description", ""),
                "recommended_for": item.get("recommended_for", ""),
                "available_in_archive_only": False,
            }
            for item in handoff.export_targets
        ]
        artifacts.append(
            {
                "key": "session_json",
                "label": "会话快照 JSON",
                "filename": f"insightsql-session-{session_id_short}.json",
                "path": "archive-only",
                "description": "完整会话对象快照，适合深度排查、重放和审计复核。",
                "recommended_for": "operations,audit",
                "available_in_archive_only": True,
            }
        )
        recommended_open_order: list[str] = ["README.md"]
        for item in landing_paths:
            entrypoint = item.get("entrypoint")
            if (
                isinstance(entrypoint, str)
                and entrypoint
                and entrypoint not in recommended_open_order
            ):
                recommended_open_order.append(entrypoint)
            follow_up = item.get("follow_up")
            if isinstance(follow_up, list):
                for value in follow_up:
                    if isinstance(value, str) and value and value not in recommended_open_order:
                        recommended_open_order.append(value)

        manifest = {
            "session_id": session.id,
            "exported_at": handoff.exported_at.isoformat(),
            "current_stage": briefing.current_stage,
            "raw_question": session.raw_question,
            "summary": {
                "insight_summary": handoff.evidence_summary.get("insight_summary"),
                "dataset_count": handoff.evidence_summary.get("dataset_count", 0),
                "chart_count": handoff.evidence_summary.get("chart_count", 0),
                "feedback_count": handoff.evidence_summary.get("feedback_count", 0),
                "top_chart_type": handoff.evidence_summary.get("top_chart_type"),
                "understanding_provider": handoff.evidence_summary.get("understanding_provider"),
                "insight_provider": handoff.evidence_summary.get("insight_provider"),
                "within_target_completion": briefing.metrics.get("within_target_completion"),
                "time_to_completion_ms": briefing.metrics.get("time_to_completion_ms"),
            },
            "result_quality": self._build_result_quality_summary(session.follow_up_context),
            "trusted_observability": self._build_archive_trusted_observability_summary(
                handoff.evidence_summary
            ),
            "recommended_open_order": recommended_open_order,
            "landing_paths": landing_paths,
            "operational_highlights": handoff.operational_highlights[:4],
            "next_actions": briefing.next_actions[:4],
            "artifacts": artifacts,
        }
        return cast(dict[str, Any], self.redact_session_export_payload(manifest))

    def render_session_archive_readme(self, manifest: dict[str, Any]) -> str:
        summary_payload = manifest.get("summary")
        summary = summary_payload if isinstance(summary_payload, dict) else {}
        landing_paths_payload = manifest.get("landing_paths")
        landing_paths = landing_paths_payload if isinstance(landing_paths_payload, list) else []
        recommended_open_order_payload = manifest.get("recommended_open_order")
        recommended_open_order = (
            recommended_open_order_payload
            if isinstance(recommended_open_order_payload, list)
            else []
        )
        artifacts_payload = manifest.get("artifacts")
        artifacts = artifacts_payload if isinstance(artifacts_payload, list) else []
        result_quality_payload = manifest.get("result_quality")
        result_quality = (
            result_quality_payload if isinstance(result_quality_payload, dict) else {}
        )
        trusted_observability_payload = manifest.get("trusted_observability")
        trusted_observability = (
            trusted_observability_payload
            if isinstance(trusted_observability_payload, dict)
            else {}
        )
        lines = [
            f"# InsightSQL 会话归档包 - {manifest.get('session_id', '')}",
            "",
            "这个压缩包用于把一次查询会话交给业务、运营、审计或下一位协作者继续处理。",
            "",
            "## 当前概览",
            f"- 当前阶段：{governance_stage_label(manifest.get('current_stage'))}",
            f"- 原始问题：{manifest.get('raw_question', '')}",
            f"- 核心结论：{summary.get('insight_summary') or '当前暂无稳定洞察摘要，可先查看分享摘要或 HTML/PDF 报告。'}",
            f"- 数据集数量：{summary.get('dataset_count', 0)}",
            f"- 图表数量：{summary.get('chart_count', 0)}",
            f"- 反馈数量：{summary.get('feedback_count', 0)}",
            "",
        ]
        if result_quality.get("available"):
            lines.append("## 结果可信证据")
            summary_lines = result_quality.get("summary_lines")
            if isinstance(summary_lines, list):
                lines.extend(f"- {item}" for item in summary_lines if isinstance(item, str))
            warning_labels = result_quality.get("warning_labels")
            if isinstance(warning_labels, list) and warning_labels:
                lines.append(
                    f"- 复核信号：{' / '.join(str(item) for item in warning_labels if isinstance(item, str) and item)}"
                )
            else:
                lines.append("- 复核信号：当前无额外复核信号。")
            lines.append("")

        if trusted_observability:
            self._append_trusted_observability_section(
                lines,
                {
                    "trusted_observability_summary": trusted_observability,
                    "trusted_observability_evidence_type_distribution": (
                        trusted_observability.get("evidence_type_distribution")
                    ),
                    "trusted_observability_missing_evidence_distribution": (
                        trusted_observability.get("missing_evidence_distribution")
                    ),
                },
            )

        lines.append("## 推荐打开顺序")
        if recommended_open_order:
            for item in recommended_open_order:
                lines.append(f"- {item}")
        else:
            lines.append("- 当前没有额外推荐打开顺序。")
        lines.append("")

        lines.append("## 分享落点")
        if landing_paths:
            for item in landing_paths:
                follow_up = item.get("follow_up") if isinstance(item.get("follow_up"), list) else []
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
            lines.extend(["- 当前没有额外分享落点。", ""])

        lines.append("## 文件清单")
        if artifacts:
            for item in artifacts:
                lines.append(
                    f"- {item.get('label', item.get('key', '文件'))}：{item.get('filename', '')}；"
                    f"{item.get('description', '')}"
                )
        else:
            lines.append("- 当前没有额外文件清单。")
        lines.append("")
        return self.redact_session_export_text("\n".join(lines))

    def _build_archive_trusted_observability_summary(
        self, evidence_summary: dict[str, Any]
    ) -> dict[str, Any]:
        trusted_summary = evidence_summary.get("trusted_observability_summary")
        if not isinstance(trusted_summary, dict):
            return {}
        distribution = evidence_summary.get("trusted_observability_evidence_type_distribution")
        if not isinstance(distribution, dict):
            distribution = trusted_summary.get("evidence_type_distribution")
        missing_distribution = evidence_summary.get(
            "trusted_observability_missing_evidence_distribution"
        )
        if not isinstance(missing_distribution, dict):
            missing_distribution = trusted_summary.get("missing_evidence_distribution")
        payload = dict(trusted_summary)
        if isinstance(distribution, dict):
            payload["evidence_type_distribution"] = dict(distribution)
        if isinstance(missing_distribution, dict):
            payload["missing_evidence_distribution"] = dict(missing_distribution)
        return payload

    def build_session_archive(
        self,
        session: QuerySessionRead,
        evidence_pack: QuerySessionEvidencePackRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> bytes:
        html = self.render_session_html(session, briefing=briefing, handoff=handoff)
        pdf_bytes = self.render_session_pdf(session, briefing=briefing, handoff=handoff)
        briefing_markdown = self.render_session_briefing_markdown(briefing)
        handoff_markdown = self.render_session_handoff_markdown(handoff)
        share_markdown = self.render_session_share_markdown(session, briefing, handoff)
        archive_manifest = self.build_session_archive_manifest(session, briefing, handoff)
        archive_readme = self.render_session_archive_readme(archive_manifest)
        session_id_short = session.id[:8]

        buffer = BytesIO()
        with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("README.md", _query_archive_text_bytes(archive_readme))
            archive.writestr(
                f"insightsql-share-{session_id_short}.md",
                _query_archive_text_bytes(share_markdown),
            )
            archive.writestr(
                f"insightsql-report-{session_id_short}.html",
                _query_archive_text_bytes(html),
            )
            archive.writestr(f"insightsql-report-{session_id_short}.pdf", pdf_bytes)
            archive.writestr(
                f"insightsql-briefing-{session_id_short}.md",
                _query_archive_text_bytes(briefing_markdown),
            )
            archive.writestr(
                f"insightsql-handoff-{session_id_short}.md",
                _query_archive_text_bytes(handoff_markdown),
            )
            archive.writestr(
                f"insightsql-archive-manifest-{session_id_short}.json",
                _query_archive_json_bytes(archive_manifest),
            )
            archive.writestr(
                f"insightsql-briefing-{session_id_short}.json",
                _query_archive_json_bytes(briefing.model_dump(mode="json")),
            )
            archive.writestr(
                f"insightsql-evidence-{session_id_short}.json",
                _query_archive_json_bytes(evidence_pack.model_dump(mode="json")),
            )
            archive.writestr(
                f"insightsql-handoff-{session_id_short}.json",
                _query_archive_json_bytes(handoff.model_dump(mode="json")),
            )
            archive.writestr(
                f"insightsql-session-{session_id_short}.json",
                _query_archive_json_bytes(session.model_dump(mode="json")),
            )
        return buffer.getvalue()

    def _append_session_performance_section(
        self, lines: list[str], metrics: dict[str, Any]
    ) -> None:
        lines.extend(
            [
                "## 性能概览",
                f"- 端到端耗时：{self._format_elapsed_metric(metrics.get('end_to_end_elapsed_ms'))}",
                f"- 问题理解耗时：{self._format_elapsed_metric(metrics.get('time_to_understanding_ms'))}",
                f"- SQL 草案耗时：{self._format_elapsed_metric(metrics.get('time_to_sql_draft_ms'))}",
                f"- 首次结果耗时：{self._format_elapsed_metric(metrics.get('time_to_first_result_ms'))}",
                f"- 完整完成耗时：{self._format_elapsed_metric(metrics.get('time_to_completion_ms'))}",
                f"- 真实执行耗时：{self._format_elapsed_metric(metrics.get('execution_elapsed_ms'))}",
                f"- 审批等待耗时：{self._format_elapsed_metric(metrics.get('approval_wait_ms'))}",
                f"- SQL 草案 5s 目标：{self._format_target_status(metrics.get('within_target_sql_draft'))}",
                f"- 首次结果 10s 目标：{self._format_target_status(metrics.get('within_target_first_result'))}",
                f"- 完整完成 25s 目标：{self._format_target_status(metrics.get('within_target_completion'))}",
                "",
            ]
        )

    def _append_session_diagnostic_section(self, lines: list[str], metrics: dict[str, Any]) -> None:
        lines.extend(
            [
                "## 诊断摘要",
                f"- 修复总次数：{metrics.get('repair_attempt_count', 0)}",
                f"- 审批前修复次数：{metrics.get('preflight_repair_attempt_count', 0)}",
                f"- 执行期修复次数：{metrics.get('runtime_repair_attempt_count', 0)}",
                f"- 修复热点：{self._format_named_count_summary(metrics.get('repair_category_counts'), SESSION_REPAIR_CATEGORY_LABELS)}",
                f"- 当前首要修复类型：{self._format_named_metric(metrics.get('top_repair_category'), SESSION_REPAIR_CATEGORY_LABELS)}",
                f"- 最近修复阶段：{self._format_repair_trigger(metrics.get('latest_repair_trigger'))}",
                f"- 最近修复状态：{metrics.get('latest_repair_status') or '待记录'}",
                f"- 最近修复分类：{self._format_named_list(metrics.get('latest_repair_categories'), SESSION_REPAIR_CATEGORY_LABELS)}",
                f"- 失败类型：{metrics.get('failure_error_type') or '待记录'}",
                f"- 失败说明：{metrics.get('failure_message') or '待记录'}",
                f"- 主要耗时段：{metrics.get('dominant_latency_stage_label') or '待记录'}",
                f"- 主要耗时段耗时：{self._format_elapsed_metric(metrics.get('dominant_latency_ms'))}",
                f"- 审批前需重点复核：{self._format_boolean_metric(metrics.get('approval_review_required'))}",
                f"- 审批关注级别：{self._format_attention_level(metrics.get('approval_attention_level_label') or metrics.get('approval_attention_level'))}",
                f"- 审批草案步骤数：{metrics.get('approval_step_count', 0)}",
                f"- 审批覆盖目标表：{metrics.get('approval_target_table_count', 0)}",
                f"- 高风险步骤：{metrics.get('approval_high_risk_step_count', 0)}",
                f"- 高扫描步骤：{metrics.get('approval_high_scan_step_count', 0)}",
                f"- 敏感字段数量：{metrics.get('approval_sensitive_field_count', 0)}",
                f"- 运行时绑定数量：{metrics.get('approval_runtime_binding_count', 0)}",
                f"- 关联路径风险步骤：{metrics.get('approval_join_path_risk_step_count', 0)}",
                "",
            ]
        )

    def _append_trusted_observability_section(
        self, lines: list[str], evidence_summary: dict[str, Any]
    ) -> None:
        items = self._build_trusted_observability_summary_items(evidence_summary)
        if not items:
            return

        lines.append("## 可信观测证据")
        for label, value in items:
            lines.append(f"- {label}：{value}")
        lines.append("")

    def _format_elapsed_metric(self, value: Any) -> str:
        if not isinstance(value, (int, float)):
            return "待记录"
        elapsed_ms = int(value)
        if elapsed_ms < 1_000:
            return f"{elapsed_ms}ms"
        seconds = elapsed_ms / 1_000
        if seconds < 60:
            return f"{seconds:.1f}s"
        minutes = int(seconds // 60)
        remaining_seconds = seconds % 60
        return f"{minutes}m {remaining_seconds:.1f}s"

    def _format_target_status(self, value: Any) -> str:
        if value is True:
            return "达标"
        if value is False:
            return "未达标"
        return "待记录"

    def _format_rate_metric(self, value: Any) -> str:
        if not isinstance(value, (int, float)):
            return "待记录"
        return f"{float(value):.1f}%"

    def _format_fraction_percent_metric(self, value: Any) -> str:
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return "待记录"
        percentage = float(value) * 100 if float(value) <= 1 else float(value)
        if percentage.is_integer():
            return f"{int(percentage)}%"
        return f"{percentage:.1f}%"

    def _format_count_metric(self, value: Any) -> str:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "待记录"
        return str(int(value))

    def _format_boolean_metric(self, value: Any) -> str:
        if value is True:
            return "是"
        if value is False:
            return "否"
        return "待记录"

    def _format_attention_level(self, value: Any) -> str:
        if not isinstance(value, str) or not value:
            return "待记录"
        labels = {
            "normal": "常规",
            "low": "轻度关注",
            "medium": "重点关注",
            "high": "高风险",
        }
        return labels.get(value, value)

    def _format_named_metric(self, value: Any, labels: dict[str, str]) -> str:
        if not isinstance(value, str) or not value:
            return "待记录"
        return labels.get(value, value)

    def _format_named_count_summary(self, value: Any, labels: dict[str, str]) -> str:
        if not isinstance(value, dict):
            return "待记录"
        pairs = [
            (labels.get(str(key), str(key)), int(count))
            for key, count in value.items()
            if isinstance(count, (int, float)) and int(count) > 0
        ]
        if not pairs:
            return "待记录"
        pairs.sort(key=lambda item: (-item[1], item[0]))
        return "；".join(f"{label} {count}" for label, count in pairs[:3])

    def _format_trusted_observability_evidence_distribution(self, value: Any) -> str:
        if not isinstance(value, dict):
            return "待记录"
        pairs = [
            (TRUSTED_OBSERVABILITY_EVIDENCE_LABELS.get(str(key), str(key)), int(count))
            for key, count in value.items()
            if isinstance(count, (int, float)) and int(count) > 0
        ]
        if not pairs:
            return "待记录"
        pairs.sort(key=lambda item: (-item[1], item[0]))
        return "；".join(f"{label} {count}" for label, count in pairs)

    def _format_trusted_observability_missing_evidence_distribution(
        self, value: Any
    ) -> str:
        if not isinstance(value, dict):
            return "待记录"
        pairs = [
            (TRUSTED_OBSERVABILITY_EVIDENCE_LABELS.get(str(key), str(key)), int(count))
            for key, count in value.items()
            if isinstance(count, (int, float)) and int(count) > 0
        ]
        if not pairs:
            return "已补齐"
        pairs.sort(key=lambda item: (-item[1], item[0]))
        return "；".join(f"{label} {count}" for label, count in pairs)

    def _format_named_list(self, value: Any, labels: dict[str, str]) -> str:
        if not isinstance(value, list):
            return "待记录"
        items = [
            labels.get(str(item), str(item)) for item in value if isinstance(item, str) and item
        ]
        if not items:
            return "待记录"
        return " / ".join(items)

    def _format_repair_trigger(self, value: Any) -> str:
        if value == "preflight":
            return "审批前"
        if value == "runtime":
            return "执行期"
        return "待记录"

    def render_session_html(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead | None = None,
        handoff: QuerySessionHandoffRead | None = None,
    ) -> str:
        execution_result = self._coerce_execution_result(session.execution_result)  # type: ignore[arg-type]
        sql_draft = self._coerce_sql_draft(session.sql_draft)  # type: ignore[arg-type]
        chart_specs = self._coerce_chart_specs(session.chart_specs)
        insight_report = self._coerce_insight_report(session.insight_report)  # type: ignore[arg-type]
        sections = {
            "header_section": self._render_header(session),
            "overview_section": self._render_overview(session),
            "performance_section": "",
            "diagnostic_section": "",
            "handoff_section": "",
            "trust_section": "\n".join(
                item
                for item in [
                    self._render_result_quality_section(session.follow_up_context),
                    self._render_trusted_observability_html_section(
                        handoff.evidence_summary if handoff is not None else {}
                    ),
                ]
                if item
            ),
            "sql_section": self._render_sql_section(sql_draft),
            "chart_section": self._render_chart_section(chart_specs),
            "dataset_section": self._render_dataset_section(execution_result.datasets),
            "insight_section": self._render_insight_section(insight_report),
        }
        if briefing is not None:
            sections["performance_section"] = self._render_session_performance_section(briefing)
            sections["diagnostic_section"] = self._render_session_diagnostic_section(briefing)
        if briefing is not None or handoff is not None or session.repair_attempts:
            sections["handoff_section"] = self._render_session_handoff_section(
                session, briefing, handoff
            )
        return self.redact_session_export_text(
            self._render_session_html_from_template(
                session=session,
                sections=sections,
            )
        )

    def _render_session_html_from_template(
        self,
        session: QuerySessionRead,
        sections: dict[str, str],
    ) -> str:
        """使用 Jinja2 模板渲染 HTML 报告，保持展示层与业务逻辑解耦。
        若模板运行时不可用，则使用内联 HTML 兜底，保证导出能力可用。"""
        if _JINJA2_AVAILABLE and (_TEMPLATE_DIR / "session_report.html.j2").exists():
            env = Environment(
                loader=FileSystemLoader(str(_TEMPLATE_DIR)),
                autoescape=select_autoescape(["html"]),
                keep_trailing_newline=True,
            )
            tpl = env.get_template("session_report.html.j2")
            # 读取独立 CSS 文件内容以内联嵌入（保证离线 HTML 完整打开）
            css_path = _TEMPLATE_DIR / "styles" / "report.css"
            inline_css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
            section_keys = [
                "header_section",
                "overview_section",
                "performance_section",
                "diagnostic_section",
                "handoff_section",
                "trust_section",
                "sql_section",
                "chart_section",
                "dataset_section",
                "insight_section",
            ]
            ctx: dict[str, str] = {
                "session_title": escape(session.raw_question),
                "inline_css": inline_css,
            }
            for key in section_keys:
                ctx[key] = sections.get(key, "")
            return tpl.render(**ctx)  # type: ignore[no-any-return]

        # -------- 模板运行时不可用时的内联 HTML 兜底 --------
        css_path = _TEMPLATE_DIR / "styles" / "report.css"
        inline_css = css_path.read_text(encoding="utf-8") if css_path.exists() else ""
        return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>InsightSQL 报告 - {escape(session.raw_question)}</title>
  <style>
    {inline_css}
  </style>
</head>
<body>
  <main class="page">
    {"".join(sections.get(key, "") for key in [
        "header_section",
        "overview_section",
        "performance_section",
        "diagnostic_section",
        "handoff_section",
        "trust_section",
        "sql_section",
        "chart_section",
        "dataset_section",
        "insight_section",
    ])}
  </main>
</body>
</html>"""

    def render_session_pdf(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead | None = None,
        handoff: QuerySessionHandoffRead | None = None,
    ) -> bytes:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        execution_result = self._coerce_execution_result(session.execution_result)  # type: ignore[arg-type]
        sql_draft = self._coerce_sql_draft(session.sql_draft)  # type: ignore[arg-type]
        chart_specs = self._coerce_chart_specs(session.chart_specs)
        insight_report = self._coerce_insight_report(session.insight_report)  # type: ignore[arg-type]

        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        styles = getSampleStyleSheet()
        styles.add(
            ParagraphStyle(
                name="InsightBody",
                fontName="STSong-Light",
                fontSize=10,
                leading=15,
                alignment=TA_LEFT,
            )
        )
        styles.add(
            ParagraphStyle(
                name="InsightTitle",
                fontName="STSong-Light",
                fontSize=18,
                leading=24,
                textColor=colors.HexColor("#17453f"),
            )
        )
        styles.add(
            ParagraphStyle(
                name="InsightHeading",
                fontName="STSong-Light",
                fontSize=13,
                leading=18,
                textColor=colors.HexColor("#0f766e"),
            )
        )
        styles.add(
            ParagraphStyle(
                name="InsightCode",
                fontName="STSong-Light",
                fontSize=9,
                leading=13,
                backColor=colors.HexColor("#f6f3ea"),
            )
        )

        story = [
            Paragraph("InsightSQL 经营洞察报告", styles["InsightTitle"]),
            Spacer(1, 4 * mm),
            Paragraph(
                f"原始问题：{self._escape_pdf_text(session.raw_question)}", styles["InsightBody"]
            ),
            Paragraph(f"会话 ID：{self._escape_pdf_text(session.id)}", styles["InsightBody"]),
            Paragraph(
                f"用户：{self._escape_pdf_text(session.user_id)} / {self._escape_pdf_text(session.user_role)}",
                styles["InsightBody"],
            ),
            Paragraph(f"状态：{self._escape_pdf_text(session.status)}", styles["InsightBody"]),
            Paragraph(
                f"更新时间：{self._escape_pdf_text(session.updated_at.isoformat())}",
                styles["InsightBody"],
            ),
            Spacer(1, 6 * mm),
            Paragraph("问题理解与摘要", styles["InsightHeading"]),
            Paragraph(
                self._escape_pdf_text(session.understanding_summary or "系统未生成理解摘要。"),
                styles["InsightBody"],
            ),
            Spacer(1, 2 * mm),
            Paragraph("结构化请求快照", styles["InsightHeading"]),
            Paragraph(
                self._escape_pdf_text(
                    json.dumps(
                        session.structured_request.model_dump(mode="json")  # type: ignore[union-attr]
                        if hasattr(session.structured_request, "model_dump")
                        else session.structured_request or {},
                        ensure_ascii=False,
                        indent=2,
                    )
                ).replace("\n", "<br/>"),
                styles["InsightCode"],
            ),
            Spacer(1, 6 * mm),
            Paragraph("SQL 草案与审批信息", styles["InsightHeading"]),
        ]
        if briefing is not None:
            story.extend(
                [
                    Paragraph("运行性能与SLA", styles["InsightHeading"]),
                    *[
                        Paragraph(self._escape_pdf_text(f"{label}：{value}"), styles["InsightBody"])
                        for label, value in self._build_session_performance_items(briefing.metrics)
                    ],
                    Spacer(1, 4 * mm),
                    Paragraph("诊断摘要", styles["InsightHeading"]),
                    *[
                        Paragraph(self._escape_pdf_text(f"{label}：{value}"), styles["InsightBody"])
                        for label, value in self._build_session_diagnostic_items(briefing.metrics)
                    ],
                    Spacer(1, 4 * mm),
                ]
            )

        handoff_lines = self._build_session_handoff_lines(session, briefing, handoff)
        if handoff_lines:
            story.extend(
                [
                    Paragraph("交接与下一步", styles["InsightHeading"]),
                    *[
                        Paragraph(self._escape_pdf_text(line), styles["InsightBody"])
                        for line in handoff_lines
                    ],
                    Spacer(1, 4 * mm),
                ]
            )

        result_quality_summary = self._build_result_quality_summary(session.follow_up_context)
        if result_quality_summary["available"]:
            warning_labels = result_quality_summary["warning_labels"]
            review_signal = (
                " / ".join(warning_labels) if warning_labels else "当前无额外复核信号。"
            )
            story.extend(
                [
                    Paragraph("结果可信证据", styles["InsightHeading"]),
                    *[
                        Paragraph(self._escape_pdf_text(line), styles["InsightBody"])
                        for line in result_quality_summary["summary_lines"]
                    ],
                    Paragraph(
                        self._escape_pdf_text(f"复核信号：{review_signal}"),
                        styles["InsightBody"],
                    ),
                    Spacer(1, 4 * mm),
                ]
            )

        trusted_observability_items = self._build_trusted_observability_summary_items(
            handoff.evidence_summary if handoff is not None else {}
        )
        if trusted_observability_items:
            story.extend(
                [
                    Paragraph("可信观测证据", styles["InsightHeading"]),
                    *[
                        Paragraph(
                            self._escape_pdf_text(f"{label}：{value}"),
                            styles["InsightBody"],
                        )
                        for label, value in trusted_observability_items
                    ],
                    Spacer(1, 4 * mm),
                ]
            )

        if sql_draft.steps:
            for step in sql_draft.steps:
                story.extend(
                    [
                        Paragraph(
                            f"{self._escape_pdf_text(step.step_id)} · {self._escape_pdf_text(step.rationale)}",
                            styles["InsightBody"],
                        ),
                        Paragraph(
                            self._escape_pdf_text(
                                f"风险级别：{step.risk_level}；预计扫描：{step.estimated_scan_level}；目标表：{'、'.join(step.target_tables) or '未识别'}"
                            ),
                            styles["InsightBody"],
                        ),
                        Paragraph(
                            self._escape_pdf_text(step.sql).replace("\n", "<br/>"),
                            styles["InsightCode"],
                        ),
                        Spacer(1, 3 * mm),
                    ]
                )
        else:
            story.append(Paragraph("当前会话尚未生成 SQL 草案。", styles["InsightBody"]))

        chart_summaries = self._build_chart_summary_items(chart_specs)
        story.extend(
            [
                Spacer(1, 4 * mm),
                Paragraph("可视化编排", styles["InsightHeading"]),
            ]
        )
        if chart_summaries:
            story.append(
                Paragraph(
                    self._escape_pdf_text(
                        f"本轮共生成 {len(chart_summaries)} 张图表，用于承接结果浏览、重点排序与下钻。"
                    ),
                    styles["InsightBody"],
                )
            )
            for item in chart_summaries:
                story.append(
                    Paragraph(
                        self._escape_pdf_text(f"{item['title']}：{'；'.join(item['pills'])}"),
                        styles["InsightBody"],
                    )
                )
                for detail in item["details"]:
                    story.append(
                        Paragraph(
                            self._escape_pdf_text(detail),
                            styles["InsightBody"],
                        )
                    )
                story.append(Spacer(1, 2 * mm))
        else:
            story.append(Paragraph("当前会话尚未生成图表方案。", styles["InsightBody"]))

        story.extend(
            [
                Spacer(1, 4 * mm),
                Paragraph("执行结果预览", styles["InsightHeading"]),
            ]
        )
        if execution_result.datasets:
            for dataset in execution_result.datasets:
                story.append(
                    Paragraph(
                        self._escape_pdf_text(f"{dataset.title}（{dataset.row_count} 行）"),
                        styles["InsightBody"],
                    )
                )
                preview_rows = dataset.rows[:20]
                table_rows = [[self._stringify_value(column) for column in dataset.columns]]
                for row in preview_rows:
                    table_rows.append(
                        [self._stringify_value(row.get(column)) for column in dataset.columns]
                    )
                table = Table(table_rows, repeatRows=1)
                table.setStyle(
                    TableStyle(
                        [
                            ("FONTNAME", (0, 0), (-1, -1), "STSong-Light"),
                            ("FONTSIZE", (0, 0), (-1, -1), 8),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#faf6ee")),
                            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1d2b2a")),
                            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d8d2c4")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ]
                    )
                )
                story.extend([table, Spacer(1, 3 * mm)])
        else:
            story.append(Paragraph("当前会话尚无执行结果。", styles["InsightBody"]))

        story.extend(
            [
                Spacer(1, 4 * mm),
                Paragraph("结构化洞察", styles["InsightHeading"]),
                Paragraph(
                    self._escape_pdf_text(insight_report.summary or "系统未生成洞察摘要。"),
                    styles["InsightBody"],
                ),
            ]
        )
        for title, items in [
            ("现状", insight_report.current_state),
            ("对比", insight_report.comparison),
            ("异常", insight_report.anomalies),
            ("原因", insight_report.reasons),
            ("建议", insight_report.suggestions),
        ]:
            story.append(Paragraph(title, styles["InsightHeading"]))
            if not items:
                story.append(Paragraph("暂无内容。", styles["InsightBody"]))
                continue
            for item in items:  # type: ignore[assignment,attr-defined]
                evidence = "、".join(item.evidence_refs) if item.evidence_refs else "无"  # type: ignore[assignment,attr-defined]
                story.append(
                    Paragraph(
                        self._escape_pdf_text(
                            f"{item.level.value} 级 · {item.statement}（证据：{evidence}；置信度：{item.confidence:.2f}）"  # type: ignore[assignment,attr-defined]
                        ),
                        styles["InsightBody"],
                    )
                )

        buffer = BytesIO()
        document = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=14 * mm,
            rightMargin=14 * mm,
            topMargin=14 * mm,
            bottomMargin=14 * mm,
            title=f"InsightSQL 报告 - {session.id}",
        )
        document.build(story)
        return buffer.getvalue()

    def _render_header(self, session: QuerySessionRead) -> str:
        return f"""
<section class="hero">
  <h1>InsightSQL 经营洞察报告</h1>
  <p>{escape(session.raw_question)}</p>
  <div class="meta-grid">
    <div class="meta-item"><strong>会话 ID</strong>{escape(session.id)}</div>
    <div class="meta-item"><strong>用户</strong>{escape(session.user_id)} / {escape(session.user_role)}</div>
    <div class="meta-item"><strong>状态</strong>{escape(session.status)}</div>
    <div class="meta-item"><strong>生成时间</strong>{escape(session.updated_at.isoformat())}</div>
  </div>
</section>
"""

    def _render_overview(self, session: QuerySessionRead) -> str:
        if hasattr(session.structured_request, "model_dump"):
            request_payload = json.dumps(
                session.structured_request.model_dump(mode="json"), ensure_ascii=False, indent=2  # type: ignore[union-attr]
            )
        else:
            request_payload = json.dumps(
                session.structured_request or {}, ensure_ascii=False, indent=2
            )
        execution_result = self._coerce_execution_result(session.execution_result)  # type: ignore[arg-type]
        warning_pills = "".join(
            f'<span class="pill warn">{escape(item)}</span>' for item in execution_result.warnings
        )
        return f"""
<section class="card">
  <h2>问题理解与摘要</h2>
  <p>{escape(session.understanding_summary or "系统未生成理解摘要。")}</p>
  <div>{warning_pills or '<span class="section-note">当前无额外执行警告。</span>'}</div>
  <p class="section-note">结构化请求快照</p>
  <pre>{escape(request_payload)}</pre>
</section>
"""

    def _render_session_performance_section(self, briefing: QuerySessionBriefingRead) -> str:
        items = "".join(
            f"<li><strong>{escape(label)}</strong>：{escape(value)}"
            for label, value in self._build_session_performance_items(briefing.metrics)
        )
        return f"""
<section class="card">
  <h2>运行性能与SLA</h2>
  <ul>{items}</ul>
</section>
"""

    def _render_session_diagnostic_section(self, briefing: QuerySessionBriefingRead) -> str:
        items = "".join(
            f"<li><strong>{escape(label)}</strong>：{escape(value)}"
            for label, value in self._build_session_diagnostic_items(briefing.metrics)
        )
        return f"""
<section class="card">
  <h2>诊断摘要</h2>
  <ul>{items}</ul>
</section>
"""

    def _render_session_handoff_section(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead | None,
        handoff: QuerySessionHandoffRead | None,
    ) -> str:
        lines = self._build_session_handoff_lines(session, briefing, handoff)
        if not lines:
            return """
<section class="card">
  <h2>交接与下一步</h2>
  <p class="section-note">当前没有额外交接信息。</p>
</section>
"""
        items = "".join(f"<li>{escape(line)}</li>" for line in lines)
        return f"""
<section class="card">
  <h2>交接与下一步</h2>
  <ul>{items}</ul>
</section>
"""

    def _build_result_quality_summary(self, follow_up_context: dict[str, Any] | None) -> dict[str, Any]:
        empty = {
            "available": False,
            "summary_lines": [],
            "warning_labels": [],
            "visualization_status": None,
            "insight_status": None,
        }
        if not isinstance(follow_up_context, dict):
            return empty
        result_quality = follow_up_context.get("result_quality")
        if not isinstance(result_quality, dict):
            return empty

        visualization = result_quality.get("visualization")
        insight = result_quality.get("insight")
        if not isinstance(visualization, dict) and not isinstance(insight, dict):
            return empty

        lines: list[str] = []
        warning_codes: list[str] = []
        if isinstance(visualization, dict):
            visualization_status = str(visualization.get("coverage_status") or "待记录")
            chart_count = self._format_count_metric(visualization.get("chart_count"))
            non_empty_dataset_count = self._format_count_metric(
                visualization.get("non_empty_dataset_count")
            )
            consistency_checked_count = self._format_count_metric(
                visualization.get("chart_result_consistency_checked_count")
            )
            mismatch_count = self._format_count_metric(
                visualization.get("chart_result_mismatch_count")
            )
            lines.extend(
                [
                    f"图表覆盖：{visualization_status}（{chart_count} 图 / {non_empty_dataset_count} 非空数据集）",
                    "图表解释覆盖率："
                    f"{self._format_fraction_percent_metric(visualization.get('chart_explanation_coverage'))}",
                    f"图表结果一致性：{consistency_checked_count}/{chart_count}，异常 {mismatch_count}",
                ]
            )
            warning_codes.extend(self._extract_warning_codes(visualization))

        if isinstance(insight, dict):
            insight_status = str(insight.get("coverage_status") or "待记录")
            statement_count = self._format_count_metric(insight.get("statement_count"))
            evidence_ref_count = self._format_count_metric(insight.get("evidence_ref_count"))
            actionable_suggestion_count = self._format_count_metric(
                insight.get("actionable_suggestion_count")
            )
            suggestion_count = self._format_count_metric(insight.get("suggestion_count"))
            lines.extend(
                [
                    f"洞察证据：{insight_status}（{statement_count} 句 / {evidence_ref_count} 证据引用）",
                    "建议可行动率："
                    f"{self._format_fraction_percent_metric(insight.get('suggestion_actionability_coverage'))}"
                    f"（{actionable_suggestion_count}/{suggestion_count}）",
                ]
            )
            warning_codes.extend(self._extract_warning_codes(insight))

        return {
            "available": bool(lines),
            "summary_lines": lines,
            "warning_labels": self._build_result_quality_warning_labels(warning_codes),
            "visualization_status": visualization_status
            if isinstance(visualization, dict)
            else None,
            "insight_status": insight_status if isinstance(insight, dict) else None,
        }

    def _render_result_quality_section(self, follow_up_context: dict[str, Any] | None) -> str:
        summary = self._build_result_quality_summary(follow_up_context)
        if not summary["available"]:
            return ""
        items = "".join(f"<li>{escape(line)}</li>" for line in summary["summary_lines"])
        warning_labels = summary["warning_labels"]
        warning_note = (
            f'<p class="section-note">复核信号：{escape(" / ".join(warning_labels))}</p>'
            if warning_labels
            else '<p class="section-note">当前无额外复核信号。</p>'
        )
        return f"""
<section class="card">
  <h2>结果可信证据</h2>
  <ul>{items}</ul>
  {warning_note}
</section>
"""

    def _render_trusted_observability_html_section(
        self, evidence_summary: dict[str, Any]
    ) -> str:
        items = self._build_trusted_observability_summary_items(evidence_summary)
        if not items:
            return ""
        item_html = "".join(
            f"<li><strong>{escape(label)}</strong>：{escape(value)}</li>"
            for label, value in items
        )
        return f"""
<section class="card">
  <h2>可信观测证据</h2>
  <ul>{item_html}</ul>
</section>
"""

    def _build_trusted_observability_summary_items(
        self, evidence_summary: dict[str, Any]
    ) -> list[tuple[str, str]]:
        trusted_summary = evidence_summary.get("trusted_observability_summary")
        if not isinstance(trusted_summary, dict):
            trusted_summary = {}
        distribution = evidence_summary.get("trusted_observability_evidence_type_distribution")
        if not isinstance(distribution, dict):
            distribution = trusted_summary.get("evidence_type_distribution")
        missing_distribution = evidence_summary.get(
            "trusted_observability_missing_evidence_distribution"
        )
        if not isinstance(missing_distribution, dict):
            missing_distribution = trusted_summary.get("missing_evidence_distribution")
        if not isinstance(distribution, dict) and not trusted_summary:
            return []
        items = [
            (
                "证据类型分布",
                self._format_trusted_observability_evidence_distribution(distribution),
            ),
        ]
        if isinstance(missing_distribution, dict):
            items.append(
                (
                    "缺失证据类型",
                    self._format_trusted_observability_missing_evidence_distribution(
                        missing_distribution
                    ),
                )
            )
        items.extend(
            [
                ("语义版本", str(trusted_summary.get("semantic_version") or "待记录")),
                ("语义指标数", str(trusted_summary.get("semantic_matched_metric_count", 0))),
                ("语义维度数", str(trusted_summary.get("semantic_matched_dimension_count", 0))),
                ("业务术语数", str(trusted_summary.get("semantic_matched_term_count", 0))),
                ("时间规则数", str(trusted_summary.get("semantic_time_rule_count", 0))),
                ("敏感字段数", str(trusted_summary.get("semantic_sensitive_field_count", 0))),
                ("权限策略数", str(trusted_summary.get("semantic_role_policy_count", 0))),
                ("语义告警数", str(trusted_summary.get("semantic_schema_warning_count", 0))),
                ("轨迹事件数", str(trusted_summary.get("trace_event_count", 0))),
                ("失败/阻断阶段数", str(trusted_summary.get("trace_failed_stage_count", 0))),
            ]
        )
        failure_samples = self._format_trusted_observability_trace_failure_samples(
            trusted_summary.get("trace_failed_event_samples")
        )
        if failure_samples:
            items.append(("失败轨迹样本", failure_samples))
        items.extend(
            [
                ("安全决策数", str(trusted_summary.get("safety_decision_count", 0))),
                ("安全阻断数", str(trusted_summary.get("safety_decision_block_count", 0))),
                ("修复尝试数", str(trusted_summary.get("normalized_repair_attempt_count", 0))),
                ("修复成功数", str(trusted_summary.get("normalized_repair_success_count", 0))),
            ]
        )
        return items

    def _format_trusted_observability_trace_failure_samples(self, value: Any) -> str:
        if not isinstance(value, list):
            return ""
        formatted_samples: list[str] = []
        for sample in value:
            if not isinstance(sample, dict):
                continue
            parts: list[str] = []
            for field in ("trace_id", "stage", "status", "message", "error_type"):
                text = str(sample.get(field) or "").strip()
                if text:
                    parts.append(text)
            risk_flags = sample.get("risk_flags")
            if isinstance(risk_flags, list):
                flag_text = " / ".join(
                    str(item).strip() for item in risk_flags if str(item).strip()
                )
                if flag_text:
                    parts.append(flag_text)
            if parts:
                formatted_samples.append(" / ".join(parts))
            if len(formatted_samples) >= 3:
                break
        return "；".join(formatted_samples)

    def _render_sql_section(self, sql_draft: SqlDraft) -> str:
        if not sql_draft.steps:
            return """
<section class="card">
  <h2>SQL 草案</h2>
  <p class="section-note">当前会话尚未生成 SQL 草案。</p>
</section>
"""
        blocks = []
        for step in sql_draft.steps:
            risk_badges = "".join(
                f'<span class="pill warn">{escape(item)}</span>' for item in step.risk_summary
            )
            blocks.append(
                f"""
  <article style="margin-top:18px;">
    <h3 style="margin:0 0 8px;">{escape(step.step_id)} · {escape(step.rationale)}</h3>
    <div style="margin-bottom:10px;">
      <span class="pill">风险级别：{escape(step.risk_level)}</span>
      <span class="pill">预计扫描：{escape(step.estimated_scan_level)}</span>
      <span class="pill">目标表：{escape("、".join(step.target_tables) or "未识别")}</span>
    </div>
    <div style="margin-bottom:10px;">{risk_badges}</div>
    <pre>{escape(step.sql)}</pre>
  </article>
"""
            )
        return f"""
<section class="card">
  <h2>SQL 草案与审批信息</h2>
  {"".join(blocks)}
</section>
"""

    def _render_dataset_section(self, datasets: Iterable[ExecutionDataset]) -> str:
        blocks = []
        for dataset in datasets:
            preview_rows = dataset.rows[:50]
            header = "".join(f"<th>{escape(column)}</th>" for column in dataset.columns)
            body = "".join(
                "<tr>"
                + "".join(
                    f"<td>{escape(self._stringify_value(row.get(column)))}</td>"
                    for column in dataset.columns
                )
                + "</tr>"
                for row in preview_rows
            )
            blocks.append(
                f"""
  <article style="margin-top:18px;">
    <h3 style="margin:0 0 8px;">{escape(dataset.title)} ({dataset.row_count} 行)</h3>
    <table>
      <thead><tr>{header}</tr></thead>
      <tbody>{body}</tbody>
    </table>
    {'<p class="section-note">数据量较大，导出时仅保留前 50 行预览。</p>' if dataset.row_count > len(preview_rows) else ""}
  </article>
"""
            )
        if not blocks:
            return """
<section class="card">
  <h2>执行结果</h2>
  <p class="section-note">当前会话尚无执行结果。</p>
</section>
"""
        return f"""
<section class="card">
  <h2>执行结果预览</h2>
  {"".join(blocks)}
</section>
"""

    def _render_chart_section(self, charts: Iterable[ChartSpec]) -> str:
        chart_summaries = self._build_chart_summary_items(charts)
        if not chart_summaries:
            return """
<section class="card">
  <h2>可视化编排</h2>
  <p class="section-note">当前会话尚未生成图表方案。</p>
</section>
"""
        blocks = []
        for item in chart_summaries:
            pills = "".join(f'<span class="pill">{escape(pill)}</span>' for pill in item["pills"])
            details = "".join(
                f'<p class="section-note">{escape(line)}</p>' for line in item["details"]
            )
            blocks.append(
                f"""
  <article style="margin-top:18px;">
    <h3 style="margin:0 0 8px;">{escape(item["title"])}</h3>
    <div style="margin-bottom:10px;">{pills}</div>
    {details}
  </article>
"""
            )
        return f"""
<section class="card">
  <h2>可视化编排</h2>
  <p class="section-note">本轮共生成 {len(chart_summaries)} 张图表，用于承接重点排序、主图浏览与联动下钻。</p>
  {"".join(blocks)}
</section>
"""

    def _render_insight_section(self, report: InsightReport) -> str:
        sections = [
            ("现状", report.current_state),
            ("对比", report.comparison),
            ("异常", report.anomalies),
            ("原因", report.reasons),
            ("建议", report.suggestions),
        ]
        content = [f"<p>{escape(report.summary or '系统未生成洞察摘要。')}</p>"]
        for title, items in sections:
            content.append(f'<h3 style="margin:18px 0 8px;">{escape(title)}</h3>')
            content.append(self._render_insight_items(items))
        return f"""
<section class="card">
  <h2>结构化洞察</h2>
  {"".join(content)}
</section>
"""

    def _render_insight_items(self, items: Iterable[InsightItem]) -> str:
        item_list = list(items)
        if not item_list:
            return '<p class="section-note">暂无内容。</p>'
        rows = []
        for item in item_list:
            evidence = "、".join(item.evidence_refs) if item.evidence_refs else "无"
            rows.append(
                f"<li><strong>{escape(item.level.value)}</strong> · {escape(item.statement)}"
                f'<div class="section-note">证据：{escape(evidence)} · 置信度：{item.confidence:.2f}</div></li>'
            )
        return f"<ul>{''.join(rows)}</ul>"

    def _extract_warning_codes(self, metrics: dict[str, Any]) -> list[str]:
        value = metrics.get("warning_codes")
        if not isinstance(value, list):
            return []
        return [str(item) for item in value if isinstance(item, str) and item]

    def _build_result_quality_warning_labels(self, warning_codes: Iterable[str]) -> list[str]:
        labels: list[str] = []
        seen: set[str] = set()
        for code in warning_codes:
            if code in seen:
                continue
            seen.add(code)
            labels.append(RESULT_QUALITY_WARNING_LABELS.get(code, code))
        return labels

    def _format_result_quality_warning_labels(self, warning_codes: Iterable[str]) -> str:
        labels = self._build_result_quality_warning_labels(warning_codes)
        return " / ".join(labels)

    def _build_session_performance_items(self, metrics: dict[str, Any]) -> list[tuple[str, str]]:
        return [
            ("端到端耗时", self._format_elapsed_metric(metrics.get("end_to_end_elapsed_ms"))),
            ("问题理解耗时", self._format_elapsed_metric(metrics.get("time_to_understanding_ms"))),
            ("SQL 草案耗时", self._format_elapsed_metric(metrics.get("time_to_sql_draft_ms"))),
            ("首次结果耗时", self._format_elapsed_metric(metrics.get("time_to_first_result_ms"))),
            ("完整完成耗时", self._format_elapsed_metric(metrics.get("time_to_completion_ms"))),
            ("真实执行耗时", self._format_elapsed_metric(metrics.get("execution_elapsed_ms"))),
            ("审批等待耗时", self._format_elapsed_metric(metrics.get("approval_wait_ms"))),
            (
                "SQL 草案 5s 目标",
                self._format_target_status(metrics.get("within_target_sql_draft")),
            ),
            (
                "首次结果 10s 目标",
                self._format_target_status(metrics.get("within_target_first_result")),
            ),
            (
                "完整完成 25s 目标",
                self._format_target_status(metrics.get("within_target_completion")),
            ),
        ]

    def _build_session_diagnostic_items(self, metrics: dict[str, Any]) -> list[tuple[str, str]]:
        return [
            ("修复总次数", str(metrics.get("repair_attempt_count", 0))),
            ("审批前修复次数", str(metrics.get("preflight_repair_attempt_count", 0))),
            ("执行期修复次数", str(metrics.get("runtime_repair_attempt_count", 0))),
            (
                "修复热点",
                self._format_named_count_summary(
                    metrics.get("repair_category_counts"), SESSION_REPAIR_CATEGORY_LABELS
                ),
            ),
            (
                "当前首要修复类型",
                self._format_named_metric(
                    metrics.get("top_repair_category"), SESSION_REPAIR_CATEGORY_LABELS
                ),
            ),
            ("最近修复阶段", self._format_repair_trigger(metrics.get("latest_repair_trigger"))),
            ("最近修复状态", str(metrics.get("latest_repair_status") or "待记录")),
            (
                "最近修复分类",
                self._format_named_list(
                    metrics.get("latest_repair_categories"), SESSION_REPAIR_CATEGORY_LABELS
                ),
            ),
            ("失败类型", str(metrics.get("failure_error_type") or "待记录")),
            ("失败说明", str(metrics.get("failure_message") or "待记录")),
            ("主要耗时段", str(metrics.get("dominant_latency_stage_label") or "待记录")),
            ("主要耗时段耗时", self._format_elapsed_metric(metrics.get("dominant_latency_ms"))),
            (
                "审批前需重点复核",
                self._format_boolean_metric(metrics.get("approval_review_required")),
            ),
            (
                "审批关注级别",
                self._format_attention_level(
                    metrics.get("approval_attention_level_label")
                    or metrics.get("approval_attention_level")
                ),
            ),
            ("审批草案步骤数", str(metrics.get("approval_step_count", 0))),
            ("审批覆盖目标表", str(metrics.get("approval_target_table_count", 0))),
            ("高风险步骤", str(metrics.get("approval_high_risk_step_count", 0))),
            ("高扫描步骤", str(metrics.get("approval_high_scan_step_count", 0))),
            ("敏感字段数量", str(metrics.get("approval_sensitive_field_count", 0))),
            ("运行时绑定数量", str(metrics.get("approval_runtime_binding_count", 0))),
            ("关联路径风险步骤", str(metrics.get("approval_join_path_risk_step_count", 0))),
        ]

    def _build_session_handoff_lines(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead | None,
        handoff: QuerySessionHandoffRead | None,
    ) -> list[str]:
        lines: list[str] = []
        if handoff is not None:
            for item in handoff.operational_highlights[:3]:
                title = str(item.get("title", "运营高亮"))
                detail = str(item.get("detail", ""))
                lines.append(f"{title}：{detail}")
            for item in handoff.feedback_highlights[:2]:
                comment = str(item.get("comment") or "").strip()
                feedback_type = str(item.get("feedback_type", "feedback"))
                if comment:
                    lines.append(f"最近反馈（{feedback_type}）：{comment}")
        if briefing is not None:
            for item in briefing.next_actions[:3]:
                lines.append(f"下一步：{item.get('label', 'action')} - {item.get('reason', '')}")
        if session.repair_attempts:
            for raw_attempt in session.repair_attempts[-2:]:
                attempt = _repair_attempt_payload(raw_attempt)
                strategy = str(attempt.get("strategy") or "未记录策略")
                status = str(attempt.get("status") or "unknown")
                trigger = str(attempt.get("trigger") or "runtime")
                lines.append(f"修复记录（{trigger}/{status}）：{strategy}")
        deduplicated: list[str] = []
        for line in lines:
            normalized = line.strip()
            if normalized and normalized not in deduplicated:
                deduplicated.append(normalized)
        return deduplicated[:8]

    def _build_chart_summary_items(self, charts: Iterable[ChartSpec]) -> list[dict[str, Any]]:
        summaries: list[dict[str, Any]] = []
        for chart in charts:
            layout = chart.layout if isinstance(chart.layout, dict) else {}
            recommendation = chart.recommendation if isinstance(chart.recommendation, dict) else {}
            interaction = chart.interaction if isinstance(chart.interaction, dict) else {}
            selected = (
                recommendation.get("selected")
                if isinstance(recommendation.get("selected"), dict)
                else {}
            )
            template = (
                layout.get("template")
                or recommendation.get("template")
                or interaction.get("view_template")
            )
            role = (
                layout.get("role")
                or recommendation.get("template_role")
                or interaction.get("view_role")
            )
            role_label = self._format_chart_role(role)
            template_label = self._format_chart_template(template)
            score = selected.get("score")  # type: ignore[union-attr]
            reasons = [
                str(item) for item in selected.get("reasons", []) if isinstance(item, str) and item  # type: ignore[union-attr]
            ]
            transformations = [
                str(item)
                for item in recommendation.get("transformations", [])
                if isinstance(item, str) and item
            ]
            preference_summary = (
                recommendation.get("preference_summary")
                if isinstance(recommendation.get("preference_summary"), dict)
                else {}
            )
            preference_text = (
                preference_summary.get("summary")  # type: ignore[union-attr]
                if isinstance(preference_summary.get("summary"), str)  # type: ignore[union-attr]
                and preference_summary.get("summary")  # type: ignore[union-attr]
                else ""
            )
            next_dimension = interaction.get("suggested_next_dimension")

            pills = [f"图表类型：{chart.chart_type}"]
            if role_label:
                pills.append(role_label)
            if template_label:
                pills.append(f"编排模板：{template_label}")
            if isinstance(score, (int, float)):
                pills.append(f"推荐分：{float(score):.2f}")

            details: list[str] = []
            binding_text = self._format_chart_binding(chart.data_binding)
            if binding_text != "待记录":
                details.append(f"字段绑定：{binding_text}")
            if reasons:
                details.append(f"推荐理由：{'；'.join(reasons[:3])}")
            if transformations:
                details.append(f"数据变换：{' / '.join(transformations[:4])}")
            if preference_text:
                details.append(f"偏好回流：{preference_text}")
            if isinstance(next_dimension, str) and next_dimension:
                details.append(f"建议下钻：{next_dimension}")
            if not details:
                details.append("当前图表已生成，暂无额外推荐说明。")

            summaries.append(
                {
                    "title": chart.title,
                    "pills": pills,
                    "details": details,
                }
            )
        return summaries

    def _build_session_share_landing_paths(
        self, handoff: QuerySessionHandoffRead
    ) -> list[dict[str, Any]]:
        share_target = self._find_session_export_target(handoff.export_targets, "share_md")
        report_pdf_target = self._find_session_export_target(handoff.export_targets, "report_pdf")
        report_html_target = self._find_session_export_target(handoff.export_targets, "report_html")
        handoff_target = self._find_session_export_target(handoff.export_targets, "handoff_md")
        briefing_target = self._find_session_export_target(handoff.export_targets, "briefing_md")
        evidence_target = self._find_session_export_target(handoff.export_targets, "evidence_json")
        manifest_target = self._find_session_export_target(
            handoff.export_targets, "archive_manifest"
        )
        return [
            {
                "key": "business_sync",
                "label": "业务同步",
                "entrypoint": share_target.get("filename")
                or report_pdf_target.get("filename")
                or report_html_target.get("filename")
                or "待记录",
                "follow_up": [
                    value
                    for value in [
                        report_pdf_target.get("filename"),
                        report_html_target.get("filename"),
                    ]
                    if isinstance(value, str) and value
                ],
                "reason": "先用一页分享摘要同步结论，再根据场景补 PDF 或 HTML 完整报告。",
            },
            {
                "key": "handoff",
                "label": "任务交接",
                "entrypoint": handoff_target.get("filename")
                or share_target.get("filename")
                or "待记录",
                "follow_up": [
                    value
                    for value in [
                        share_target.get("filename"),
                        manifest_target.get("filename"),
                        briefing_target.get("filename"),
                    ]
                    if isinstance(value, str) and value
                ],
                "reason": "先看交接单确认当前状态、阻塞项和下一步，再用清单定位完整附件。",
            },
            {
                "key": "operations_review",
                "label": "执行复盘",
                "entrypoint": evidence_target.get("filename")
                or handoff_target.get("filename")
                or "待记录",
                "follow_up": [
                    value
                    for value in [handoff_target.get("filename"), briefing_target.get("filename")]
                    if isinstance(value, str) and value
                ],
                "reason": "证据包最适合排查 SQL、结果、图表、修复轨迹和反馈上下文。",
            },
            {
                "key": "training_feedback",
                "label": "反馈闭环",
                "entrypoint": briefing_target.get("filename")
                or share_target.get("filename")
                or "待记录",
                "follow_up": [
                    value
                    for value in [evidence_target.get("filename"), share_target.get("filename")]
                    if isinstance(value, str) and value
                ],
                "reason": "先看阶段摘要和下一步动作，再结合证据包判断是否需要补反馈或继续训练准备。",
            },
        ]

    def _build_session_share_snippet(
        self,
        session: QuerySessionRead,
        briefing: QuerySessionBriefingRead,
        handoff: QuerySessionHandoffRead,
    ) -> str:
        insight_summary = str(
            handoff.evidence_summary.get("insight_summary")
            or session.understanding_summary
            or "当前暂无稳定洞察摘要"
        ).strip()
        next_action = (
            str(briefing.next_actions[0].get("label", "")).strip()
            if briefing.next_actions and isinstance(briefing.next_actions[0], dict)
            else ""
        )
        dataset_count = handoff.evidence_summary.get("dataset_count", 0)
        chart_count = handoff.evidence_summary.get("chart_count", 0)
        feedback_count = handoff.evidence_summary.get("feedback_count", 0)
        result_quality_snippet = self._format_result_quality_sync_snippet(
            self._build_result_quality_summary(session.follow_up_context)
        )
        result_quality_clause = (
            f"{result_quality_snippet}；" if result_quality_snippet else ""
        )
        trusted_observability_snippet = self._format_trusted_observability_sync_snippet(
            handoff.evidence_summary
        )
        trusted_observability_clause = (
            f"{trusted_observability_snippet}；" if trusted_observability_snippet else ""
        )
        return (
            f"【InsightSQL 会话同步】问题：{session.raw_question}；"
            f"当前阶段：{governance_stage_label(briefing.current_stage)}；"
            f"核心结论：{insight_summary}；"
            f"产出规模：{dataset_count} 组数据 / {chart_count} 张图 / {feedback_count} 条反馈；"
            f"{result_quality_clause}"
            f"{trusted_observability_clause}"
            f"建议下一步：{next_action or '优先查看分享摘要与交接单继续推进'}。"
        )

    def _format_trusted_observability_sync_snippet(
        self, evidence_summary: dict[str, Any]
    ) -> str:
        trusted_summary = evidence_summary.get("trusted_observability_summary")
        if not isinstance(trusted_summary, dict):
            trusted_summary = {}
        distribution = evidence_summary.get("trusted_observability_evidence_type_distribution")
        if not isinstance(distribution, dict):
            distribution = trusted_summary.get("evidence_type_distribution")
        if not isinstance(distribution, dict) and not trusted_summary:
            return ""

        parts: list[str] = []
        evidence_text = self._format_trusted_observability_evidence_distribution(distribution)
        if evidence_text != "待记录":
            parts.append(f"证据 {evidence_text}")

        missing_distribution = evidence_summary.get(
            "trusted_observability_missing_evidence_distribution"
        )
        if not isinstance(missing_distribution, dict):
            missing_distribution = trusted_summary.get("missing_evidence_distribution")
        missing_text = self._format_trusted_observability_missing_evidence_distribution(
            missing_distribution
        )
        if missing_text != "待记录":
            parts.append(f"缺失 {missing_text}")

        semantic_version = trusted_summary.get("semantic_version")
        if isinstance(semantic_version, str) and semantic_version:
            parts.append(f"语义版本 {semantic_version}")

        if not parts:
            return ""
        return f"可信观测：{'，'.join(parts)}"

    def _format_result_quality_sync_snippet(self, summary: dict[str, Any]) -> str:
        if not summary.get("available"):
            return ""
        parts: list[str] = []
        visualization_status = summary.get("visualization_status")
        if isinstance(visualization_status, str) and visualization_status:
            parts.append(f"图表 {visualization_status}")
        insight_status = summary.get("insight_status")
        if isinstance(insight_status, str) and insight_status:
            parts.append(f"洞察 {insight_status}")
        warning_labels = summary.get("warning_labels")
        if isinstance(warning_labels, list) and warning_labels:
            warning_text = " / ".join(
                str(item) for item in warning_labels if isinstance(item, str) and item
            )
            if warning_text:
                parts.append(f"复核信号 {warning_text}")
        else:
            parts.append("复核信号 无额外复核信号")
        if not parts:
            return ""
        return f"可信证据：{'，'.join(parts)}"


    def _find_session_export_target(
        self,
        export_targets: Iterable[dict[str, str]],
        key: str,
    ) -> dict[str, str]:
        for item in export_targets:
            if item.get("key") == key:
                return item
        return {}

    def _escape_pdf_text(self, value: str) -> str:
        value = self.redact_session_export_text(value)
        return (
            value.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\r\n", "\n")
        )

    def _stringify_value(self, value: object) -> str:
        if value is None:
            return "-"
        if isinstance(value, float):
            return f"{value:.4f}"
        return self.redact_session_export_text(value)

    def _format_chart_binding(self, value: Any) -> str:
        if not isinstance(value, dict) or not value:
            return "待记录"
        parts: list[str] = []
        for key, item in value.items():
            if isinstance(item, list):
                cleaned = [str(entry) for entry in item if entry is not None and str(entry)]
                if not cleaned:
                    continue
                item_text = " / ".join(cleaned)
            elif item is None:
                continue
            else:
                item_text = str(item)
                if not item_text:
                    continue
            parts.append(f"{key}={item_text}")
        return "；".join(parts) if parts else "待记录"

    def _format_chart_role(self, value: Any) -> str:
        if not isinstance(value, str) or not value:
            return ""
        labels = {
            "summary": "摘要图",
            "main": "主图",
            "change_rank": "变化排序",
            "total_change": "总量拆解",
            "baseline_compare": "基线对比",
            "signal_summary": "信号概览",
            "contribution_share": "贡献概览",
            "contribution_detail": "来源明细",
            "context_overview": "背景总览",
            "focus_overview": "焦点总览",
            "drilldown_primary": "首层下钻",
            "drilldown_secondary": "继续下钻",
            "trend_main": "趋势主图",
            "change_summary": "阶段变化",
            "ranking_main": "排序主图",
            "head_share": "头部集中度",
        }
        return labels.get(value, value)

    def _format_chart_template(self, value: Any) -> str:
        if not isinstance(value, str) or not value:
            return ""
        labels = {
            "summary_plus_main": "摘要图 + 主图",
            "comparison_storyboard": "对比分析视图",
            "contribution_storyboard": "贡献拆解视图",
            "drilldown_storyboard": "逐层下钻视图",
            "trend_storyboard": "趋势分析视图",
            "ranking_storyboard": "排名分析视图",
        }
        return labels.get(value, value)

    def _coerce_execution_result(self, payload: ExecutionResult | dict) -> ExecutionResult:
        if isinstance(payload, ExecutionResult):
            return payload
        return ExecutionResult.model_validate(payload or {"status": "unknown"})

    def _coerce_sql_draft(self, payload: SqlDraft | dict) -> SqlDraft:
        if isinstance(payload, SqlDraft):
            return payload
        return SqlDraft.model_validate(payload or {"approval_required": True, "steps": []})

    def _coerce_insight_report(self, payload: InsightReport | dict) -> InsightReport:
        if isinstance(payload, InsightReport):
            return payload
        return InsightReport.model_validate(payload or {"summary": ""})

    def _coerce_chart_specs(
        self, payload: Iterable[ChartSpec | dict[str, Any]] | None
    ) -> list[ChartSpec]:
        chart_specs: list[ChartSpec] = []
        for item in payload or []:
            if isinstance(item, ChartSpec):
                chart_specs.append(item)
            else:
                chart_specs.append(ChartSpec.model_validate(item))
        return chart_specs
