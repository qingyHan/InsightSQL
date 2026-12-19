"""训练运营 guidance 单元测试。

覆盖 Training Ops 对运行反馈质量信号的决策提示，不依赖离线资产快照。
职责边界：验证 TrainingOps builder 如何汇总 release scorecard、runtime feedback 和训练准备度信号。
不覆盖真实报告生成命令、文件系统归档写入、远程模型预检和前端展示。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.application.operations.export_service import OperationalExportService
from app.application.operations.markdown_renderer import OperationalMarkdownRenderer
from app.application.training_ops import builder
from app.application.training_ops.dependencies import TrainingOpsBuilderDependencies
from app.application.training_ops.paths import TrainingOpsPaths


class _FakeTrainingArtifactStore:
    def __init__(self, payloads: dict[Path, dict[str, Any]]) -> None:
        self.payloads = payloads

    def read_json(self, path: Path) -> dict[str, Any]:
        return self.payloads.get(path, {"summary": {}})

    def read_summary(self, path: Path) -> dict[str, Any]:
        return self.read_json(path).get("summary", {})

    def snapshot_entry(
        self,
        key: str,
        label: str,
        path: Path,
        *,
        kind: str,
        download_prefix: str | None = None,
        include_markdown_download: bool = False,
    ) -> dict[str, Any]:
        return {
            "key": key,
            "label": label,
            "path": str(path),
            "kind": kind,
            "download_path": f"{download_prefix}/{path.name}" if download_prefix else "",
            "markdown_filename": path.with_suffix(".md").name if include_markdown_download else "",
        }

    def resolve_markdown_path(self, path: Path) -> Path:
        return path.with_suffix(".md")

    def read_bytes(self, path: Path) -> bytes:
        return b""


class _FakeOperationalExportService:
    def render_share_markdown(self, domain: str, briefing: Any, handoff: Any) -> str:
        return ""

    def build_archive_manifest(self, domain: str, briefing: Any, handoff: Any) -> dict[str, Any]:
        return {}

    def render_archive_readme(self, manifest: dict[str, Any]) -> str:
        return ""

    def render_briefing_markdown(self, domain: str, briefing: Any) -> str:
        return ""

    def render_handoff_markdown(self, domain: str, handoff: Any) -> str:
        return ""


class _FakeLLMDataPolicyService:
    def build_access_summary(self, logs: list[Any]) -> dict[str, Any]:
        return {"summary": {}}


def _handoff_evidence_summary(handoff: Any) -> dict[str, Any]:
    payload = handoff.evidence_summary.model_dump(mode="json")
    return payload if isinstance(payload, dict) else {}


def test_release_trusted_observability_summary_falls_back_to_safe_remote_status_fields() -> None:
    summary = builder._build_release_trusted_observability_summary(
        {
            "summary": {
                "runtime_feedback_model_backed_preflight_ready": False,
                "runtime_feedback_model_backed_preflight_backend_mode": "api",
                "runtime_feedback_model_backed_preflight_message": (
                    "远程 API 对话补全预检失败：HTTP 403。"
                ),
                "runtime_feedback_model_backed_preflight_remote_api_configured": True,
                "runtime_feedback_model_backed_preflight_remote_api_reachable": False,
                "runtime_feedback_model_backed_preflight_remote_api_error_code": 30001,
            },
            "operational_gates": {},
        }
    )

    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"]
        is True
    )
    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"]
        is False
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
        ]
        == 30001
    )
    assert not any(
        key.endswith("_remote_api_error_message")
        for key in summary
        if key.startswith(
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_"
        )
    )


def test_release_trusted_observability_summary_flattens_training_pack_gate() -> None:
    summary = builder._build_release_trusted_observability_summary(
        {
            "summary": {},
            "operational_gates": {
                "runtime_feedback_training_pack_trusted_observability": {
                    "status": "review",
                    "coverage_clear": False,
                    "missing_evidence_count": 3,
                    "evidence_type_distribution": {
                        "semantic_context": 5,
                        "trace_events": 5,
                    },
                    "missing_evidence_distribution": {
                        "sql_generation_provenance": 2,
                        "repair_attempts": 1,
                    },
                    "review_action_distribution": {
                        "fill_sql_generation_provenance": 2,
                        "fill_repair_attempts": 1,
                    },
                    "semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 5,
                    },
                    "trace_failure_record_count": 2,
                    "trace_failure_samples": [
                        "trace-pref / visualization / failed / 图表推荐失败",
                    ],
                    "message": "训练包可信观测缺失证据。",
                },
            },
        }
    )

    assert (
        summary[
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_status"
        ]
        == "review"
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear"
        ]
        is False
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count"
        ]
        == 3
    )
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] == {"semantic_context": 5, "trace_events": 5}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {"repair_attempts": 1, "sql_generation_provenance": 2}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {"fill_repair_attempts": 1, "fill_sql_generation_provenance": 2}
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] == {"semantic_matched_metric_count": 5}
    assert (
        summary[
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
        ]
        == 2
    )
    assert summary[
        "release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == ["trace-pref / visualization / failed / 图表推荐失败"]
    assert (
        summary[
            "release_scorecard_runtime_feedback_training_pack_trusted_observability_message"
        ]
        == "训练包可信观测缺失证据。"
    )


def _build_training_ops_dependencies(
    tmp_path: Path,
    payloads_by_key: dict[str, dict[str, Any]],
) -> TrainingOpsBuilderDependencies:
    reports = tmp_path / "reports"
    paths = TrainingOpsPaths(
        root=tmp_path,
        training_data_report=reports / "training-data.json",
        training_readiness_report=reports / "training-readiness.json",
        project_readiness_report=reports / "project-readiness.json",
        training_ops_refresh_report=reports / "training-ops-refresh.json",
        runtime_feedback_dashboard=reports / "runtime-feedback-dashboard.json",
        runtime_feedback_gap_report=reports / "runtime-feedback-gap.json",
        runtime_feedback_training_pack=reports / "runtime-feedback-training-pack.json",
        runtime_feedback_collection_workbook_manifest=reports
        / "runtime-feedback-collection-workbook.json",
        data_governance_report=reports / "data-governance.json",
        holdout_review_dashboard=reports / "holdout-review.json",
        holdout_gap_report=reports / "holdout-gap.json",
        training_execution_report=reports / "training-execution.json",
        release_scorecard_report=reports / "release-scorecard.json",
        insight_evidence_calibration_report=reports / "insight-evidence-calibration.json",
        model_route_calibration_report=reports / "model-route-calibration.json",
    )
    report_paths = paths.report_paths
    payloads = {
        path: payloads_by_key.get(key, {"summary": {}})
        for key, (_label, path) in report_paths.items()
    }
    return TrainingOpsBuilderDependencies(
        paths=paths,
        report_paths=report_paths,
        training_artifact_store=_FakeTrainingArtifactStore(payloads),
        operational_export_service=_FakeOperationalExportService(),
        llm_data_policy_service=_FakeLLMDataPolicyService(),
    )


def _base_payload() -> dict:
    return {
        "summary": {
            "system_verify_ok": True,
            "missing_required_modules": [],
            "adapter_fallback_case_count": 0,
            "latest_training_execution_confirmed": True,
            "real_holdout_pending_count": 0,
            "real_holdout_historical_pending_count": 0,
            "real_holdout_current_review_pool_available": True,
            "demo_holdout_pending_count": 0,
            "real_holdout_performance_available": True,
            "demo_holdout_performance_available": True,
            "real_holdout_target_gap": 0,
            "demo_holdout_target_gap": 0,
            "real_holdout_source_gap": 0,
            "demo_holdout_source_gap": 0,
            "real_holdout_source_sufficient": True,
            "demo_holdout_source_sufficient": True,
            "real_holdout_duplicate_question_count": 0,
            "demo_holdout_duplicate_question_count": 0,
            "real_holdout_context_bound_unique_question_count": 0,
            "real_holdout_standalone_ready_unique_question_count": 10,
            "real_holdout_standalone_ready_source_gap": 0,
            "real_holdout_cleanup_queue_pending_count": 0,
            "real_holdout_cleanup_suggested_resolved_count": 0,
            "real_holdout_cleanup_suggested_excluded_count": 0,
            "real_holdout_sync_conflict_overlap_count": 0,
            "real_holdout_sync_orphaned_review_count": 0,
            "real_holdout_unarchived_orphaned_review_count": 0,
            "real_holdout_orphaned_review_archive_clear": True,
            "real_placeholder_resolution_pending_count": 0,
            "model_backed_unique_question_count": 20,
            "insight_evidence_calibration_case_count": 5,
            "insight_evidence_calibration_pass_rate": 1.0,
            "llm_policy_block_event_count": 0,
            "llm_policy_warn_event_count": 0,
            "model_route_calibration_case_count": 5,
            "runtime_feedback_record_count": 50,
            "runtime_feedback_remaining_record_count": 0,
            "runtime_feedback_remaining_preference_count": 0,
            "runtime_feedback_remaining_revision_count": 0,
            "runtime_feedback_remaining_model_backed_record_count": 0,
            "runtime_feedback_coverage_rate": 0.5,
            "runtime_feedback_model_backed_uncovered_session_count": 0,
            "runtime_feedback_model_backed_record_count": 10,
            "runtime_feedback_provider_mix_ready": True,
            "combined_record_count": 40,
            "ready_for_training": True,
        }
}


def _training_ops_display_text(briefing: Any, handoff: Any) -> str:
    fragments: list[str] = []
    for item in briefing.stage_summary:
        fragments.extend(
            str(item.get(field, ""))
            for field in ("label", "detail", "value")
            if item.get(field)
        )
    for item in handoff.operational_highlights:
        fragments.extend(
            str(item.get(field, ""))
            for field in ("title", "detail")
            if item.get(field)
        )
    return "\n".join(fragments)


def test_training_ops_briefing_and_handoff_use_human_display_language() -> None:
    payload = _base_payload()
    payload["summary"].update(
        {
            "ready_for_training": False,
            "combined_record_count": 8,
            "system_verify_ok": False,
            "adapter_fallback_case_count": 2,
            "latest_training_execution_confirmed": False,
            "real_holdout_pending_count": 3,
            "real_holdout_historical_pending_count": 1,
            "demo_holdout_pending_count": 2,
            "real_holdout_cleanup_queue_count": 4,
            "real_holdout_sync_conflict_overlap_count": 1,
            "runtime_feedback_remaining_record_count": 5,
            "runtime_feedback_remaining_preference_count": 2,
            "runtime_feedback_remaining_revision_count": 1,
            "runtime_feedback_remaining_model_backed_record_count": 3,
            "runtime_feedback_model_backed_record_count": 0,
            "runtime_feedback_provider_mix_ready": False,
            "model_route_fallback_case_count": 2,
            "latest_training_run_label": "combined_smoke_dlcv",
            "latest_training_global_step": 7,
        }
    )
    payload["guidance"] = builder._derive_guidance(payload)
    payload["reports"] = {}

    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)
    display_text = _training_ops_display_text(briefing, handoff)

    assert "反馈记录 5 / 偏好样本 2 / 修订样本 1 / 模型驱动样本 3" in display_text
    assert "适配器仍有回退" in display_text
    assert "路由评分阈值与回退决策矩阵" in display_text
    for fragment in (
        "preference",
        "revision",
        "model-backed",
        "fallback",
        "standalone-ready",
        "sync conflict",
        "statement-to-evidence",
        "route score",
        "not confirmed",
        "confirmed",
        "records ",
    ):
        assert fragment not in display_text


def test_training_ops_briefing_humanizes_external_guidance_payload() -> None:
    payload = _base_payload()
    payload["guidance"] = {
        "severity": "warning",
        "blockers": [
            "runtime feedback artifacts still require project readiness revision."
        ],
        "next_steps": [
            "Refresh training ops and project readiness after runtime feedback revision."
        ],
        "recommended_commands": [
            {
                "label": "Refresh runtime feedback readiness",
                "command": "make refresh-runtime-feedback-assets",
                "reason": "project readiness still depends on runtime feedback revision.",
            }
        ],
    }
    payload["reports"] = {}

    briefing = builder.build_briefing(payload)
    human_text = "\n".join(
        [
            *(str(item.get("description", "")) for item in briefing.blockers),
            *(str(item.get("reason", "")) for item in briefing.next_actions),
            *(
                f"{item.get('label', '')}\n{item.get('reason', '')}"
                for item in briefing.recommended_commands
            ),
        ]
    )

    assert "运行反馈" in human_text
    assert "项目就绪报告" in human_text
    assert "训练运营" in human_text
    assert "修订反馈" in human_text
    assert "runtime feedback" not in human_text
    assert "project readiness" not in human_text
    assert "training ops" not in human_text
    assert "revision" not in human_text
    assert "readiness" not in human_text


def test_training_ops_guidance_does_not_block_uncovered_model_sessions_after_target_met() -> None:
    payload = _base_payload()
    payload["summary"]["runtime_feedback_model_backed_uncovered_session_count"] = 30

    guidance = builder._derive_guidance(payload)

    assert not any("模型驱动会话没有反馈" in item for item in guidance["blockers"])


def test_training_ops_guidance_does_not_block_when_orphaned_reviews_are_archived() -> None:
    payload = _base_payload()
    payload["summary"]["real_holdout_sync_orphaned_review_count"] = 5
    payload["summary"]["real_holdout_unarchived_orphaned_review_count"] = 0
    payload["summary"]["real_holdout_orphaned_review_archive_clear"] = True

    guidance = builder._derive_guidance(payload)

    assert not any("历史审核记录已脱离当前候选池" in item for item in guidance["blockers"])


def test_training_ops_guidance_uses_project_uv_full_verify_command() -> None:
    payload = _base_payload()
    payload["summary"]["system_verify_ok"] = False

    guidance = builder._derive_guidance(payload)
    commands = [item["command"] for item in guidance["recommended_commands"]]

    assert not [command for command in commands if "conda run" in command]
    assert (
        "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
        "uv run --project apps/api python tools/dev/full_verify.py"
    ) in commands


def test_training_ops_guidance_inherits_release_scorecard_recommended_actions(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_data_report": {"summary": {"combined_record_count": 40}},
            "training_readiness_report": {
                "summary": {
                    "ready_for_training": True,
                    "latest_training_execution_confirmed": True,
                    "adapter_fallback_case_count": 0,
                    "missing_required_modules": [],
                }
            },
            "project_readiness_report": {"summary": {"system_verify_ok": True}},
            "runtime_feedback_dashboard": {
                "summary": {
                    "record_count": 55,
                    "remaining_record_count": 0,
                    "remaining_preference_count": 0,
                    "remaining_revision_count": 0,
                    "remaining_model_backed_record_count": 10,
                    "model_backed_feedback_record_count": 0,
                    "target_model_backed_record_count": 10,
                    "provider_mix_ready": False,
                }
            },
            "runtime_feedback_gap_report": {
                "summary": {"feedback_coverage_rate": 1.0},
                "blockers": [],
            },
            "holdout_review_dashboard": {
                "summary": {"real_pending_count": 0, "demo_pending_count": 0}
            },
            "holdout_gap_report": {
                "summary": {
                    "real_remaining_to_target": 35,
                    "real_target_count": 40,
                    "real_source_gap": 35,
                    "real_source_sufficient": False,
                    "demo_remaining_to_target": 0,
                    "demo_source_sufficient": True,
                    "model_backed_unique_question_count": 5,
                    "real_standalone_ready_unique_question_count": 5,
                    "real_standalone_ready_source_gap": 35,
                }
            },
            "insight_evidence_calibration_report": {
                "summary": {"case_count": 5, "pass_rate": 1.0}
            },
            "model_route_calibration_report": {"summary": {"case_count": 5}},
            "release_scorecard_report": {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 6,
                    "review_note_count": 4,
                    "real_holdout_performance_available": True,
                    "demo_holdout_performance_available": True,
                    "latest_training_execution_confirmed": True,
                },
                "recommended_actions": [
                    {
                        "label": "启动本地模型服务",
                        "command": "make start-local-llm-vllm",
                        "reason": (
                            "当前本地/API 路由预检显示本地模型服务不可达；"
                            "该 Make 目标调用 tools/dev/run_local_llm_vllm.sh。"
                        ),
                    },
                    {
                        "label": "验证本地模型服务",
                        "command": "make verify-local-llm",
                        "reason": (
                            "本地服务启动后运行 tools/dev/verify_local_llm.sh，"
                            "确认完整本地模型查询探测链路可用。"
                        ),
                    },
                    {
                        "label": "修复模型驱动运行预检",
                        "command": (
                            "INSIGHTSQL_LLM_BACKEND=api PYTHONDONTWRITEBYTECODE=1 "
                            "PYTHONPATH=apps/api:. uv run --project apps/api python "
                            "-m evaluation.workflows.refresh_training_ops_assets"
                        ),
                        "reason": (
                            "先修复 model-backed provider 可达性并刷新 training ops / "
                            "release scorecard 预检证据；当前状态：远程 API chat completions "
                            "预检失败：HTTP 403。"
                        ),
                    },
                    {
                        "label": "采集模型驱动运行反馈",
                        "command": (
                            "INSIGHTSQL_LLM_BACKEND=api PYTHONDONTWRITEBYTECODE=1 "
                            "PYTHONPATH=apps/api:. uv run --project apps/api python "
                            "tools/dev/run_runtime_feedback_smoke.py --target-records 10 "
                            "--negative-records 3 --require-model-backed --refresh-assets"
                        ),
                        "reason": (
                            "需先修复 model-backed runtime 预检，再执行该 model-backed "
                            "采集动作；刷新 runtime feedback、training ops 与 release scorecard。"
                        ),
                    },
                    {
                        "label": "补录真实派生候选问题",
                        "command": "EDIT configs/evaluation/real_holdout_derived_candidates.json",
                        "reason": (
                            "必须记录 metadata.derived_from_session_id、"
                            "metadata.derived_from_candidate_id 或 "
                            "metadata.derived_from_question，并标注 metadata.derivation_kind；"
                            "metadata.provider 或 metadata.model_backed 必须证明模型驱动来源。"
                        ),
                    },
                ],
            },
        },
    )

    payload = builder.build_payload(dependencies)

    commands = payload["guidance"]["recommended_commands"]
    labels = [item["label"] for item in commands]
    assert "启动本地模型服务" in labels
    assert "验证本地模型服务" in labels
    assert "修复模型驱动运行预检" in labels
    assert "采集模型驱动运行反馈" in labels
    assert labels.index("启动本地模型服务") < labels.index("验证本地模型服务")
    assert labels.index("验证本地模型服务") < labels.index("修复模型驱动运行预检")
    assert labels.index("修复模型驱动运行预检") < labels.index("采集模型驱动运行反馈")
    start_local_action = next(
        item for item in commands if item["label"] == "启动本地模型服务"
    )
    verify_local_action = next(
        item for item in commands if item["label"] == "验证本地模型服务"
    )
    preflight_action = next(
        item for item in commands if item["label"] == "修复模型驱动运行预检"
    )
    collection_action = next(
        item for item in commands if item["label"] == "采集模型驱动运行反馈"
    )
    derived_action = next(
        item for item in commands if item["label"] == "补录真实派生候选问题"
    )
    assert start_local_action["command"] == "make start-local-llm-vllm"
    assert verify_local_action["command"] == "make verify-local-llm"
    assert "evaluation.workflows.refresh_training_ops_assets" in preflight_action["command"]
    assert "--require-model-backed" in collection_action["command"]
    inherited_text = "\n".join(
        [
            preflight_action["reason"],
            collection_action["reason"],
            derived_action["reason"],
        ]
    )
    assert "模型驱动供应商" in inherited_text
    assert "训练运营" in inherited_text
    assert "发布评分卡" in inherited_text
    assert "metadata.derived_from_session_id" in inherited_text
    assert "metadata.derived_from_candidate_id" in inherited_text
    assert "metadata.derived_from_question" in inherited_text
    assert "metadata.derivation_kind" in inherited_text
    assert "metadata.provider" in inherited_text
    assert "metadata.model_backed" in inherited_text
    assert "metadata.derived_from_会话_id" not in inherited_text
    assert "model-backed" not in inherited_text
    assert "training ops" not in inherited_text
    assert "release scorecard" not in inherited_text


def test_training_ops_guidance_blocks_when_orphaned_reviews_are_unarchived() -> None:
    payload = _base_payload()
    payload["summary"]["real_holdout_sync_orphaned_review_count"] = 5
    payload["summary"]["real_holdout_unarchived_orphaned_review_count"] = 2
    payload["summary"]["real_holdout_orphaned_review_archive_clear"] = False

    guidance = builder._derive_guidance(payload)

    assert any("历史审核记录已脱离当前候选池" in item for item in guidance["blockers"])


def test_training_ops_guidance_humanizes_release_blocker_language() -> None:
    payload = _base_payload()
    summary = payload["summary"]
    summary.update(
        {
            "real_holdout_performance_available": False,
            "demo_holdout_performance_available": False,
            "real_holdout_target_gap": 40,
            "demo_holdout_target_gap": 5,
            "real_holdout_source_gap": 35,
            "demo_holdout_source_gap": 5,
            "real_holdout_source_sufficient": False,
            "demo_holdout_source_sufficient": False,
            "real_holdout_duplicate_question_count": 2,
            "demo_holdout_duplicate_question_count": 1,
            "real_holdout_context_bound_unique_question_count": 3,
            "real_holdout_standalone_ready_unique_question_count": 0,
            "real_holdout_standalone_ready_source_gap": 40,
            "real_holdout_cleanup_queue_pending_count": 4,
            "real_holdout_cleanup_suggested_resolved_count": 2,
            "real_holdout_cleanup_suggested_excluded_count": 1,
            "real_holdout_sync_conflict_overlap_count": 2,
            "real_holdout_unarchived_orphaned_review_count": 1,
            "real_holdout_orphaned_review_archive_clear": False,
            "real_placeholder_resolution_pending_count": 3,
            "model_backed_unique_question_count": 5,
            "runtime_feedback_remaining_record_count": 3,
            "runtime_feedback_remaining_preference_count": 2,
            "runtime_feedback_remaining_revision_count": 1,
            "runtime_feedback_remaining_model_backed_record_count": 7,
            "runtime_feedback_model_backed_uncovered_session_count": 2,
            "runtime_feedback_model_backed_record_count": 3,
            "runtime_feedback_provider_mix_ready": False,
            "combined_record_count": 0,
            "model_route_calibration_case_count": 0,
        }
    )

    guidance = builder._derive_guidance(payload)
    human_text = "\n".join(
        [
            *guidance["blockers"],
            *guidance["next_steps"],
            *[
                str(command.get("label", "")) + "\n" + str(command.get("reason", ""))
                for command in guidance["recommended_commands"]
            ],
        ]
    )

    assert "真实留出集" in human_text
    assert "模型驱动" in human_text
    assert "独立可用" in human_text
    assert "反馈记录还差 3" in human_text
    assert "偏好反馈还差 2" in human_text
    assert "修订反馈还差 1" in human_text
    forbidden_fragments = [
        "feedback 还差",
        "real holdout",
        "demo holdout",
        "source pool",
        "model-backed",
        "heuristic",
        "standalone-ready",
        "cleanup queue",
        "sync conflict",
        "approved_count",
        "runtime feedback",
        "preference",
        "revision",
        "synthetic regression",
        "route score",
        "fallback",
        "demo_enterprise",
        "statement-to-evidence",
        " 报告 报告",
    ]
    for fragment in forbidden_fragments:
        assert fragment not in human_text


def test_training_ops_payload_surfaces_collection_workbook_planned_counts(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {"summary": _base_payload()["summary"]},
            "runtime_feedback_collection_workbook_manifest": {
                "planned_feedback_record_count": 44,
                "planned_preference_label_count": 4,
                "planned_revision_label_count": 9,
                "collection_plan": {
                    "remaining_record_count": 44,
                    "remaining_preference_count": 4,
                    "remaining_revision_count": 9,
                    "queued_session_candidate_count": 47,
                    "requires_new_sessions": False,
                },
            },
        },
    )

    payload = builder.build_payload(dependencies)

    assert (
        payload["summary"][
            "release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count"
        ]
        == 44
    )
    assert (
        payload["summary"][
            "release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count"
        ]
        == 4
    )
    assert (
        payload["summary"][
            "release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count"
        ]
        == 9
    )


def test_training_ops_payload_surfaces_missing_training_execution_evidence_state(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    **_base_payload()["summary"],
                    "latest_training_execution_confirmed": False,
                }
            },
            "release_scorecard_report": {
                "summary": {
                    "latest_training_execution_state_observed": False,
                    "latest_training_execution_evidence_observed": False,
                    "latest_training_execution_confirmed": False,
                }
            },
        },
    )

    payload = builder.build_payload(dependencies)

    assert payload["summary"]["latest_training_execution_evidence_observed"] is False
    assert payload["summary"]["latest_training_execution_confirmed"] is False
    assert any("未记录真实训练执行证据状态" in item for item in payload["guidance"]["blockers"])
    assert not any("latest_training_execution_confirmed" in item for item in payload["guidance"]["blockers"])


def test_training_ops_payload_separates_training_execution_state_from_evidence(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    **_base_payload()["summary"],
                    "latest_training_execution_confirmed": False,
                }
            },
            "release_scorecard_report": {
                "summary": {
                    "latest_training_execution_state_observed": True,
                    "latest_training_execution_evidence_observed": False,
                    "latest_training_execution_confirmed": False,
                }
            },
        },
    )

    payload = builder.build_payload(dependencies)

    assert payload["summary"]["latest_training_execution_state_observed"] is True
    assert payload["summary"]["latest_training_execution_evidence_observed"] is False
    assert payload["summary"]["latest_training_execution_confirmed"] is False
    assert any("还没有纳入就绪报告的真实训练执行证据" in item for item in payload["guidance"]["blockers"])
    assert not any("readiness" in item for item in payload["guidance"]["blockers"])
    assert not any("未记录真实训练执行证据状态" in item for item in payload["guidance"]["blockers"])


def test_training_ops_guidance_blocks_tuning_when_result_quality_needs_review() -> None:
    payload = _base_payload()
    payload["summary"]["runtime_feedback_result_quality_feedback_record_count"] = 4
    payload["summary"]["runtime_feedback_result_quality_needs_review_record_count"] = 3
    payload["summary"]["runtime_feedback_result_quality_review_action_record_count"] = 2

    guidance = builder._derive_guidance(payload)

    assert any("结果质量" in item and "3 条" in item for item in guidance["blockers"])
    assert guidance["blocker_count"] == len(guidance["blockers"])
    assert guidance["readiness_score"] < 100
    assert any("结果质量" in item for item in guidance["next_steps"])
    assert any(
        item["command"] == "GET /api/runtime-feedback/dashboard"
        for item in guidance["recommended_commands"]
    )


def test_training_ops_payload_gates_runtime_feedback_ready_on_result_quality_review(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                    "runtime_feedback_preference_skipped_result_quality_needs_review_count": 1,
                    "runtime_feedback_revision_skipped_result_quality_needs_review_count": 2,
                    "runtime_feedback_skipped_result_quality_needs_review_count": 3,
                    "runtime_feedback_trusted_observability_evidence_type_distribution": {
                        "repair_attempts": 1,
                        "semantic_context": 5,
                    },
                    "runtime_feedback_trusted_observability_missing_evidence_distribution": {
                        "repair_attempts": 2,
                        "safety_decisions": 1,
                    },
                    "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_dimension_count": 2,
                        "semantic_matched_metric_count": 4,
                    },
                    "runtime_feedback_trusted_observability_trace_failure_record_count": 2,
                    "runtime_feedback_trusted_observability_trace_failure_samples": [
                        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
                        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
                    ],
                    "runtime_feedback_skipped_result_quality_trace_failure_record_count": 2,
                    "runtime_feedback_skipped_result_quality_trace_failure_samples": [
                        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
                        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
                    ],
                }
            },
            "runtime_feedback_dashboard": {
                "summary": {
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 2,
                    "result_quality_review_action_record_count": 1,
                    "trusted_observability_observed_record_count": 4,
                    "trusted_observability_observed_rate": 0.8,
                },
                "distributions": {
                    "trusted_observability_evidence_type_distribution": {
                        "semantic_context": 2,
                        "trace_events": 4,
                    },
                    "trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 3,
                        "semantic_schema_warning_count": 1,
                    },
                },
            },
        },
    )

    payload = builder.build_payload(dependencies)
    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)

    summary = payload["summary"]
    assert summary["runtime_feedback_training_pack_ready_for_tuning"] is True
    assert summary["runtime_feedback_provider_mix_ready"] is True
    assert summary["runtime_feedback_result_quality_feedback_record_count"] == 5
    assert summary["runtime_feedback_result_quality_needs_review_record_count"] == 2
    assert summary["runtime_feedback_result_quality_review_action_record_count"] == 1
    assert summary["runtime_feedback_trusted_observability_observed_record_count"] == 4
    assert summary["runtime_feedback_trusted_observability_observed_rate"] == 0.8
    assert summary[
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "semantic_context": 2,
        "trace_events": 4,
    }
    assert summary[
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 3,
        "semantic_schema_warning_count": 1,
    }
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] == {
        "repair_attempts": 1,
        "semantic_context": 5,
    }
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
    }
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_dimension_count": 2,
        "semantic_matched_metric_count": 4,
    }
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
    ] == 2
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert summary["runtime_feedback_skipped_result_quality_trace_failure_record_count"] == 2
    assert summary["runtime_feedback_skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    assert summary["runtime_feedback_result_quality_review_clear"] is False
    assert summary["runtime_feedback_preference_skipped_result_quality_needs_review_count"] == 1
    assert summary["runtime_feedback_revision_skipped_result_quality_needs_review_count"] == 2
    assert summary["runtime_feedback_skipped_result_quality_needs_review_count"] == 3
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    assert briefing.metrics[
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "semantic_context": 2,
        "trace_events": 4,
    }
    assert briefing.metrics[
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 3,
        "semantic_schema_warning_count": 1,
    }
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] == {
        "repair_attempts": 1,
        "semantic_context": 5,
    }
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
    }
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_dimension_count": 2,
        "semantic_matched_metric_count": 4,
    }
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
    ] == 2
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert briefing.metrics[
        "runtime_feedback_skipped_result_quality_trace_failure_record_count"
    ] == 2
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "semantic_context": 2,
        "trace_events": 4,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 3,
        "semantic_schema_warning_count": 1,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_evidence_type_distribution"
    ] == {
        "repair_attempts": 1,
        "semantic_context": 5,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_dimension_count": 2,
        "semantic_matched_metric_count": 4,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_record_count"
    ] == 2
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_trace_failure_samples"
    ] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_skipped_result_quality_trace_failure_samples"
    ] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    export_service = OperationalExportService()
    share_markdown = export_service.render_share_markdown("training_ops", briefing, handoff)
    assert "适配器回退：0" in share_markdown
    assert "adapter fallback" not in share_markdown
    assert "训练包失败轨迹样本：2 条" in share_markdown
    assert "隔离失败轨迹样本：2 条" in share_markdown
    manifest = export_service.build_archive_manifest("training_ops", briefing, handoff)
    manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}
    assert manifest_summary_items["适配器回退"] == 0
    assert manifest_summary_items["训练包失败轨迹样本"] == "2 条"
    assert manifest_summary_items["隔离失败轨迹样本"] == "2 条"
    archive_readme = export_service.render_archive_readme(manifest)
    assert "训练包失败轨迹样本：2 条" in archive_readme
    assert "隔离失败轨迹样本：2 条" in archive_readme


def test_training_ops_payload_gates_runtime_feedback_ready_on_gap_trusted_observability(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                }
            },
            "runtime_feedback_dashboard": {
                "summary": {
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 3,
                    "trusted_observability_observed_record_count": 50,
                    "trusted_observability_observed_rate": 1.0,
                }
            },
            "runtime_feedback_gap_report": {
                "summary": {
                    "feedback_coverage_rate": 1.0,
                    "model_backed_uncovered_session_count": 0,
                    "trusted_observability_observed_record_count": 48,
                    "trusted_observability_missing_record_count": 2,
                    "trusted_observability_observed_rate": 0.96,
                    "trusted_observability_coverage_clear": False,
                    "trusted_observability_evidence_type_distribution": {
                        "semantic_context": 48,
                        "trace_events": 48,
                    },
                    "trusted_observability_missing_evidence_distribution": {
                        "repair_attempts": 2,
                        "sql_generation_provenance": 2,
                    },
                    "trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 48,
                        "semantic_schema_warning_count": 2,
                    },
                }
            },
        },
    )

    payload = builder.build_payload(dependencies)
    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)

    summary = payload["summary"]
    assert summary["runtime_feedback_trusted_observability_observed_record_count"] == 48
    assert summary["runtime_feedback_trusted_observability_missing_record_count"] == 2
    assert summary["runtime_feedback_trusted_observability_observed_rate"] == 0.96
    assert summary["runtime_feedback_trusted_observability_coverage_clear"] is False
    assert summary[
        "runtime_feedback_trusted_observability_evidence_type_distribution"
    ] == {
        "semantic_context": 48,
        "trace_events": 48,
    }
    assert summary[
        "runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "sql_generation_provenance": 2,
    }
    assert summary[
        "runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
    ] == {
        "semantic_matched_metric_count": 48,
        "semantic_schema_warning_count": 2,
    }
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    assert any("可信观测" in item and "2 条" in item for item in payload["guidance"]["blockers"])
    assert any(
        item["command"] == "GET /api/training-ops/export/runtime_feedback_gap_report"
        for item in payload["guidance"]["recommended_commands"]
    )
    assert (
        briefing.metrics["runtime_feedback_trusted_observability_missing_record_count"]
        == 2
    )
    assert (
        briefing.metrics["runtime_feedback_trusted_observability_coverage_clear"]
        is False
    )
    assert (
        _handoff_evidence_summary(handoff)["runtime_feedback_trusted_observability_missing_record_count"]
        == 2
    )
    assert (
        _handoff_evidence_summary(handoff)["runtime_feedback_trusted_observability_coverage_clear"]
        is False
    )
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_trusted_observability_missing_evidence_distribution"
    ] == {
        "repair_attempts": 2,
        "sql_generation_provenance": 2,
    }


def test_training_ops_payload_gates_runtime_feedback_ready_on_training_pack_trusted_observability(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                    "runtime_feedback_trusted_observability_coverage_clear": False,
                    "runtime_feedback_trusted_observability_evidence_type_distribution": {
                        "semantic_context": 20,
                        "trace_events": 20,
                    },
                    "runtime_feedback_trusted_observability_missing_evidence_distribution": {
                        "sql_generation_provenance": 2,
                    },
                    "runtime_feedback_trusted_observability_review_action_distribution": {
                        "fill_sql_generation_provenance": 2,
                    },
                    "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_metric_count": 20,
                    },
                }
            },
            "runtime_feedback_dashboard": {
                "summary": {
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "record_count": 50,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 3,
                }
            },
            "runtime_feedback_gap_report": {
                "summary": {
                    "feedback_coverage_rate": 1.0,
                    "model_backed_uncovered_session_count": 0,
                    "trusted_observability_observed_record_count": 50,
                    "trusted_observability_missing_record_count": 0,
                    "trusted_observability_observed_rate": 1.0,
                    "trusted_observability_coverage_clear": True,
                }
            },
        },
    )

    payload = builder.build_payload(dependencies)
    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)

    summary = payload["summary"]
    assert summary["runtime_feedback_trusted_observability_coverage_clear"] is True
    assert summary["runtime_feedback_training_pack_trusted_observability_coverage_clear"] is False
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution"
    ] == {
        "sql_generation_provenance": 2,
    }
    assert summary[
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {
        "fill_sql_generation_provenance": 2,
    }
    assert summary["runtime_feedback_ready_for_operational_tuning"] is True
    assert summary["runtime_feedback_ready_for_tuning"] is False
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_coverage_clear"
    ] is False
    assert briefing.metrics[
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {
        "fill_sql_generation_provenance": 2,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_coverage_clear"
    ] is False
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_training_pack_trusted_observability_review_action_distribution"
    ] == {
        "fill_sql_generation_provenance": 2,
    }
    assert any(
        "训练包" in item and "可信观测" in item for item in payload["guidance"]["blockers"]
    )
    guidance_text = "\n".join(
        [
            *payload["guidance"]["blockers"],
            *payload["guidance"]["next_steps"],
            *[
                str(command.get("reason", ""))
                for command in payload["guidance"]["recommended_commands"]
            ],
        ]
    )
    assert "修订训练" in guidance_text
    assert "监督混合训练" in guidance_text
    assert "revision tuning" not in guidance_text
    assert "supervised mix tuning" not in guidance_text
    assert "preference/revision" not in guidance_text
    assert any(
        item["command"]
        == (
            "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
            "uv run --project apps/api python "
            "-m modeling.training.package_runtime_feedback_training_pack"
        )
        for item in payload["guidance"]["recommended_commands"]
    )
    assert not [
        item["command"]
        for item in payload["guidance"]["recommended_commands"]
        if ".venv/bin/python" in item["command"]
    ]
    assert any(
        item["key"] == "runtime_feedback_training_pack_trusted_observability_gap"
        for item in handoff.operational_highlights
    )
    export_service = OperationalExportService()
    share_markdown = export_service.render_share_markdown("training_ops", briefing, handoff)
    assert "训练包可信准入：需复核 (2 条)" in share_markdown
    assert "训练包可信审查动作：补齐 SQL 生成证据: 2" in share_markdown
    assert "fill_sql_generation_provenance: 2" not in share_markdown
    manifest = export_service.build_archive_manifest("training_ops", briefing, handoff)
    manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}
    assert manifest_summary_items["训练包可信准入"] == "需复核 (2 条)"
    assert manifest_summary_items["训练包可信审查动作"] == "补齐 SQL 生成证据: 2"
    archive_readme = export_service.render_archive_readme(manifest)
    assert "训练包可信准入：需复核 (2 条)" in archive_readme
    assert "训练包可信审查动作：补齐 SQL 生成证据: 2" in archive_readme
    assert "fill_sql_generation_provenance: 2" not in archive_readme


def test_training_ops_payload_surfaces_runtime_feedback_collection_gap(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                    "runtime_feedback_trusted_observability_coverage_clear": True,
                }
            },
            "runtime_feedback_dashboard": {
                "summary": {
                    "record_count": 50,
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 0,
                    "trusted_observability_observed_record_count": 50,
                    "trusted_observability_observed_rate": 1.0,
                }
            },
            "runtime_feedback_gap_report": {
                "summary": {
                    "trusted_observability_observed_record_count": 50,
                    "trusted_observability_missing_record_count": 0,
                    "trusted_observability_observed_rate": 1.0,
                    "trusted_observability_coverage_clear": True,
                },
                "blockers": [
                    "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                    "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                ],
            },
            "release_scorecard_report": {
                "summary": {
                    "scorecard_status": "attention",
                    "blocker_count": 2,
                    "review_note_count": 0,
                },
                "operational_gates": {
                    "runtime_feedback_collection_gap": {
                        "status": "review",
                        "blocker_count": 2,
                        "blockers": [
                            "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
                            "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
                        ],
                        "message": "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。",
                    }
                },
            },
        },
    )

    payload = builder.build_payload(dependencies)
    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)

    summary = payload["summary"]
    assert summary["runtime_feedback_gap_blocker_count"] == 2
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    assert summary["release_scorecard_runtime_feedback_collection_gap_status"] == "review"
    assert summary["release_scorecard_runtime_feedback_collection_gap_blocker_count"] == 2
    expected_release_collection_gap_blockers = [
        "运行反馈目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "偏好反馈目标为 10 条，当前仅 1 条，仍缺 9 条。",
    ]
    assert (
        summary["release_scorecard_runtime_feedback_collection_gap_blockers"]
        == expected_release_collection_gap_blockers
    )
    serialized_summary = repr(summary)
    assert "runtime feedback 目标" not in serialized_summary
    assert "preference 目标" not in serialized_summary
    assert (
        briefing.metrics["release_scorecard_runtime_feedback_collection_gap_blocker_count"]
        == 2
    )
    assert any("运行反馈采集缺口" in item["title"] for item in handoff.operational_highlights)
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_collection_gap_blocker_count"
        ]
        == 2
    )
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_collection_gap_blockers"
        ]
        == expected_release_collection_gap_blockers
    )


def test_training_ops_payload_prefers_release_preflight_gate_over_stale_summary(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "release_scorecard_report": {
                "summary": {
                    "runtime_feedback_model_backed_preflight_ready": False,
                    "runtime_feedback_model_backed_preflight_backend_mode": "heuristic",
                    "runtime_feedback_model_backed_preflight_message": (
                        "当前 INSIGHTSQL_LLM_BACKEND 为 heuristic，不能采集 model-backed feedback。"
                    ),
                },
                "operational_gates": {
                    "training_runtime_preflight": {
                        "status": "review",
                        "ok": False,
                        "reason": "missing_executable",
                        "executable": "conda",
                        "message": "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。",
                        "remediation_hint": (
                            "训练 Python 命令缺少可执行文件 `conda`；请安装 conda、"
                            "或设置 DLCV_PYTHON 指向可用 Python 命令后重新刷新训练运营资产。"
                        ),
                    },
                    "runtime_feedback_model_backed_preflight": {
                        "status": "review",
                        "ready": False,
                        "backend_mode": "api",
                        "remote_api_configured": True,
                        "remote_api_host": "api.example.test",
                        "remote_api_base_path": "/v1",
                        "remote_api_model": "provider/model-a",
                        "remote_api_chat_path": "/chat/completions",
                        "remote_api_http_status_code": 403,
                        "remote_api_error_code": 30001,
                        "remote_api_error_message": "Sorry, your account balance is insufficient",
                        "message": "远程 API chat completions 预检失败：HTTP 403。",
                        "remediation_hint": (
                            "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
                        ),
                    },
                },
            },
        },
    )

    payload = builder.build_payload(dependencies)

    summary = payload["summary"]
    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_backend_mode"]
        == "api"
    )
    assert (
        summary["release_scorecard_runtime_feedback_model_backed_preflight_message"]
        == "远程 API chat completions 预检失败：HTTP 403。"
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint"
        ]
        == "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。"
    )
    assert summary["release_scorecard_training_runtime_preflight_status"] == "review"
    assert summary["release_scorecard_training_runtime_preflight_ok"] is False
    assert (
        summary["release_scorecard_training_runtime_preflight_reason"]
        == "missing_executable"
    )
    assert summary["release_scorecard_training_runtime_preflight_executable"] == "conda"
    assert (
        summary["release_scorecard_training_runtime_preflight_message"]
        == "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。"
    )
    assert "DLCV_PYTHON" in str(
        summary["release_scorecard_training_runtime_preflight_remediation_hint"]
    )
    forbidden_remote_diagnostic_keys = {
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_host",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_base_path",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_model",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_chat_path",
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message",
    }
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code"
        ]
        == 403
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code"
        ]
        == 30001
    )
    assert forbidden_remote_diagnostic_keys.isdisjoint(summary)


def test_training_ops_payload_gates_runtime_feedback_ready_on_quarantined_feedback(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "training_readiness_report": {
                "summary": {
                    "runtime_feedback_ready_for_tuning": True,
                    "runtime_feedback_ready_for_revision_tuning": True,
                    "runtime_feedback_ready_for_supervised_mix_tuning": True,
                    "runtime_feedback_preference_skipped_result_quality_needs_review_count": 1,
                    "runtime_feedback_revision_skipped_result_quality_needs_review_count": 2,
                    "runtime_feedback_skipped_result_quality_needs_review_count": 3,
                    "runtime_feedback_skipped_result_quality_warning_code_distribution": {
                        "custom_result_quality_warning": 1,
                        "dataset_without_chart": 2,
                        "insight_evidence_ref_drift": 1,
                    },
                    "runtime_feedback_skipped_result_quality_warning_label_distribution": {
                        "自定义复核信号": 1,
                        "数据集未覆盖": 2,
                        "洞察引用漂移": 1,
                    },
                    "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": {
                        "execution": 1,
                        "insight": 1,
                        "visualization": 1,
                    },
                }
            },
            "runtime_feedback_dashboard": {
                "summary": {
                    "provider_mix_ready": True,
                    "ready_for_operational_tuning": True,
                    "result_quality_feedback_record_count": 5,
                    "result_quality_needs_review_record_count": 0,
                    "result_quality_review_action_record_count": 3,
                }
            },
        },
    )

    payload = builder.build_payload(dependencies)
    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)

    summary = payload["summary"]
    assert summary["runtime_feedback_training_pack_ready_for_tuning"] is True
    assert summary["runtime_feedback_result_quality_review_clear"] is True
    assert summary["runtime_feedback_result_quality_quarantine_clear"] is False
    assert summary["runtime_feedback_skipped_result_quality_warning_code_distribution"] == {
        "custom_result_quality_warning": 1,
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert summary["runtime_feedback_skipped_result_quality_warning_label_distribution"] == {
        "自定义复核信号": 1,
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert summary["runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert summary["runtime_feedback_ready_for_operational_tuning"] is False
    assert summary["runtime_feedback_ready_for_tuning"] is False
    assert any("隔离" in item and "3 条" in item for item in payload["guidance"]["blockers"])
    assert (
        briefing.metrics["runtime_feedback_skipped_result_quality_warning_code_distribution"]
        == {
            "custom_result_quality_warning": 1,
            "dataset_without_chart": 2,
            "insight_evidence_ref_drift": 1,
        }
    )
    assert (
        briefing.metrics["runtime_feedback_skipped_result_quality_warning_label_distribution"]
        == {
            "自定义复核信号": 1,
            "数据集未覆盖": 2,
            "洞察引用漂移": 1,
        }
    )
    assert _handoff_evidence_summary(handoff)["runtime_feedback_result_quality_quarantine_clear"] is False
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_skipped_result_quality_needs_review_count"
    ] == 3
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_skipped_result_quality_warning_code_distribution"
    ] == {
        "custom_result_quality_warning": 1,
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_skipped_result_quality_warning_label_distribution"
    ] == {
        "自定义复核信号": 1,
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert _handoff_evidence_summary(handoff)[
        "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"
    ] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert any(item["key"] == "runtime_feedback_quality_quarantine" for item in handoff.operational_highlights)
    handoff_markdown = OperationalMarkdownRenderer().render_training_ops_handoff_markdown(
        handoff
    )
    assert "运行反馈结果质量隔离已清除: 否" in handoff_markdown
    assert "runtime_feedback_result_quality_quarantine_clear" not in handoff_markdown
    assert "False" not in handoff_markdown
    assert "dataset_without_chart" not in handoff_markdown
    assert "数据集未覆盖" in handoff_markdown
    assert "sql_execution: 1" not in handoff_markdown
    assert "visualization: 1" not in handoff_markdown
    assert "SQL 执行: 1，可视化: 1，洞察生成: 1" in handoff_markdown

    export_service = OperationalExportService()
    share_markdown = export_service.render_share_markdown("training_ops", briefing, handoff)
    manifest = export_service.build_archive_manifest("training_ops", briefing, handoff)
    manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}
    archive_readme = export_service.render_archive_readme(manifest)
    copy_snippet = share_markdown.split("```text\n", 1)[1].split("\n```", 1)[0]

    assert "隔离失败阶段分布：SQL 执行: 1，可视化: 1，洞察生成: 1" in share_markdown
    assert "sql_execution: 1" not in share_markdown
    assert "visualization: 1" not in share_markdown
    assert "隔离失败阶段分布：SQL 执行: 1，可视化: 1，洞察生成: 1" in copy_snippet
    assert manifest_summary_items["隔离失败阶段分布"] == (
        "SQL 执行: 1，可视化: 1，洞察生成: 1"
    )
    assert "隔离失败阶段分布：SQL 执行: 1，可视化: 1，洞察生成: 1" in archive_readme
    assert "sql_execution: 1" not in archive_readme
    assert "visualization: 1" not in archive_readme


def test_training_ops_payload_surfaces_release_observability_gates(
    tmp_path: Path,
) -> None:
    dependencies = _build_training_ops_dependencies(
        tmp_path,
        {
            "release_scorecard_report": {
                "summary": {
                    "scorecard_status": "review",
                    "blocker_count": 1,
                    "review_note_count": 2,
                },
                "operational_gates": {
                    "runtime_feedback_result_quality": {
                        "status": "review",
                        "result_quality_feedback_count": 5,
                        "result_quality_needs_review_count": 0,
                        "result_quality_review_action_count": 3,
                        "result_quality_review_clear": True,
                        "quarantined_needs_review_count": 3,
                        "warning_code_distribution": {
                            "dataset_without_chart": 2,
                            "insight_evidence_ref_drift": 1,
                        },
                        "warning_label_distribution": {
                            "数据集未覆盖": 2,
                            "洞察引用漂移": 1,
                        },
                        "failed_trace_stage_distribution": {
                            "execution": 1,
                            "insight": 1,
                            "visualization": 1,
                        },
                        "result_quality_quarantine_clear": False,
                        "message": "运行反馈结果质量复核或训练隔离尚未清除，不能作为发布依据。",
                    },
                    "runtime_feedback_trusted_observability": {
                        "status": "review",
                        "observed": 0.6,
                        "threshold": 0.95,
                        "observed_count": 6,
                        "missing_count": 2,
                        "record_count": 10,
                        "coverage_clear": False,
                        "evidence_type_distribution": {
                            "semantic_context": 4,
                            "trace_events": 6,
                        },
                        "missing_evidence_distribution": {
                            "repair_attempts": 2,
                            "sql_generation_provenance": 2,
                        },
                        "semantic_evidence_count_distribution": {
                            "semantic_matched_metric_count": 8,
                            "semantic_schema_warning_count": 2,
                        },
                        "message": "运行反馈可信观测覆盖率不足。",
                    },
                    "observability": {
                        "trace_event_coverage": {
                            "status": "review",
                            "observed": 0.5,
                            "threshold": 1.0,
                            "reason": "trace events missing for half of cases",
                        },
                        "safety_decision_coverage": {
                            "status": "pass",
                            "observed": 1.0,
                            "threshold": 1.0,
                            "reason": "all cases expose safety decisions",
                        },
                        "safety_block_explanation_coverage": {
                            "status": "review",
                            "observed": 0.5,
                            "threshold": "被阻断安全决策说明覆盖率 >= 0.95",
                            "reason": "blocked SQL cases miss remediation",
                        },
                        "repair_attempt_contract_coverage": {
                            "status": "review",
                            "observed": 0.75,
                            "threshold": "修复尝试契约覆盖率 >= 0.95",
                            "reason": "repair attempts miss unified contract fields",
                        },
                    }
                },
            }
        },
    )

    payload = builder.build_payload(dependencies)
    briefing = builder.build_briefing(payload)
    handoff = builder.build_handoff(payload, briefing)

    summary = payload["summary"]
    assert summary["release_scorecard_trace_event_coverage_status"] == "review"
    assert summary["release_scorecard_trace_event_coverage_observed"] == 0.5
    assert summary["release_scorecard_trace_event_coverage_threshold"] == 1.0
    assert summary["release_scorecard_safety_decision_coverage_status"] == "pass"
    assert summary["release_scorecard_safety_decision_coverage_observed"] == 1.0
    assert summary["release_scorecard_safety_decision_coverage_threshold"] == 1.0
    assert summary["release_scorecard_safety_block_explanation_coverage_status"] == "review"
    assert summary["release_scorecard_safety_block_explanation_coverage_observed"] == 0.5
    assert (
        summary["release_scorecard_safety_block_explanation_coverage_threshold"]
        == "被阻断安全决策说明覆盖率 >= 0.95"
    )
    assert summary["release_scorecard_repair_attempt_contract_coverage_status"] == "review"
    assert summary["release_scorecard_repair_attempt_contract_coverage_observed"] == 0.75
    assert (
        summary["release_scorecard_repair_attempt_contract_coverage_threshold"]
        == "修复尝试契约覆盖率 >= 0.95"
    )
    assert summary["release_scorecard_trusted_observability_review_count"] == 3
    assert summary[
        "release_scorecard_runtime_feedback_trusted_observability_status"
    ] == "review"
    assert (
        summary[
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
        ]
        == 2
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
        ]
        is False
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
        ]
        == {
            "semantic_context": 4,
            "trace_events": 6,
        }
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
        ]
        == {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        }
    )
    assert (
        summary[
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
        ]
        == {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        }
    )
    assert summary["release_scorecard_runtime_feedback_result_quality_status"] == "review"
    assert summary["release_scorecard_runtime_feedback_result_quality_feedback_count"] == 5
    assert summary["release_scorecard_runtime_feedback_result_quality_needs_review_count"] == 0
    assert summary["release_scorecard_runtime_feedback_result_quality_review_action_count"] == 3
    assert summary["release_scorecard_runtime_feedback_result_quality_review_clear"] is True
    assert summary["release_scorecard_runtime_feedback_quarantined_needs_review_count"] == 3
    assert summary["release_scorecard_runtime_feedback_warning_code_distribution"] == {
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert summary["release_scorecard_runtime_feedback_warning_label_distribution"] == {
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert summary["release_scorecard_runtime_feedback_failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert summary["release_scorecard_runtime_feedback_result_quality_quarantine_clear"] is False
    assert summary["release_scorecard_runtime_feedback_result_quality_review_count"] == 1
    assert (
        briefing.metrics["release_scorecard_trace_event_coverage_status"]
        == summary["release_scorecard_trace_event_coverage_status"]
    )
    assert (
        briefing.metrics["release_scorecard_trusted_observability_review_count"]
        == summary["release_scorecard_trusted_observability_review_count"]
    )
    assert (
        briefing.metrics[
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
        ]
        == 2
    )
    assert (
        briefing.metrics[
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
        ]
        is False
    )
    assert (
        briefing.metrics[
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
        ]
        == {
            "semantic_context": 4,
            "trace_events": 6,
        }
    )
    assert (
        briefing.metrics[
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
        ]
        == {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        }
    )
    assert (
        briefing.metrics[
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
        ]
        == {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        }
    )
    assert (
        briefing.metrics["release_scorecard_safety_block_explanation_coverage_status"]
        == summary["release_scorecard_safety_block_explanation_coverage_status"]
    )
    assert (
        briefing.metrics["release_scorecard_repair_attempt_contract_coverage_status"]
        == summary["release_scorecard_repair_attempt_contract_coverage_status"]
    )
    assert (
        briefing.metrics["release_scorecard_runtime_feedback_result_quality_status"]
        == summary["release_scorecard_runtime_feedback_result_quality_status"]
    )
    assert briefing.metrics["release_scorecard_runtime_feedback_quarantined_needs_review_count"] == 3
    assert (
        briefing.metrics["release_scorecard_runtime_feedback_warning_code_distribution"]
        == {
            "dataset_without_chart": 2,
            "insight_evidence_ref_drift": 1,
        }
    )
    assert (
        briefing.metrics["release_scorecard_runtime_feedback_warning_label_distribution"]
        == {
            "数据集未覆盖": 2,
            "洞察引用漂移": 1,
        }
    )
    assert briefing.metrics["release_scorecard_runtime_feedback_result_quality_review_count"] == 1
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_result_quality_status"
        ]
        == "review"
    )
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_trusted_observability_missing_record_count"
        ]
        == 2
    )
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_trusted_observability_coverage_clear"
        ]
        is False
    )
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution"
        ]
        == {
            "semantic_context": 4,
            "trace_events": 6,
        }
    )
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution"
        ]
        == {
            "repair_attempts": 2,
            "sql_generation_provenance": 2,
        }
    )
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution"
        ]
        == {
            "semantic_matched_metric_count": 8,
            "semantic_schema_warning_count": 2,
        }
    )
    assert _handoff_evidence_summary(handoff)[
        "release_scorecard_runtime_feedback_quarantined_needs_review_count"
    ] == 3
    assert _handoff_evidence_summary(handoff)[
        "release_scorecard_runtime_feedback_warning_code_distribution"
    ] == {
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert _handoff_evidence_summary(handoff)[
        "release_scorecard_runtime_feedback_warning_label_distribution"
    ] == {
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert _handoff_evidence_summary(handoff)[
        "release_scorecard_runtime_feedback_failed_trace_stage_distribution"
    ] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert (
        _handoff_evidence_summary(handoff)[
            "release_scorecard_runtime_feedback_result_quality_quarantine_clear"
        ]
        is False
    )
    assert any(
        item["key"] == "release_scorecard_runtime_feedback_quality_gate"
        for item in handoff.operational_highlights
    )
    handoff_markdown = OperationalMarkdownRenderer().render_training_ops_handoff_markdown(
        handoff
    )
    assert "发布门禁运行反馈结果质量状态: 需复核" in handoff_markdown
    assert "发布门禁隔离待复核记录: 3" in handoff_markdown
    assert "release_scorecard_runtime_feedback_result_quality_status" not in handoff_markdown
    assert "release_scorecard_runtime_feedback_quarantined_needs_review_count" not in handoff_markdown
    assert "dataset_without_chart" not in handoff_markdown
    assert "数据集未覆盖" in handoff_markdown
    assert "sql_execution: 1" not in handoff_markdown
    assert "visualization: 1" not in handoff_markdown
    assert "SQL 执行: 1，可视化: 1，洞察生成: 1" in handoff_markdown
