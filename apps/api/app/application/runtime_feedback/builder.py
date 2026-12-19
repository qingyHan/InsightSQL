from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from sqlalchemy.orm import Session

from app.application.audit.service import AuditService
from app.application.governance_labels import (
    trusted_observability_evidence_type_labels,
    trusted_observability_review_action_labels,
    trusted_observability_semantic_evidence_labels,
)
from app.application.operations.archive_package_builder import OperationalArchivePackageBuilder
from app.application.operations.export_service import OperationalExportService
from app.application.operations.training_artifact_store import TrainingArtifactStore
from app.application.runtime_feedback.dependencies import (
    RuntimeFeedbackArtifactRegistry,
    RuntimeFeedbackDashboardPayloadBuilder,
    RuntimeFeedbackRefreshRunner,
    RuntimeFeedbackTrainingPackPayloadBuilder,
)
from app.application.runtime_feedback.paths import RUNTIME_FEEDBACK_ARTIFACTS
from app.core.request_context import RequestContext
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from app.models.enums import AuditEntityType
from app.models.operation_schemas import (
    RuntimeFeedbackBriefingRead,
    RuntimeFeedbackDashboardRead,
    RuntimeFeedbackHandoffEvidenceSummaryRead,
    RuntimeFeedbackHandoffRead,
    RuntimeFeedbackTrainingPackRead,
)
from app.query_runtime.failure_attribution import (
    failure_stage_catalog,
    normalize_failure_stage_distribution,
)


@dataclass(frozen=True)
class RuntimeFeedbackExportBundle:
    dashboard_payload: dict[str, Any]
    training_pack_payload: dict[str, Any]
    briefing: RuntimeFeedbackBriefingRead
    handoff: RuntimeFeedbackHandoffRead


class RuntimeFeedbackArtifactNotFoundError(Exception):
    pass


class RuntimeFeedbackArtifactFileMissingError(Exception):
    pass


RUNTIME_FEEDBACK_ARCHIVE_ARTIFACT_KEYS = (
    "runtime_feedback_gap_report",
    "runtime_feedback_gap_queue_csv",
    "runtime_feedback_result_quality_gap_csv",
    "runtime_feedback_trusted_observability_gap_csv",
    "runtime_feedback_collection_workbook_csv",
    "runtime_feedback_collection_workbook_manifest",
)


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value if value is not None else default)
    except (TypeError, ValueError):
        return default


def _trusted_observability_missing_count(
    summary: dict[str, Any],
    *,
    record_count: int,
    observed_record_count: int,
) -> int:
    if "trusted_observability_missing_record_count" in summary:
        return max(_safe_int(summary.get("trusted_observability_missing_record_count")), 0)
    return max(record_count - observed_record_count, 0)


def _trusted_observability_coverage_clear(
    summary: dict[str, Any],
    *,
    missing_record_count: int,
) -> bool:
    if "trusted_observability_coverage_clear" in summary:
        return bool(summary.get("trusted_observability_coverage_clear")) and missing_record_count == 0
    return missing_record_count == 0


def _normalize_dashboard_distributions(payload: dict[str, Any]) -> None:
    distributions = payload.get("distributions", {})
    if not isinstance(distributions, dict):
        payload["distributions"] = {}
        return
    normalized_distributions = dict(distributions)
    normalized_distributions["failed_trace_stage_distribution"] = (
        normalize_failure_stage_distribution(
            distributions.get("failed_trace_stage_distribution", {})
        )
    )
    payload["distributions"] = normalized_distributions


class RuntimeFeedbackService:
    """Owns runtime-feedback payloads, handoff assets, archive exports, and refresh audit."""

    def __init__(
        self,
        *,
        refresh_runner: RuntimeFeedbackRefreshRunner | None = None,
        dashboard_builder: RuntimeFeedbackDashboardPayloadBuilder | None = None,
        training_pack_builder: RuntimeFeedbackTrainingPackPayloadBuilder | None = None,
        artifact_registry: RuntimeFeedbackArtifactRegistry = RUNTIME_FEEDBACK_ARTIFACTS,
        audit_service: AuditService | None = None,
        operational_export_service: OperationalExportService | None = None,
        training_artifact_store: TrainingArtifactStore | None = None,
    ) -> None:
        if refresh_runner is None:
            from app.infrastructure.runtime_feedback.adapters import (
                EvaluationRuntimeFeedbackRefreshRunner,
            )

            refresh_runner = EvaluationRuntimeFeedbackRefreshRunner()
        if dashboard_builder is None:
            from app.infrastructure.runtime_feedback.adapters import (
                EvaluationRuntimeFeedbackDashboardPayloadBuilder,
            )

            dashboard_builder = EvaluationRuntimeFeedbackDashboardPayloadBuilder()
        if training_pack_builder is None:
            from app.infrastructure.runtime_feedback.adapters import (
                ModelingRuntimeFeedbackTrainingPackPayloadBuilder,
            )

            training_pack_builder = ModelingRuntimeFeedbackTrainingPackPayloadBuilder()

        self.refresh_runner = refresh_runner
        self.dashboard_builder = dashboard_builder
        self.training_pack_builder = training_pack_builder
        self.artifact_registry = artifact_registry
        self.audit_service = audit_service or AuditService()
        self.operational_export_service = operational_export_service or OperationalExportService()
        self.training_artifact_store = training_artifact_store or TrainingArtifactStore()
        self.archive_package_builder = OperationalArchivePackageBuilder(
            self.operational_export_service
        )

    def get_dashboard(self) -> RuntimeFeedbackDashboardRead:
        return RuntimeFeedbackDashboardRead.model_validate(self.build_dashboard_payload())

    def get_training_pack(self) -> RuntimeFeedbackTrainingPackRead:
        return RuntimeFeedbackTrainingPackRead.model_validate(self.build_training_pack_payload())

    def get_briefing(self) -> RuntimeFeedbackBriefingRead:
        bundle = self.build_export_bundle()
        return bundle.briefing

    def get_handoff(self) -> RuntimeFeedbackHandoffRead:
        bundle = self.build_export_bundle()
        return bundle.handoff

    def render_briefing_markdown(self) -> str:
        bundle = self.build_export_bundle()
        return self.operational_export_service.render_briefing_markdown(
            "runtime_feedback", bundle.briefing
        )

    def render_handoff_json(self) -> str:
        return self.get_handoff().model_dump_json(indent=2)

    def render_handoff_markdown(self) -> str:
        handoff = self.get_handoff()
        return self.operational_export_service.render_handoff_markdown("runtime_feedback", handoff)

    def render_share_markdown(self) -> str:
        bundle = self.build_export_bundle()
        return self.operational_export_service.render_share_markdown(
            "runtime_feedback", bundle.briefing, bundle.handoff
        )

    def render_archive_manifest_json(self) -> str:
        bundle = self.build_export_bundle()
        manifest = self.operational_export_service.build_archive_manifest(
            "runtime_feedback", bundle.briefing, bundle.handoff
        )
        return json.dumps(manifest, ensure_ascii=False, indent=2, default=str)

    def build_archive(self) -> bytes:
        bundle = self.build_export_bundle()
        extra_bytes_entries = self._existing_archive_artifact_entries(
            RUNTIME_FEEDBACK_ARCHIVE_ARTIFACT_KEYS
        )
        return self.archive_package_builder.build_operational_archive(
            domain="runtime_feedback",
            filename_prefix="runtime-feedback",
            briefing=bundle.briefing,
            handoff=bundle.handoff,
            include_briefing_json=False,
            extra_json_entries={
                "runtime-feedback-dashboard-latest.json": bundle.dashboard_payload,
                "runtime-feedback-training-pack-latest.json": bundle.training_pack_payload,
            },
            extra_bytes_entries=extra_bytes_entries,
        )

    def read_artifact(self, artifact_key: str) -> tuple[bytes, str]:
        artifact_meta = self.training_artifact_store.resolve(self.artifact_registry, artifact_key)
        if artifact_meta is None:
            raise RuntimeFeedbackArtifactNotFoundError(artifact_key)
        _label, path = artifact_meta
        if not path.exists():
            raise RuntimeFeedbackArtifactFileMissingError(artifact_key)
        return self.training_artifact_store.read_bytes(path), path.name

    def refresh(self, db: Session, actor: RequestContext) -> RuntimeFeedbackDashboardRead:
        refresh_payload = self.refresh_runner(db)
        dashboard_payload = self.build_dashboard_payload()
        self.audit_service.record(
            db,
            actor,
            action="runtime_feedback_assets_refreshed",
            entity_type=AuditEntityType.SYSTEM_RUNTIME,
            entity_id="runtime_feedback",
            detail={
                "feedback_output": str(self.artifact_path("feedback_output")),
                "preference_output": str(self.artifact_path("preference_output")),
                "revision_output": str(self.artifact_path("revision_output")),
                "dashboard_output": str(self.artifact_path("dashboard_output")),
                "training_pack_output": str(self.artifact_path("training_pack_output")),
                "runtime_feedback_gap_report": str(
                    self.artifact_path("runtime_feedback_gap_report")
                ),
                "runtime_feedback_gap_queue_csv": str(
                    self.artifact_path("runtime_feedback_gap_queue_csv")
                ),
                "runtime_feedback_result_quality_gap_csv": str(
                    self.artifact_path("runtime_feedback_result_quality_gap_csv")
                ),
                "runtime_feedback_trusted_observability_gap_csv": str(
                    self.artifact_path("runtime_feedback_trusted_observability_gap_csv")
                ),
                "runtime_feedback_collection_workbook_csv": str(
                    self.artifact_path("runtime_feedback_collection_workbook_csv")
                ),
                "runtime_feedback_collection_workbook_manifest": str(
                    self.artifact_path("runtime_feedback_collection_workbook_manifest")
                ),
                "runtime_feedback_refresh": refresh_payload,
            },
        )
        db.commit()
        return RuntimeFeedbackDashboardRead.model_validate(dashboard_payload)

    def build_export_bundle(self) -> RuntimeFeedbackExportBundle:
        dashboard_payload = self.build_dashboard_payload()
        training_pack_payload = self.build_training_pack_payload()
        briefing = self.build_briefing(dashboard_payload, training_pack_payload)
        handoff = self.build_handoff(dashboard_payload, training_pack_payload, briefing)
        return RuntimeFeedbackExportBundle(
            dashboard_payload=dashboard_payload,
            training_pack_payload=training_pack_payload,
            briefing=briefing,
            handoff=handoff,
        )

    def build_dashboard_payload(self) -> dict[str, Any]:
        feedback_output = self.artifact_path("feedback_output")
        preference_output = self.artifact_path("preference_output")
        revision_output = self.artifact_path("revision_output")
        payload = cast(
            dict[str, Any],
            self.dashboard_builder.build(
                feedback_path=feedback_output,
                feedback_manifest_path=feedback_output.with_name("runtime_feedback_manifest.json"),
                preference_path=preference_output,
                preference_manifest_path=preference_output.with_name(
                    "runtime_feedback_preference_manifest.json"
                ),
                revision_manifest_path=revision_output.with_name(
                    "runtime_feedback_revision_manifest.json"
                ),
                collection_workbook_manifest_path=self.artifact_path(
                    "runtime_feedback_collection_workbook_manifest"
                ),
                output_path=None,
            ),
        )
        _normalize_dashboard_distributions(payload)
        payload["result_quality_warning_labels"] = dict(RESULT_QUALITY_WARNING_LABELS)
        payload["failure_attribution_stage_catalog"] = failure_stage_catalog()
        payload["trusted_observability_evidence_type_labels"] = (
            trusted_observability_evidence_type_labels()
        )
        payload["trusted_observability_review_action_labels"] = (
            trusted_observability_review_action_labels()
        )
        payload["trusted_observability_semantic_evidence_labels"] = (
            trusted_observability_semantic_evidence_labels()
        )
        return payload

    def build_training_pack_payload(self) -> dict[str, Any]:
        feedback_output = self.artifact_path("feedback_output")
        preference_output = self.artifact_path("preference_output")
        revision_output = self.artifact_path("revision_output")
        dashboard_output = self.artifact_path("dashboard_output")
        return cast(
            dict[str, Any],
            self.training_pack_builder.build(
                feedback_manifest_path=feedback_output.with_name("runtime_feedback_manifest.json"),
                preference_dataset_path=preference_output,
                preference_manifest_path=preference_output.with_name(
                    "runtime_feedback_preference_manifest.json"
                ),
                revision_dataset_path=revision_output,
                revision_manifest_path=revision_output.with_name(
                    "runtime_feedback_revision_manifest.json"
                ),
                runtime_dashboard_path=dashboard_output,
                output_path=None,
            ),
        )

    def build_briefing(
        self,
        dashboard_payload: dict[str, Any],
        training_pack_payload: dict[str, Any],
    ) -> RuntimeFeedbackBriefingRead:
        summary = dashboard_payload.get("summary", {})
        distributions = dashboard_payload.get("distributions", {})
        if not isinstance(distributions, dict):
            distributions = {}
        training_summary = training_pack_payload.get("summary", {})
        record_count = _safe_int(summary.get("record_count"))
        trusted_observability_observed_record_count = _safe_int(
            summary.get("trusted_observability_observed_record_count")
        )
        trusted_observability_missing_record_count = _trusted_observability_missing_count(
            summary,
            record_count=record_count,
            observed_record_count=trusted_observability_observed_record_count,
        )
        trusted_observability_coverage_clear = _trusted_observability_coverage_clear(
            summary,
            missing_record_count=trusted_observability_missing_record_count,
        )
        result_quality_feedback_record_count = _safe_int(
            summary.get("result_quality_feedback_record_count")
        )
        result_quality_needs_review_record_count = _safe_int(
            summary.get("result_quality_needs_review_record_count")
        )
        result_quality_review_action_record_count = _safe_int(
            summary.get("result_quality_review_action_record_count")
        )
        result_quality_review_clear = (
            bool(summary.get("result_quality_review_clear", True))
            and result_quality_needs_review_record_count == 0
        )
        current_stage = "collecting"
        if bool(training_summary.get("ready_for_preference_tuning")):
            current_stage = "ready_for_preference_tuning"
        elif bool(training_summary.get("ready_for_supervised_mix_tuning")):
            current_stage = "warming_up"

        stage_summary = [
            {
                "key": "feedback_records",
                "label": "反馈记录",
                "detail": "真实运行反馈累计情况。",
                "value": str(record_count),
            },
            {
                "key": "helpful_rate",
                "label": "有帮助率",
                "detail": "用户认为结果有帮助的比例。",
                "value": str(summary.get("helpful_rate", 0)),
            },
            {
                "key": "preference_records",
                "label": "偏好样本",
                "detail": "当前已经形成的偏好样本规模。",
                "value": str(summary.get("preference_record_count", 0)),
            },
            {
                "key": "supervised_mix",
                "label": "监督混合样本",
                "detail": "反馈训练包里的监督混合样本当前规模。",
                "value": str(training_summary.get("supervised_mix_record_count", 0)),
            },
            {
                "key": "trusted_observability",
                "label": "可信观测覆盖",
                "detail": "带有可追溯证据的运行反馈覆盖情况。",
                "value": f"{trusted_observability_observed_record_count}/{record_count}",
            },
        ]

        blockers: list[dict[str, str]] = []
        if record_count == 0:
            blockers.append(
                {
                    "key": "no_feedback",
                    "title": "真实反馈为空",
                    "level": "high",
                    "description": "当前还没有真实运行反馈，反馈链仍停留在空壳状态。",
                }
            )
        if not bool(training_summary.get("ready_for_preference_tuning")):
            blockers.append(
                {
                    "key": "preference_not_ready",
                    "title": "偏好训练未就绪",
                    "level": "medium",
                    "description": "当前偏好样本规模或正负样本比例还不足以进入偏好学习。",
                }
            )
        if not bool(training_summary.get("ready_for_revision_tuning")):
            blockers.append(
                {
                    "key": "revision_not_ready",
                    "title": "修订训练未就绪",
                    "level": "medium",
                    "description": "需要更多“需要修订”的评论和负反馈，才能形成可用修订训练包。",
                }
            )
        if trusted_observability_missing_record_count > 0:
            blockers.append(
                {
                    "key": "trusted_observability_gap",
                    "title": "可信观测证据未覆盖全部反馈",
                    "level": "medium",
                    "description": (
                        "仍有 "
                        f"{trusted_observability_missing_record_count} "
                        "条反馈缺少可追溯证据，进入训练或发布前需要先补齐。"
                    ),
                }
            )
        if result_quality_needs_review_record_count > 0:
            blockers.append(
                {
                    "key": "result_quality_review_gap",
                    "title": "结果质量反馈需要复核",
                    "level": "medium",
                    "description": (
                        "仍有 "
                        f"{result_quality_needs_review_record_count} "
                        "条反馈带有结果质量告警，进入训练或发布前需要先完成复核。"
                    ),
                }
            )

        next_actions = [
            {
                "key": "collect",
                "label": "继续采集真实反馈",
                "reason": "优先从查询工作台沉淀帮助、修订、图表偏好三类真实使用信号。",
            },
            {
                "key": "refresh",
                "label": "刷新反馈资产",
                "reason": "把反馈看板、训练候选包和合并训练导出同步更新到最新状态。",
            },
            {
                "key": "promote",
                "label": "并入训练准备",
                "reason": "把当前反馈样本组合放到训练准备页里，统一判断是否已达到推进门槛。",
            },
        ]
        recommended_commands = [
            {
                "label": "反馈 smoke",
                "command": "python tools/dev/run_runtime_feedback_smoke.py",
                "reason": "快速验证一轮真实查询、反馈、导出是否完整贯通。",
            },
            {
                "label": "反馈离线重导出",
                "command": (
                    "powershell -ExecutionPolicy Bypass -File "
                    "tools/dev/run_runtime_feedback_refresh.ps1 -UseDlcv"
                ),
                "reason": "按当前系统库重导出反馈、偏好、修订和会话样本，并联动刷新训练运营快照。",
            },
            {
                "label": "训练运营离线刷新",
                "command": (
                    "powershell -ExecutionPolicy Bypass -File "
                    "tools/dev/run_training_ops_refresh.ps1 -UseDlcv"
                ),
                "reason": "把反馈看板、训练候选包、合并训练导出、训练就绪报告和项目就绪报告一次性刷新到同一快照。",
            },
        ]
        metrics = {
            "record_count": record_count,
            "helpful_rate": summary.get("helpful_rate", 0),
            "accepted_rate": summary.get("accepted_rate", 0),
            "preference_record_count": summary.get("preference_record_count", 0),
            "revision_record_count": summary.get("revision_record_count", 0),
            "supervised_mix_record_count": training_summary.get("supervised_mix_record_count", 0),
            "trusted_observability_observed_record_count": (
                trusted_observability_observed_record_count
            ),
            "trusted_observability_missing_record_count": (
                trusted_observability_missing_record_count
            ),
            "trusted_observability_observed_rate": summary.get(
                "trusted_observability_observed_rate", 0
            ),
            "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
            "trusted_observability_semantic_evidence_record_count": summary.get(
                "trusted_observability_semantic_evidence_record_count", 0
            ),
            "trusted_observability_review_action_distribution": distributions.get(
                "trusted_observability_review_action_distribution", {}
            ),
            "result_quality_feedback_record_count": result_quality_feedback_record_count,
            "result_quality_needs_review_record_count": result_quality_needs_review_record_count,
            "result_quality_review_action_record_count": (
                result_quality_review_action_record_count
            ),
            "result_quality_review_clear": result_quality_review_clear,
            "result_quality_warning_label_distribution": distributions.get(
                "result_quality_warning_label_distribution", {}
            ),
            "result_quality_review_action_distribution": distributions.get(
                "result_quality_review_action_distribution", {}
            ),
        }
        return RuntimeFeedbackBriefingRead(
            exported_at=datetime.now(UTC),
            current_stage=current_stage,
            stage_summary=stage_summary,
            blockers=blockers,
            next_actions=next_actions,
            recommended_commands=recommended_commands,
            metrics=metrics,
        )

    def build_handoff(
        self,
        dashboard_payload: dict[str, Any],
        training_pack_payload: dict[str, Any],
        briefing: RuntimeFeedbackBriefingRead,
    ) -> RuntimeFeedbackHandoffRead:
        summary = dashboard_payload.get("summary", {})
        training_summary = training_pack_payload.get("summary", {})
        operational_highlights: list[dict[str, str]] = []
        if int(summary.get("visualization_override_record_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "visualization_feedback",
                    "title": "图表偏好信号已沉淀",
                    "detail": (
                        "当前已有 "
                        f"{summary.get('visualization_override_record_count', 0)} "
                        "条图表切换反馈，可继续并入可视化偏好学习。"
                    ),
                    "target": "workbench",
                }
            )
        if int(summary.get("comment_count", 0) or 0) > 0:
            operational_highlights.append(
                {
                    "key": "comment_stream",
                    "title": "评论流已形成",
                    "detail": (
                        f"当前已有 {summary.get('comment_count', 0)} 条评论，"
                        "可继续用于修订样本和问题复盘。"
                    ),
                    "target": "audit",
                }
            )
        if bool(training_summary.get("ready_for_supervised_mix_tuning")):
            operational_highlights.append(
                {
                    "key": "supervised_mix_ready",
                    "title": "监督混合样本已达到最小门槛",
                    "detail": "当前可继续去训练准备页确认是否已经并入合并训练主线。",
                    "target": "training-ops",
                }
            )
        export_targets = [
            {
                "key": "share_md",
                "label": "运行反馈分享摘要",
                "path": "/api/runtime-feedback/export/share.md",
                "filename": "runtime-feedback-share-latest.md",
                "description": "适合作为运营同步、阶段复盘或训练前讨论的一页摘要。",
                "recommended_for": "status_sync,handoff",
            },
            {
                "key": "briefing_md",
                "label": "运行反馈简报 MD",
                "path": "/api/runtime-feedback/export/briefing.md",
                "filename": "runtime-feedback-briefing-latest.md",
                "description": "聚焦反馈阶段、阻塞项、下一步动作和推荐命令。",
                "recommended_for": "operations,review",
            },
            {
                "key": "handoff_json",
                "label": "运行反馈交接 JSON",
                "path": "/api/runtime-feedback/export/handoff",
                "filename": "runtime-feedback-handoff-latest.json",
                "description": "结构化反馈交接数据，适合自动化处理或二次分析。",
                "recommended_for": "integration,archive",
            },
            {
                "key": "handoff_md",
                "label": "运行反馈交接 MD",
                "path": "/api/runtime-feedback/export/handoff.md",
                "filename": "runtime-feedback-handoff-latest.md",
                "description": "适合交接给运营、训练准备或审计同学继续推进。",
                "recommended_for": "handoff,operations",
            },
            {
                "key": "archive_manifest",
                "label": "运行反馈归档清单",
                "path": "/api/runtime-feedback/export/archive-manifest",
                "filename": "runtime-feedback-archive-manifest-latest.json",
                "description": "说明反馈归档包里每个文件的用途和推荐阅读顺序。",
                "recommended_for": "handoff,archive",
            },
            {
                "key": "archive_zip",
                "label": "运行反馈归档 ZIP",
                "path": "/api/runtime-feedback/export/archive.zip",
                "filename": "runtime-feedback-latest.zip",
                "description": "打包分享摘要、交接单、反馈看板、训练候选包与归档清单。",
                "recommended_for": "archive,handoff",
            },
            {
                "key": "dashboard_json",
                "label": "反馈看板 JSON",
                "path": "/api/training-ops/export/runtime_feedback_dashboard",
                "filename": "runtime-feedback-dashboard-latest.json",
                "description": "适合查看有帮助率、提供方分布和最新评论。",
                "recommended_for": "dashboard,analysis",
            },
            {
                "key": "training_pack_json",
                "label": "反馈训练包 JSON",
                "path": "/api/training-ops/export/runtime_feedback_training_pack",
                "filename": "runtime-feedback-training-pack-latest.json",
                "description": "适合判断当前反馈资产是否已达到偏好或监督混合样本推进门槛。",
                "recommended_for": "training,analysis",
            },
            {
                "key": "runtime_feedback_gap_report",
                "label": "运行反馈缺口报告",
                "path": "/api/runtime-feedback/export/runtime_feedback_gap_report",
                "filename": "runtime-feedback-gap-report-latest.json",
                "description": "适合确认反馈、偏好、修订与可信观测的剩余缺口。",
                "recommended_for": "collection,release_gate",
            },
            {
                "key": "runtime_feedback_gap_queue_csv",
                "label": "运行反馈采集队列 CSV",
                "path": "/api/runtime-feedback/export/runtime_feedback_gap_queue_csv",
                "filename": "runtime-feedback-gap-report-latest.queue.csv",
                "description": "适合按优先级继续采集未覆盖 query session 的反馈。",
                "recommended_for": "collection,handoff",
            },
            {
                "key": "runtime_feedback_collection_workbook_csv",
                "label": "运行反馈采集 workbook CSV",
                "path": "/api/runtime-feedback/export/runtime_feedback_collection_workbook_csv",
                "filename": "runtime_feedback_collection_workbook.csv",
                "description": "适合运营同学直接补录有帮助、接受、偏好和修订信号。",
                "recommended_for": "collection,operations",
            },
            {
                "key": "runtime_feedback_collection_workbook_manifest",
                "label": "运行反馈采集 workbook manifest",
                "path": "/api/runtime-feedback/export/runtime_feedback_collection_workbook_manifest",
                "filename": "runtime_feedback_collection_workbook_manifest.json",
                "description": "适合确认采集 workbook 的候选数、待采集数和完成数。",
                "recommended_for": "collection,governance",
            },
        ]
        distributions = dashboard_payload.get("distributions", {})
        if not isinstance(distributions, dict):
            distributions = {}
        record_count = _safe_int(summary.get("record_count"))
        trusted_observability_observed_record_count = _safe_int(
            summary.get("trusted_observability_observed_record_count")
        )
        trusted_observability_missing_record_count = _trusted_observability_missing_count(
            summary,
            record_count=record_count,
            observed_record_count=trusted_observability_observed_record_count,
        )
        trusted_observability_coverage_clear = _trusted_observability_coverage_clear(
            summary,
            missing_record_count=trusted_observability_missing_record_count,
        )
        result_quality_feedback_record_count = _safe_int(
            summary.get("result_quality_feedback_record_count")
        )
        result_quality_needs_review_record_count = _safe_int(
            summary.get("result_quality_needs_review_record_count")
        )
        result_quality_review_action_record_count = _safe_int(
            summary.get("result_quality_review_action_record_count")
        )
        result_quality_review_clear = (
            bool(summary.get("result_quality_review_clear", True))
            and result_quality_needs_review_record_count == 0
        )
        trusted_observability_trace_failure_samples = [
            item.strip()
            for item in dashboard_payload.get("trusted_observability_trace_failure_samples", [])
            if isinstance(item, str) and item.strip()
        ]
        trusted_observability_trace_failure_record_count = max(
            _safe_int(summary.get("trusted_observability_trace_failure_record_count")),
            len(trusted_observability_trace_failure_samples),
        )
        evidence_summary = {
            "record_count": record_count,
            "helpful_rate": summary.get("helpful_rate", 0),
            "accepted_rate": summary.get("accepted_rate", 0),
            "preference_record_count": summary.get("preference_record_count", 0),
            "revision_record_count": training_summary.get("revision_record_count", 0),
            "supervised_mix_record_count": training_summary.get("supervised_mix_record_count", 0),
            "trusted_observability_observed_record_count": (
                trusted_observability_observed_record_count
            ),
            "trusted_observability_observed_rate": summary.get(
                "trusted_observability_observed_rate", 0
            ),
            "trusted_observability_missing_record_count": (
                trusted_observability_missing_record_count
            ),
            "trusted_observability_coverage_clear": trusted_observability_coverage_clear,
            "trusted_observability_semantic_evidence_record_count": summary.get(
                "trusted_observability_semantic_evidence_record_count", 0
            ),
            "trusted_observability_evidence_type_distribution": distributions.get(
                "trusted_observability_evidence_type_distribution", {}
            ),
            "trusted_observability_missing_evidence_distribution": distributions.get(
                "trusted_observability_missing_evidence_distribution", {}
            ),
            "trusted_observability_review_action_distribution": distributions.get(
                "trusted_observability_review_action_distribution", {}
            ),
            "trusted_observability_semantic_evidence_count_distribution": distributions.get(
                "trusted_observability_semantic_evidence_count_distribution", {}
            ),
            "trusted_observability_trace_failure_record_count": (
                trusted_observability_trace_failure_record_count
            ),
            "trusted_observability_trace_failure_samples": (
                trusted_observability_trace_failure_samples
            ),
            "result_quality_feedback_record_count": result_quality_feedback_record_count,
            "result_quality_needs_review_record_count": result_quality_needs_review_record_count,
            "result_quality_review_action_record_count": (
                result_quality_review_action_record_count
            ),
            "result_quality_review_clear": result_quality_review_clear,
            "result_quality_warning_code_distribution": distributions.get(
                "result_quality_warning_code_distribution", {}
            ),
            "result_quality_warning_label_distribution": distributions.get(
                "result_quality_warning_label_distribution", {}
            ),
            "result_quality_review_action_distribution": distributions.get(
                "result_quality_review_action_distribution", {}
            ),
            "failed_trace_stage_distribution": normalize_failure_stage_distribution(
                distributions.get("failed_trace_stage_distribution", {})
            ),
        }
        return RuntimeFeedbackHandoffRead(
            exported_at=datetime.now(UTC),
            briefing=briefing,
            operational_highlights=operational_highlights,
            export_targets=export_targets,
            evidence_summary=RuntimeFeedbackHandoffEvidenceSummaryRead.model_validate(
                evidence_summary
            ),
        )

    def artifact_path(self, key: str) -> Path:
        resolved = self.training_artifact_store.resolve(self.artifact_registry, key)
        if resolved is None:
            raise KeyError(f"运行反馈产物未注册: {key}")
        return resolved[1]

    def _existing_archive_artifact_entries(self, keys: tuple[str, ...]) -> dict[str, bytes]:
        entries: dict[str, bytes] = {}
        for key in keys:
            path = self.artifact_path(key)
            if path.exists():
                entries[path.name] = self.training_artifact_store.read_bytes(path)
        return entries
