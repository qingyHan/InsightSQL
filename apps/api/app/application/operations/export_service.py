from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.application.governance_labels import (
    governance_stage_label,
    governance_status_label,
)
from app.application.operations.archive_manifest_builder import OperationalArchiveManifestBuilder
from app.application.operations.export_formatters import format_rate_metric
from app.application.operations.markdown_renderer import OperationalMarkdownRenderer
from app.query_runtime.failure_attribution import (
    FAILURE_STAGE_LABELS,
    FailureAttributionStage,
    normalize_failure_stage,
)

TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS: dict[str, str] = {
    "fill_trace_events": "补齐 Trace 事件",
    "fill_semantic_context": "补齐语义上下文",
    "fill_sql_generation_provenance": "补齐 SQL 生成证据",
    "fill_safety_decisions": "补齐安全决策",
    "fill_repair_attempts": "补齐修复尝试",
}

TRUSTED_OBSERVABILITY_REVIEW_ACTION_ORDER = tuple(
    TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS
)

RESULT_QUALITY_REVIEW_ACTION_LABELS: dict[str, str] = {
    "result_quality_review": "结果质量复核",
    "mark_for_revision": "标记为修订样本",
}

RESULT_QUALITY_REVIEW_ACTION_ORDER = tuple(RESULT_QUALITY_REVIEW_ACTION_LABELS)

FAILURE_STAGE_DISPLAY_LABELS: dict[str, str] = {
    stage.value: label for stage, label in FAILURE_STAGE_LABELS.items()
}

FAILURE_STAGE_DISPLAY_ORDER = tuple(stage.value for stage in FailureAttributionStage)


class OperationalExportService:
    def __init__(self) -> None:
        self.renderer = OperationalMarkdownRenderer()
        self.manifest_builder = OperationalArchiveManifestBuilder()

    def _evidence_summary_dict(self, evidence_summary: Any) -> dict[str, Any]:
        if isinstance(evidence_summary, dict):
            return evidence_summary
        model_dump = getattr(evidence_summary, "model_dump", None)
        if callable(model_dump):
            payload = model_dump(mode="json")
            return payload if isinstance(payload, dict) else {}
        return {}

    def render_briefing_markdown(self, domain: str, briefing: Any) -> str:
        renderers: dict[str, Callable[[Any], str]] = {
            "system_runtime": self.renderer.render_system_runtime_briefing_markdown,
            "task_center": self.renderer.render_task_center_briefing_markdown,
            "training_ops": self.renderer.render_training_ops_briefing_markdown,
            "runtime_feedback": self.renderer.render_runtime_feedback_briefing_markdown,
            "delivery_center": self.renderer.render_delivery_center_briefing_markdown,
            "access_control": self.renderer.render_access_control_briefing_markdown,
        }
        return renderers[domain](briefing)

    def render_handoff_markdown(self, domain: str, handoff: Any) -> str:
        renderers: dict[str, Callable[[Any], str]] = {
            "system_runtime": self.renderer.render_system_runtime_handoff_markdown,
            "task_center": self.renderer.render_task_center_handoff_markdown,
            "training_ops": self.renderer.render_training_ops_handoff_markdown,
            "runtime_feedback": self.renderer.render_runtime_feedback_handoff_markdown,
            "delivery_center": self.renderer.render_delivery_center_handoff_markdown,
            "access_control": self.renderer.render_access_control_handoff_markdown,
        }
        return renderers[domain](handoff)

    def render_archive_readme(self, manifest: dict[str, Any]) -> str:
        return self.manifest_builder.render_archive_readme(manifest)

    def render_share_markdown(self, domain: str, briefing: Any, handoff: Any) -> str:
        return self.renderer.render_operational_share_markdown(
            title=self._share_title(domain),
            exported_at=handoff.exported_at,
            current_stage=briefing.current_stage,
            headline=self._headline(domain, handoff),
            summary_items=self._summary_items(domain, handoff),
            landing_paths=self._landing_paths(domain, handoff),
            operational_highlights=handoff.operational_highlights,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            copy_snippet=self._copy_snippet(domain, briefing, handoff),
            export_targets=handoff.export_targets,
        )

    def build_archive_manifest(self, domain: str, briefing: Any, handoff: Any) -> dict[str, Any]:
        return self.manifest_builder.build_manifest(
            title=self._archive_title(domain),
            intro=self._archive_intro(domain),
            current_stage=briefing.current_stage,
            exported_at=handoff.exported_at,
            headline=self._headline(domain, handoff),
            summary_items=self._summary_items(domain, handoff),
            landing_paths=self._landing_paths(domain, handoff),
            operational_highlights=handoff.operational_highlights,
            next_actions=briefing.next_actions,
            recommended_commands=briefing.recommended_commands,
            export_targets=handoff.export_targets,
            extra_artifacts=self._extra_artifacts(domain, handoff),
        )

    def _share_title(self, domain: str) -> str:
        return {
            "system_runtime": "InsightSQL 系统运行分享摘要",
            "task_center": "InsightSQL 后台任务分享摘要",
            "training_ops": "InsightSQL 训练运营分享摘要",
            "runtime_feedback": "InsightSQL 运行反馈分享摘要",
            "delivery_center": "InsightSQL 交付中心分享摘要",
            "access_control": "InsightSQL 权限治理分享摘要",
        }[domain]

    def _archive_title(self, domain: str) -> str:
        return {
            "system_runtime": "InsightSQL 系统运行归档包",
            "task_center": "InsightSQL 后台任务归档包",
            "training_ops": "InsightSQL 训练运营归档包",
            "runtime_feedback": "InsightSQL 运行反馈归档包",
            "delivery_center": "InsightSQL 交付中心归档包",
            "access_control": "InsightSQL 权限治理归档包",
        }[domain]

    def _archive_intro(self, domain: str) -> str:
        return {
            "system_runtime": "这个归档包适合在系统联调、稳定性复盘和阶段性交接时直接转交给下一位协作者。",
            "task_center": "这个归档包适合在异步查询执行、巡检执行和任务失败复盘时统一交付。",
            "training_ops": "这个归档包适合在训练准备、治理评审和阶段答辩时统一交付摘要、交接单与核心报告。",
            "runtime_feedback": "这个归档包适合把反馈看板、训练候选包、交接摘要和分享入口一次性打给运营或训练准备同学。",
            "delivery_center": "这个归档包适合在阶段验收、项目交接、答辩汇报和环境复现时统一交付。",
            "access_control": "这个归档包适合在角色治理评审、语义层权限收口和项目交接时统一打包分享。",
        }[domain]

    def _headline(self, domain: str, handoff: Any) -> str:
        if getattr(handoff, "operational_highlights", None):
            return str(handoff.operational_highlights[0].get("detail", "")).strip()
        return {
            "system_runtime": "当前系统运行链路已经形成统一导出，可继续围绕查询、运行态和稳定性验证推进。",
            "task_center": "当前后台任务链已经形成统一的执行观察、交接与归档出口。",
            "training_ops": "当前训练运营链已经形成就绪报告、治理、留出集与报告归档的统一出口。",
            "runtime_feedback": "当前运行反馈链路已经形成反馈导出、训练候选包和交接资产。",
            "delivery_center": "当前交付中心已经把验收、文档、快照同步和归档导出收进统一入口。",
            "access_control": "当前权限治理链已经形成角色矩阵、语义层策略与交接导出的统一入口。",
        }[domain]

    def _delivery_feedback_gate_status(self, evidence: dict[str, Any]) -> str:
        status = (
            "clear"
            if evidence.get("release_scorecard_runtime_feedback_quality_gate_clear", True)
            else "review"
        )
        return governance_status_label(status)

    def _delivery_training_pack_trusted_observability_status(
        self, evidence: dict[str, Any]
    ) -> str:
        if evidence.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ):
            return governance_status_label("clear")
        missing_count = evidence.get(
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count",
            0,
        )
        return f"{governance_status_label('review')} ({missing_count} 条)"

    def _delivery_remote_api_status(self, evidence: dict[str, Any]) -> str:
        configured = evidence.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
        )
        reachable = evidence.get(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
        )
        configured_label = (
            "已配置" if configured is True else "未配置" if configured is False else "待记录"
        )
        reachable_label = (
            "可达" if reachable is True else "不可达" if reachable is False else "待记录"
        )
        return f"{configured_label} / {reachable_label}"

    def _distribution_total(self, value: Any) -> int:
        if not isinstance(value, dict):
            return 0
        total = 0
        for raw_count in value.values():
            try:
                count = int(raw_count or 0)
            except (TypeError, ValueError):
                continue
            if count > 0:
                total += count
        return total

    def _positive_int(self, value: Any) -> int:
        try:
            count = int(value or 0)
        except (TypeError, ValueError):
            return 0
        return count if count > 0 else 0

    def _positive_int_with_sample_fallback(self, count_value: Any, samples_value: Any) -> int:
        count = self._positive_int(count_value)
        if count > 0:
            return count
        if not isinstance(samples_value, list):
            return 0
        return len([item for item in samples_value if isinstance(item, str) and item.strip()])

    def _format_distribution(
        self,
        value: Any,
        *,
        labels: dict[str, str] | None = None,
        order: tuple[str, ...] | None = None,
        normalize_key: Callable[[Any], str] | None = None,
    ) -> str:
        if not isinstance(value, dict):
            return "无"
        counts: dict[str, int] = {}
        for raw_key, raw_count in value.items():
            try:
                count = int(raw_count or 0)
            except (TypeError, ValueError):
                continue
            if count > 0:
                key = normalize_key(raw_key) if normalize_key else str(raw_key)
                counts[key] = counts.get(key, 0) + count
        if not counts:
            return "无"

        def sort_key(item: tuple[str, int]) -> tuple[int, str]:
            key = item[0]
            if order and key in order:
                return (order.index(key), "")
            return (len(order or ()), key)

        parts = [
            f"{(labels or {}).get(key, key)}: {count}"
            for key, count in sorted(counts.items(), key=sort_key)
        ]
        return "，".join(parts) if parts else "无"

    def _format_trusted_review_action_distribution(self, value: Any) -> str:
        return self._format_distribution(
            value,
            labels=TRUSTED_OBSERVABILITY_REVIEW_ACTION_LABELS,
            order=TRUSTED_OBSERVABILITY_REVIEW_ACTION_ORDER,
        )

    def _format_result_quality_review_action_distribution(self, value: Any) -> str:
        return self._format_distribution(
            value,
            labels=RESULT_QUALITY_REVIEW_ACTION_LABELS,
            order=RESULT_QUALITY_REVIEW_ACTION_ORDER,
        )

    def _format_failure_stage_distribution(self, value: Any) -> str:
        return self._format_distribution(
            value,
            labels=FAILURE_STAGE_DISPLAY_LABELS,
            order=FAILURE_STAGE_DISPLAY_ORDER,
            normalize_key=normalize_failure_stage,
        )

    def _training_ops_training_pack_trusted_observability_status(
        self, evidence: dict[str, Any]
    ) -> str:
        if evidence.get(
            "runtime_feedback_training_pack_trusted_observability_coverage_clear",
            True,
        ):
            return governance_status_label("clear")
        missing_count = self._distribution_total(
            evidence.get(
                "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution",
                {},
            )
        )
        return f"{governance_status_label('review')} ({missing_count} 条)"

    def _runtime_feedback_trusted_observability_status(self, evidence: dict[str, Any]) -> str:
        if evidence.get("trusted_observability_coverage_clear", True):
            return governance_status_label("clear")
        missing_count = evidence.get("trusted_observability_missing_record_count", 0)
        return f"{governance_status_label('review')} ({missing_count} 条)"

    def _runtime_feedback_result_quality_status(self, evidence: dict[str, Any]) -> str:
        if evidence.get("result_quality_review_clear", True):
            return governance_status_label("clear")
        review_count = evidence.get("result_quality_needs_review_record_count", 0)
        return f"{governance_status_label('review')} ({review_count} 条)"

    def _summary_items(self, domain: str, handoff: Any) -> list[tuple[str, Any]]:
        evidence = self._evidence_summary_dict(handoff.evidence_summary)
        if domain == "system_runtime":
            return [
                ("活跃数据源", evidence.get("active_datasource_count", 0)),
                ("已完成会话", evidence.get("completed_session_count", 0)),
                ("25s 达标率", format_rate_metric(evidence.get("completion_sla_rate_pct"))),
                ("事件总线", evidence.get("event_broker_active_backend", "待记录")),
                ("调度器", evidence.get("scheduler_active_backend", "待记录")),
            ]
        if domain == "task_center":
            return [
                ("可见任务", evidence.get("visible_task_count", 0)),
                (
                    "排队/运行",
                    f"{evidence.get('pending_count', 0)} / {evidence.get('running_count', 0)}",
                ),
                ("已完成", evidence.get("succeeded_count", 0)),
                ("失败", evidence.get("failed_count", 0)),
                ("最近任务", evidence.get("recent_task_count", 0)),
            ]
        if domain == "training_ops":
            items = [
                ("就绪分", evidence.get("readiness_score", 0)),
                ("阻塞项数量", evidence.get("blocker_count", 0)),
                ("合并训练样本", evidence.get("combined_record_count", 0)),
                ("运行反馈", evidence.get("runtime_feedback_record_count", 0)),
                ("适配器回退", evidence.get("adapter_fallback_case_count", 0)),
                (
                    "训练包可信准入",
                    self._training_ops_training_pack_trusted_observability_status(
                        evidence
                    ),
                ),
            ]
            review_action_distribution = evidence.get(
                "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
                {},
            )
            if review_action_distribution:
                items.append(
                    (
                        "训练包可信审查动作",
                        self._format_trusted_review_action_distribution(
                            review_action_distribution
                        ),
                    )
                )
            training_pack_trace_failure_count = self._positive_int_with_sample_fallback(
                evidence.get(
                    "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
                    0,
                ),
                evidence.get(
                    "runtime_feedback_training_pack_trusted_observability_trace_failure_samples",
                    [],
                ),
            )
            if training_pack_trace_failure_count > 0:
                items.append(
                    (
                        "训练包失败轨迹样本",
                        f"{training_pack_trace_failure_count} 条",
                    )
                )
            skipped_trace_failure_count = self._positive_int_with_sample_fallback(
                evidence.get(
                    "runtime_feedback_skipped_result_quality_trace_failure_record_count",
                    0,
                ),
                evidence.get("runtime_feedback_skipped_result_quality_trace_failure_samples", []),
            )
            if skipped_trace_failure_count > 0:
                items.append(
                    (
                        "隔离失败轨迹样本",
                        f"{skipped_trace_failure_count} 条",
                    )
                )
            skipped_failed_trace_stage_distribution = evidence.get(
                "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
                {},
            )
            if skipped_failed_trace_stage_distribution:
                items.append(
                    (
                        "隔离失败阶段分布",
                        self._format_failure_stage_distribution(
                            skipped_failed_trace_stage_distribution
                        ),
                    )
                )
            return items
        if domain == "runtime_feedback":
            items = [
                ("反馈记录", evidence.get("record_count", 0)),
                ("有帮助率", evidence.get("helpful_rate", 0)),
                ("接受率", evidence.get("accepted_rate", 0)),
                ("偏好样本", evidence.get("preference_record_count", 0)),
                ("监督混合样本", evidence.get("supervised_mix_record_count", 0)),
                (
                    "结果质量复核",
                    self._runtime_feedback_result_quality_status(evidence),
                ),
                (
                    "可信观测准入",
                    self._runtime_feedback_trusted_observability_status(evidence),
                ),
            ]
            result_quality_review_action_distribution = evidence.get(
                "result_quality_review_action_distribution",
                {},
            )
            if result_quality_review_action_distribution:
                items.append(
                    (
                        "结果质量复核行动",
                        self._format_result_quality_review_action_distribution(
                            result_quality_review_action_distribution
                        ),
                    )
                )
            failed_trace_stage_distribution = evidence.get(
                "failed_trace_stage_distribution",
                {},
            )
            if failed_trace_stage_distribution:
                items.append(
                    (
                        "失败阶段分布",
                        self._format_failure_stage_distribution(failed_trace_stage_distribution),
                    )
                )
            review_action_distribution = evidence.get(
                "trusted_observability_review_action_distribution",
                {},
            )
            if review_action_distribution:
                items.append(
                    (
                        "可信观测审查动作",
                        self._format_trusted_review_action_distribution(
                            review_action_distribution
                        ),
                    )
                )
            trusted_trace_failure_count = self._positive_int_with_sample_fallback(
                evidence.get("trusted_observability_trace_failure_record_count", 0),
                evidence.get("trusted_observability_trace_failure_samples", []),
            )
            if trusted_trace_failure_count > 0:
                items.append(
                    (
                        "可信观测失败轨迹样本",
                        f"{trusted_trace_failure_count} 条",
                    )
                )
            return items
        if domain == "delivery_center":
            items = [
                (
                    "验收通过",
                    f"{evidence.get('acceptance_passed_count', 0)} / {evidence.get('acceptance_check_count', 0)}",
                ),
                ("报告快照", evidence.get("report_snapshot_count", 0)),
                ("文档资产", evidence.get("documentation_asset_count", 0)),
                ("快照漂移", evidence.get("snapshot_drift_count", 0)),
                (
                    "主系统链",
                    governance_status_label("ready" if evidence.get("system_verify_ok", False) else "attention"),
                ),
                ("反馈质量门禁", self._delivery_feedback_gate_status(evidence)),
                (
                    "训练包可信准入",
                    self._delivery_training_pack_trusted_observability_status(evidence),
                ),
            ]
            review_action_distribution = evidence.get(
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
                {},
            )
            if review_action_distribution:
                items.append(
                    (
                        "训练包可信审查动作",
                        self._format_trusted_review_action_distribution(
                            review_action_distribution
                        ),
                    )
                )
            training_pack_trace_failure_count = self._positive_int(
                evidence.get(
                    "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count",
                    0,
                )
            )
            trusted_trace_failure_count = self._positive_int(
                evidence.get(
                    "release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count",
                    0,
                )
            )
            if trusted_trace_failure_count > 0:
                items.append(
                    (
                        "可信观测失败轨迹样本",
                        f"{trusted_trace_failure_count} 条",
                    )
                )
            if training_pack_trace_failure_count > 0:
                items.append(
                    (
                        "训练包失败轨迹样本",
                        f"{training_pack_trace_failure_count} 条",
                    )
                )
            skipped_trace_failure_count = self._positive_int(
                evidence.get(
                    "release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count",
                    0,
                )
            )
            if skipped_trace_failure_count > 0:
                items.append(
                    (
                        "隔离失败轨迹样本",
                        f"{skipped_trace_failure_count} 条",
                    )
                )
            release_failed_trace_stage_distribution = evidence.get(
                "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
                {},
            )
            if release_failed_trace_stage_distribution:
                items.append(
                    (
                        "反馈失败阶段分布",
                        self._format_failure_stage_distribution(
                            release_failed_trace_stage_distribution
                        ),
                    )
                )
            return items
        return [
            ("数据源", evidence.get("datasource_count", 0)),
            ("role_policies", evidence.get("policy_count", 0)),
            ("敏感字段", evidence.get("sensitive_field_count", 0)),
            ("失效过滤", evidence.get("invalid_policy_count", 0)),
            ("当前角色 scope", evidence.get("current_actor_scoped_datasource_count", 0)),
        ]

    def _landing_paths(self, domain: str, handoff: Any) -> list[dict[str, Any]]:
        share = self.manifest_builder.find_export_target(handoff.export_targets, "share_md")
        handoff_md = self.manifest_builder.find_export_target(handoff.export_targets, "handoff_md")
        briefing_md = self.manifest_builder.find_export_target(
            handoff.export_targets, "briefing_md"
        )
        manifest = self.manifest_builder.find_export_target(
            handoff.export_targets, "archive_manifest"
        )
        handoff_json = self.manifest_builder.find_export_target(
            handoff.export_targets, "handoff_json"
        )
        if domain == "system_runtime":
            startup = self.manifest_builder.find_export_target(
                handoff.export_targets, "startup_guide"
            )
            return [
                {
                    "key": "status_sync",
                    "label": "运行同步",
                    "entrypoint": share.get("filename") or handoff_md.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [handoff_md.get("filename"), briefing_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "先用分享摘要同步当前运行状态，再进入交接单和简报查看更完整的运行细节。",
                },
                {
                    "key": "startup_alignment",
                    "label": "启动与联调",
                    "entrypoint": startup.get("filename")
                    or briefing_md.get("filename")
                    or "待记录",
                    "follow_up": [
                        value
                        for value in [share.get("filename"), briefing_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "启动指南最适合新同学或新环境快速对齐，后续再结合分享摘要确认当前实际运行态。",
                },
                {
                    "key": "ops_review",
                    "label": "运行复盘",
                    "entrypoint": handoff_md.get("filename")
                    or handoff_json.get("filename")
                    or "待记录",
                    "follow_up": [
                        value
                        for value in [handoff_json.get("filename"), manifest.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "需要定位事件总线、调度器或 SLA 问题时，优先从交接单和结构化 handoff 开始。",
                },
            ]
        if domain == "task_center":
            return [
                {
                    "key": "queue_sync",
                    "label": "任务同步",
                    "entrypoint": share.get("filename") or handoff_md.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [briefing_md.get("filename"), handoff_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "先用分享摘要同步当前积压、失败和完成态，再进入简报和交接单看详细动作。",
                },
                {
                    "key": "failure_review",
                    "label": "失败复盘",
                    "entrypoint": briefing_md.get("filename")
                    or handoff_md.get("filename")
                    or "待记录",
                    "follow_up": [
                        value
                        for value in [handoff_json.get("filename"), manifest.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "需要复盘失败任务时，优先打开简报和结构化 handoff，再通过归档清单继续定位附件。",
                },
                {
                    "key": "handoff",
                    "label": "执行交接",
                    "entrypoint": handoff_md.get("filename") or share.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [manifest.get("filename"), briefing_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "交接异步执行状态时，先看交接单，再结合归档清单展开细节。",
                },
            ]
        if domain == "runtime_feedback":
            dashboard = self.manifest_builder.find_export_target(
                handoff.export_targets, "dashboard_json"
            )
            training_pack = self.manifest_builder.find_export_target(
                handoff.export_targets, "training_pack_json"
            )
            return [
                {
                    "key": "feedback_sync",
                    "label": "反馈同步",
                    "entrypoint": share.get("filename") or handoff_md.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [dashboard.get("filename"), training_pack.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "先用分享摘要同步样本规模和阶段，再根据需要打开反馈看板和训练候选包。",
                },
                {
                    "key": "handoff",
                    "label": "任务交接",
                    "entrypoint": handoff_md.get("filename") or share.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [briefing_md.get("filename"), manifest.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "交接给下一位同学时，先看交接单确认高亮和下一步，再看归档清单定位全部附件。",
                },
                {
                    "key": "training_promotion",
                    "label": "训练推进",
                    "entrypoint": training_pack.get("filename")
                    or briefing_md.get("filename")
                    or "待记录",
                    "follow_up": [
                        value
                        for value in [dashboard.get("filename"), share.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "准备判断是否并入训练主线时，优先看训练候选包，再对照反馈看板和分享摘要。",
                },
            ]
        if domain == "training_ops":
            return [
                {
                    "key": "exec_sync",
                    "label": "阶段汇报",
                    "entrypoint": share.get("filename") or handoff_md.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [handoff_md.get("filename"), briefing_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "先用分享摘要同步就绪状态和阻塞项，再进入交接单或简报查看完整推进动作。",
                },
                {
                    "key": "report_review",
                    "label": "报告复盘",
                    "entrypoint": manifest.get("filename")
                    or handoff_md.get("filename")
                    or "待记录",
                    "follow_up": [
                        value
                        for value in [briefing_md.get("filename"), share.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "需要系统性查看治理、留出集和就绪报告时，先用归档清单快速定位主报告。",
                },
                {
                    "key": "handoff",
                    "label": "任务交接",
                    "entrypoint": handoff_md.get("filename") or share.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [manifest.get("filename"), briefing_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "交接给下一位训练或治理同学时，先看交接单，再通过清单查看归档内的全部报告。",
                },
            ]
        if domain == "delivery_center":
            return [
                {
                    "key": "acceptance_sync",
                    "label": "验收同步",
                    "entrypoint": share.get("filename") or briefing_md.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [briefing_md.get("filename"), handoff_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "先用分享摘要同步当前验收与快照状态，再进入简报和交接单查看完整落点。",
                },
                {
                    "key": "doc_alignment",
                    "label": "文档对齐",
                    "entrypoint": briefing_md.get("filename") or share.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [handoff_md.get("filename"), manifest.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "需要同步交付文档、报告和复现入口时，优先看简报与交接单。",
                },
                {
                    "key": "handoff",
                    "label": "交付交接",
                    "entrypoint": handoff_md.get("filename") or share.get("filename") or "待记录",
                    "follow_up": [
                        value
                        for value in [manifest.get("filename"), briefing_md.get("filename")]
                        if isinstance(value, str) and value
                    ],
                    "reason": "正式交接项目时，先看交接单，再根据清单打开归档中的主报告与文档。",
                },
            ]
        return [
            {
                "key": "access_sync",
                "label": "治理同步",
                "entrypoint": share.get("filename") or handoff_md.get("filename") or "待记录",
                "follow_up": [
                    value
                    for value in [briefing_md.get("filename"), handoff_md.get("filename")]
                    if isinstance(value, str) and value
                ],
                "reason": "先用分享摘要同步角色矩阵和治理缺口，再进入简报或交接单看完整阻塞与动作。",
            },
            {
                "key": "policy_review",
                "label": "策略复核",
                "entrypoint": briefing_md.get("filename") or handoff_md.get("filename") or "待记录",
                "follow_up": [
                    value
                    for value in [handoff_json.get("filename"), manifest.get("filename")]
                    if isinstance(value, str) and value
                ],
                "reason": "需要细看阻塞项、失效过滤和当前角色范围时，优先打开简报和结构化交接单。",
            },
            {
                "key": "handoff",
                "label": "治理交接",
                "entrypoint": handoff_md.get("filename") or share.get("filename") or "待记录",
                "follow_up": [
                    value
                    for value in [manifest.get("filename"), briefing_md.get("filename")]
                    if isinstance(value, str) and value
                ],
                "reason": "交接给下一位治理或审计同学时，先看交接单，再通过归档清单定位全部附件。",
            },
        ]

    def _copy_snippet(self, domain: str, briefing: Any, handoff: Any) -> str:
        evidence = self._evidence_summary_dict(handoff.evidence_summary)
        if domain == "system_runtime":
            return (
                "【InsightSQL 系统运行同步】当前阶段："
                f"{governance_stage_label(briefing.current_stage)}；"
                f"活跃数据源：{evidence.get('active_datasource_count', 0)}；"
                f"已完成会话：{evidence.get('completed_session_count', 0)}；"
                f"25s 达标率：{format_rate_metric(evidence.get('completion_sla_rate_pct'))}；"
                f"事件总线 / 调度器：{evidence.get('event_broker_active_backend', '待记录')} / {evidence.get('scheduler_active_backend', '待记录')}；"
                f"建议下一步：{self._first_action_label(briefing.next_actions) or '优先查看分享摘要与交接单继续推进'}。"
            )
        if domain == "task_center":
            return (
                "【InsightSQL 后台任务同步】当前阶段："
                f"{governance_stage_label(briefing.current_stage)}；"
                f"可见任务 / 失败：{evidence.get('visible_task_count', 0)} / {evidence.get('failed_count', 0)}；"
                f"排队 / 执行中：{evidence.get('pending_count', 0)} / {evidence.get('running_count', 0)}；"
                f"已完成：{evidence.get('succeeded_count', 0)}；"
                f"建议下一步：{self._first_action_label(briefing.next_actions) or '优先查看分享摘要与交接单继续推进'}。"
            )
        if domain == "training_ops":
            review_action_distribution = evidence.get(
                "runtime_feedback_training_pack_trusted_observability_review_action_distribution",
                {},
            )
            skipped_failed_trace_stage_distribution = evidence.get(
                "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution",
                {},
            )
            skipped_failed_trace_stage_text = (
                "隔离失败阶段分布："
                f"{self._format_failure_stage_distribution(skipped_failed_trace_stage_distribution)}；"
                if skipped_failed_trace_stage_distribution
                else ""
            )
            return (
                "【InsightSQL 训练运营同步】当前阶段："
                f"{governance_stage_label(briefing.current_stage)}；"
                f"就绪分 / 阻塞项：{evidence.get('readiness_score', 0)} / {evidence.get('blocker_count', 0)}；"
                f"合并训练样本 / 运行反馈：{evidence.get('combined_record_count', 0)} / {evidence.get('runtime_feedback_record_count', 0)}；"
                f"适配器回退：{evidence.get('adapter_fallback_case_count', 0)}；"
                "训练包可信准入："
                f"{self._training_ops_training_pack_trusted_observability_status(evidence)}；"
                "训练包可信审查动作："
                f"{self._format_trusted_review_action_distribution(review_action_distribution)}；"
                f"{skipped_failed_trace_stage_text}"
                f"建议下一步：{self._first_action_label(briefing.next_actions) or '优先查看分享摘要与交接单继续推进'}。"
            )
        if domain == "runtime_feedback":
            review_action_distribution = evidence.get(
                "trusted_observability_review_action_distribution",
                {},
            )
            result_quality_review_action_distribution = evidence.get(
                "result_quality_review_action_distribution",
                {},
            )
            failed_trace_stage_distribution = evidence.get(
                "failed_trace_stage_distribution",
                {},
            )
            failed_trace_stage_text = (
                f"失败阶段分布：{self._format_failure_stage_distribution(failed_trace_stage_distribution)}；"
                if failed_trace_stage_distribution
                else ""
            )
            trusted_trace_failure_count = self._positive_int_with_sample_fallback(
                evidence.get("trusted_observability_trace_failure_record_count", 0),
                evidence.get("trusted_observability_trace_failure_samples", []),
            )
            trusted_trace_failure_text = (
                f"可信观测失败轨迹样本：{trusted_trace_failure_count} 条；"
                if trusted_trace_failure_count > 0
                else ""
            )
            return (
                "【InsightSQL 运行反馈同步】当前阶段："
                f"{governance_stage_label(briefing.current_stage)}；"
                f"反馈记录：{evidence.get('record_count', 0)}；"
                f"有帮助率 / 接受率：{evidence.get('helpful_rate', 0)} / {evidence.get('accepted_rate', 0)}；"
                f"偏好样本 / 监督混合样本：{evidence.get('preference_record_count', 0)} / {evidence.get('supervised_mix_record_count', 0)}；"
                f"结果质量复核：{self._runtime_feedback_result_quality_status(evidence)}；"
                "结果质量复核行动："
                f"{self._format_result_quality_review_action_distribution(result_quality_review_action_distribution)}；"
                f"{failed_trace_stage_text}"
                f"可信观测准入：{self._runtime_feedback_trusted_observability_status(evidence)}；"
                "可信观测审查动作："
                f"{self._format_trusted_review_action_distribution(review_action_distribution)}；"
                f"{trusted_trace_failure_text}"
                f"建议下一步：{self._first_action_label(briefing.next_actions) or '优先查看分享摘要与训练候选包继续推进'}。"
            )
        if domain == "delivery_center":
            review_action_distribution = evidence.get(
                "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution",
                {},
            )
            release_failed_trace_stage_distribution = evidence.get(
                "release_scorecard_runtime_feedback_failed_trace_stage_distribution",
                {},
            )
            release_failed_trace_stage_text = (
                "反馈失败阶段分布："
                f"{self._format_failure_stage_distribution(release_failed_trace_stage_distribution)}；"
                if release_failed_trace_stage_distribution
                else ""
            )
            return (
                "【InsightSQL 交付中心同步】当前阶段："
                f"{governance_stage_label(briefing.current_stage)}；"
                f"验收通过：{evidence.get('acceptance_passed_count', 0)} / {evidence.get('acceptance_check_count', 0)}；"
                f"快照漂移：{evidence.get('snapshot_drift_count', 0)}；"
                "主系统链："
                f"{governance_status_label('ready' if evidence.get('system_verify_ok', False) else 'attention')}；"
                f"反馈质量门禁：{self._delivery_feedback_gate_status(evidence)}；"
                f"远程 API：{self._delivery_remote_api_status(evidence)}；"
                "训练包可信准入："
                f"{self._delivery_training_pack_trusted_observability_status(evidence)}；"
                "训练包可信审查动作："
                f"{self._format_trusted_review_action_distribution(review_action_distribution)}；"
                f"{release_failed_trace_stage_text}"
                f"建议下一步：{self._first_action_label(briefing.next_actions) or '优先查看分享摘要与交接单继续推进'}。"
            )
        return (
            "【InsightSQL 权限治理同步】当前阶段："
            f"{governance_stage_label(briefing.current_stage)}；"
            f"数据源 / role_policies：{evidence.get('datasource_count', 0)} / {evidence.get('policy_count', 0)}；"
            f"敏感字段 / 失效过滤：{evidence.get('sensitive_field_count', 0)} / {evidence.get('invalid_policy_count', 0)}；"
            f"当前角色 scope：{evidence.get('current_actor_scoped_datasource_count', 0)}；"
            f"建议下一步：{self._first_action_label(briefing.next_actions) or '优先查看分享摘要与交接单继续推进'}。"
        )

    def _extra_artifacts(self, domain: str, handoff: Any) -> list[dict[str, Any]] | None:
        if domain == "task_center":
            return [
                {
                    "key": "task_center_summary",
                    "label": "任务中心总览 JSON",
                    "filename": "task-center-summary-latest.json",
                    "path": "archive-only",
                    "description": "当前任务中心汇总快照，适合机器读取和归档复盘。",
                    "recommended_for": "summary,archive",
                    "available_in_archive_only": True,
                }
            ]
        if domain == "delivery_center":
            return [
                {
                    "key": "delivery_center_summary",
                    "label": "交付中心总览 JSON",
                    "filename": "delivery-center-summary-latest.json",
                    "path": "archive-only",
                    "description": "当前交付中心总览快照，适合作为项目验收和交接入口。",
                    "recommended_for": "summary,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "project_readiness_report",
                    "label": "项目就绪报告",
                    "filename": "project-readiness-report-latest.json",
                    "path": "archive-only",
                    "description": "项目级就绪状态与阶段性验收的核心报告。",
                    "recommended_for": "acceptance,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "training_ops_refresh_report",
                    "label": "训练运营刷新快照",
                    "filename": "training-ops-refresh-latest.json",
                    "path": "archive-only",
                    "description": "用于比对项目就绪报告与最新运营快照是否一致。",
                    "recommended_for": "consistency,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "runtime_feedback_trusted_observability_gap_csv",
                    "label": "运行反馈可信观测缺口 CSV",
                    "filename": "runtime-feedback-gap-report-latest.trusted-observability.csv",
                    "path": "archive-only",
                    "description": "列出缺少轨迹事件、语义上下文、安全决策或修复证据的运行反馈样本，便于发布前逐条补齐可信证据。",
                    "recommended_for": "trust,review,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "runtime_feedback_result_quality_gap_csv",
                    "label": "运行反馈结果质量复核 CSV",
                    "filename": "runtime-feedback-gap-report-latest.result-quality.csv",
                    "path": "archive-only",
                    "description": "列出带有图表、洞察或证据引用质量告警的运行反馈样本，便于发布前逐条复核结果质量。",
                    "recommended_for": "quality,review,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "full_verify_report",
                    "label": "全链验收报告",
                    "filename": "full-verify-latest.json",
                    "path": "archive-only",
                    "description": "前后端构建、Schema 校验和 Docker 验收的统一报告。",
                    "recommended_for": "acceptance,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "readme_doc",
                    "label": "项目 README",
                    "filename": "project-README.md",
                    "path": "archive-only",
                    "description": "项目概览、命令清单和模块说明。",
                    "recommended_for": "onboarding,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "startup_guide",
                    "label": "启动与运行指南",
                    "filename": "startup-guide.md",
                    "path": "archive-only",
                    "description": "快速复现运行环境和主链验收的启动指南。",
                    "recommended_for": "onboarding,acceptance",
                    "available_in_archive_only": True,
                },
            ]
        if domain == "access_control":
            return [
                {
                    "key": "access_control_summary",
                    "label": "权限治理总览 JSON",
                    "filename": "access-control-summary-latest.json",
                    "path": "archive-only",
                    "description": "当前权限治理总览快照，适合作为机器读取或长期留档资产。",
                    "recommended_for": "summary,archive",
                    "available_in_archive_only": True,
                }
            ]
        if domain == "runtime_feedback":
            return [
                {
                    "key": "runtime_feedback_result_quality_gap_csv",
                    "label": "运行反馈结果质量复核 CSV",
                    "filename": "runtime-feedback-gap-report-latest.result-quality.csv",
                    "path": "archive-only",
                    "description": "列出带有图表、洞察或证据引用质量告警的运行反馈样本，便于反馈运营逐条复核后再进入训练闭环。",
                    "recommended_for": "quality,feedback,archive",
                    "available_in_archive_only": True,
                },
                {
                    "key": "runtime_feedback_trusted_observability_gap_csv",
                    "label": "运行反馈可信观测缺口 CSV",
                    "filename": "runtime-feedback-gap-report-latest.trusted-observability.csv",
                    "path": "archive-only",
                    "description": "列出缺少轨迹事件、语义上下文、安全决策或修复证据的运行反馈样本，便于反馈运营直接补齐可信证据。",
                    "recommended_for": "trust,feedback,archive",
                    "available_in_archive_only": True,
                }
            ]
        if domain == "training_ops":
            report_artifacts = [
                {
                    "key": str(item.get("key", "report")),
                    "label": str(item.get("label", item.get("key", "报告"))),
                    "filename": str(item.get("filename", "")),
                    "path": str(item.get("download_path", item.get("path", ""))),
                    "description": "训练运营相关报告，可直接用于治理复盘、答辩和阶段性汇报。",
                    "recommended_for": "reports,archive",
                    "available_in_archive_only": False,
                }
                for item in handoff.report_targets
            ]
            report_artifacts.append(
                {
                    "key": "training_ops_summary",
                    "label": "训练运营总览 JSON",
                    "filename": "training-ops-summary.json",
                    "path": "archive-only",
                    "description": "当前训练运营总览快照，适合作为归档入口和机器读取资产。",
                    "recommended_for": "summary,archive",
                    "available_in_archive_only": True,
                }
            )
            return report_artifacts
        return None

    def _first_action_label(self, next_actions: list[dict[str, Any]]) -> str:
        if next_actions and isinstance(next_actions[0], dict):
            return str(next_actions[0].get("label", "")).strip()
        return ""
