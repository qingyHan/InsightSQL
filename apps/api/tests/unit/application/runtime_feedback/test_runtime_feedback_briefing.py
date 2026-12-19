"""覆盖运行反馈 briefing 对可信观测缺口的运营提示契约。"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

from app.application.runtime_feedback.builder import RuntimeFeedbackService
from app.application.runtime_feedback.paths import RUNTIME_FEEDBACK_ARTIFACTS


class _UnusedDashboardBuilder:
    def build(self, **_: Any) -> dict[str, Any]:
        raise AssertionError("dashboard builder should not be called")


class _UnusedTrainingPackBuilder:
    def build(self, **_: Any) -> dict[str, Any]:
        raise AssertionError("training pack builder should not be called")


class _RawStageDashboardBuilder:
    def build(self, **_: Any) -> dict[str, Any]:
        return {
            "summary": {"record_count": 1},
            "distributions": {
                "failed_trace_stage_distribution": {
                    "approval": 1,
                    "execution": 2,
                }
            },
        }


class _MinimalDashboardBuilder:
    def build(self, **_: Any) -> dict[str, Any]:
        return {
            "summary": {
                "record_count": 1,
                "helpful_rate": 1,
                "accepted_rate": 1,
                "preference_record_count": 1,
                "revision_record_count": 1,
                "trusted_observability_observed_record_count": 1,
                "trusted_observability_missing_record_count": 0,
                "trusted_observability_coverage_clear": True,
            },
            "distributions": {},
        }


class _MinimalTrainingPackBuilder:
    def build(self, **_: Any) -> dict[str, Any]:
        return {
            "summary": {
                "ready_for_preference_tuning": True,
                "ready_for_revision_tuning": True,
                "ready_for_supervised_mix_tuning": True,
                "supervised_mix_record_count": 1,
                "revision_record_count": 1,
            }
        }


def _build_service() -> RuntimeFeedbackService:
    return RuntimeFeedbackService(
        refresh_runner=lambda _db: {},
        dashboard_builder=_UnusedDashboardBuilder(),
        training_pack_builder=_UnusedTrainingPackBuilder(),
    )


def _runtime_feedback_registry(base: Path) -> dict[str, tuple[str, Path]]:
    reports = base / "modeling" / "reports"
    labels = base / "datasets" / "labels" / "runtime_feedback"
    exports = base / "modeling" / "exports" / "runtime_feedback"
    return {
        "feedback_output": ("运行反馈主数据集", exports / "runtime_feedback.jsonl"),
        "preference_output": (
            "运行反馈偏好数据集",
            exports / "runtime_feedback_preference.jsonl",
        ),
        "revision_output": (
            "运行反馈修订数据集",
            exports / "runtime_feedback_revision.jsonl",
        ),
        "dashboard_output": (
            "运行反馈 dashboard",
            reports / "runtime-feedback-dashboard-latest.json",
        ),
        "training_pack_output": (
            "运行反馈训练包",
            reports / "runtime-feedback-training-pack-latest.json",
        ),
        "runtime_feedback_gap_report": (
            "运行反馈缺口报告",
            reports / "runtime-feedback-gap-report-latest.json",
        ),
        "runtime_feedback_gap_queue_csv": (
            "运行反馈采集队列 CSV",
            reports / "runtime-feedback-gap-report-latest.queue.csv",
        ),
        "runtime_feedback_result_quality_gap_csv": (
            "运行反馈结果质量复核 CSV",
            reports / "runtime-feedback-gap-report-latest.result-quality.csv",
        ),
        "runtime_feedback_trusted_observability_gap_csv": (
            "运行反馈可信观测缺口 CSV",
            reports / "runtime-feedback-gap-report-latest.trusted-observability.csv",
        ),
        "runtime_feedback_collection_workbook_csv": (
            "运行反馈采集 workbook CSV",
            labels / "runtime_feedback_collection_workbook.csv",
        ),
        "runtime_feedback_collection_workbook_manifest": (
            "运行反馈采集 workbook manifest",
            labels / "runtime_feedback_collection_workbook_manifest.json",
        ),
    }


def _handoff_evidence_summary(handoff: Any) -> dict[str, Any]:
    payload = handoff.evidence_summary.model_dump(mode="json")
    return payload if isinstance(payload, dict) else {}


def _human_text_fields(*collections: list[dict[str, Any]]) -> str:
    values: list[str] = []
    for collection in collections:
        for item in collection:
            for key in ("label", "title", "detail", "description", "reason"):
                value = item.get(key)
                if isinstance(value, str):
                    values.append(value)
    return "\n".join(values)


def _write_runtime_feedback_archive_inputs(registry: dict[str, tuple[str, Path]]) -> None:
    for key, (_label, path) in registry.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if key.endswith("_csv"):
            path.write_text("session_id\ns1\n", encoding="utf-8")
        elif key.endswith("_manifest") or key.endswith("_report"):
            path.write_text('{"summary": {"record_count": 1}}', encoding="utf-8")
        elif key.endswith("_output"):
            path.write_text("", encoding="utf-8")


def test_runtime_feedback_registry_exposes_collection_gap_assets() -> None:
    assert "runtime_feedback_gap_report" in RUNTIME_FEEDBACK_ARTIFACTS
    assert "runtime_feedback_gap_queue_csv" in RUNTIME_FEEDBACK_ARTIFACTS
    assert "runtime_feedback_collection_workbook_csv" in RUNTIME_FEEDBACK_ARTIFACTS
    assert "runtime_feedback_collection_workbook_manifest" in RUNTIME_FEEDBACK_ARTIFACTS


def test_runtime_feedback_handoff_and_archive_include_collection_gap_assets(
    tmp_path: Path,
) -> None:
    registry = _runtime_feedback_registry(tmp_path)
    _write_runtime_feedback_archive_inputs(registry)
    service = RuntimeFeedbackService(
        refresh_runner=lambda _db: {},
        dashboard_builder=_MinimalDashboardBuilder(),
        training_pack_builder=_MinimalTrainingPackBuilder(),
        artifact_registry=registry,
    )

    handoff = service.get_handoff()
    export_target_keys = {item["key"] for item in handoff.export_targets}

    assert "runtime_feedback_gap_report" in export_target_keys
    assert "runtime_feedback_gap_queue_csv" in export_target_keys
    assert "runtime_feedback_collection_workbook_csv" in export_target_keys
    assert "runtime_feedback_collection_workbook_manifest" in export_target_keys

    archive = zipfile.ZipFile(io.BytesIO(service.build_archive()))
    names = set(archive.namelist())

    assert "runtime-feedback-gap-report-latest.json" in names
    assert "runtime-feedback-gap-report-latest.queue.csv" in names
    assert "runtime_feedback_collection_workbook.csv" in names
    assert "runtime_feedback_collection_workbook_manifest.json" in names


def test_runtime_feedback_dashboard_payload_normalizes_legacy_failure_stage_distribution() -> None:
    service = RuntimeFeedbackService(
        refresh_runner=lambda _db: {},
        dashboard_builder=_RawStageDashboardBuilder(),
        training_pack_builder=_UnusedTrainingPackBuilder(),
    )

    payload = service.build_dashboard_payload()
    dashboard = service.get_dashboard().model_dump(mode="json")

    assert payload["distributions"]["failed_trace_stage_distribution"] == {
        "sql_execution": 2,
        "sql_safety": 1,
    }
    assert dashboard["distributions"]["failed_trace_stage_distribution"] == {
        "sql_execution": 2,
        "sql_safety": 1,
    }


def test_runtime_feedback_briefing_flags_trusted_observability_gap() -> None:
    service = _build_service()

    briefing = service.build_briefing(
        {
            "summary": {
                "record_count": 4,
                "helpful_rate": 0.5,
                "accepted_rate": 0.25,
                "preference_record_count": 1,
                "revision_record_count": 1,
                "trusted_observability_observed_record_count": 3,
                "trusted_observability_observed_rate": 0.75,
                "trusted_observability_semantic_evidence_record_count": 2,
            }
        },
        {
            "summary": {
                "ready_for_preference_tuning": True,
                "ready_for_revision_tuning": True,
                "ready_for_supervised_mix_tuning": False,
                "supervised_mix_record_count": 1,
            }
        },
    )

    assert briefing.metrics["trusted_observability_observed_record_count"] == 3
    assert briefing.metrics["trusted_observability_missing_record_count"] == 1
    assert briefing.metrics["trusted_observability_observed_rate"] == 0.75
    assert briefing.metrics["trusted_observability_coverage_clear"] is False
    assert briefing.metrics["trusted_observability_semantic_evidence_record_count"] == 2
    assert any(
        item["key"] == "trusted_observability" and item["value"] == "3/4"
        for item in briefing.stage_summary
    )
    briefing_text = str(briefing.model_dump(mode="json"))
    assert "helpful rate" not in briefing_text
    assert "preference 样本" not in briefing_text
    assert "supervised mix" not in briefing_text
    assert "有帮助率" in briefing_text
    assert "监督混合样本" in briefing_text
    assert any(
        blocker["key"] == "trusted_observability_gap" and blocker["level"] == "medium"
        for blocker in briefing.blockers
    )


def test_runtime_feedback_briefing_localizes_training_readiness_blockers() -> None:
    service = _build_service()

    briefing = service.build_briefing(
        {
            "summary": {
                "record_count": 3,
                "helpful_rate": 0.5,
                "accepted_rate": 0.25,
                "preference_record_count": 1,
                "revision_record_count": 1,
                "trusted_observability_observed_record_count": 3,
                "trusted_observability_missing_record_count": 0,
                "trusted_observability_coverage_clear": True,
            }
        },
        {
            "summary": {
                "ready_for_preference_tuning": False,
                "ready_for_revision_tuning": False,
                "ready_for_supervised_mix_tuning": False,
                "supervised_mix_record_count": 1,
                "revision_record_count": 1,
            }
        },
    )

    blocker_text = "\n".join(
        f"{blocker['title']}\n{blocker['description']}" for blocker in briefing.blockers
    )

    assert "偏好样本规模" in blocker_text
    assert "修订训练未就绪" in blocker_text
    assert "修订训练包" in blocker_text
    assert "preference" not in blocker_text
    assert "revision" not in blocker_text


def test_runtime_feedback_operational_human_fields_do_not_surface_raw_artifact_terms() -> None:
    service = _build_service()

    briefing = service.build_briefing(
        {
            "summary": {
                "record_count": 3,
                "helpful_rate": 0.5,
                "accepted_rate": 0.25,
                "preference_record_count": 1,
                "revision_record_count": 1,
                "comment_count": 1,
                "visualization_override_record_count": 1,
                "trusted_observability_observed_record_count": 3,
                "trusted_observability_missing_record_count": 0,
                "trusted_observability_coverage_clear": True,
            }
        },
        {
            "summary": {
                "ready_for_preference_tuning": True,
                "ready_for_revision_tuning": True,
                "ready_for_supervised_mix_tuning": True,
                "supervised_mix_record_count": 3,
                "revision_record_count": 1,
            }
        },
    )
    handoff = service.build_handoff(
        {
            "summary": {
                "record_count": 3,
                "helpful_rate": 0.5,
                "accepted_rate": 0.25,
                "preference_record_count": 1,
                "revision_record_count": 1,
                "comment_count": 1,
                "visualization_override_record_count": 1,
                "trusted_observability_observed_record_count": 3,
                "trusted_observability_missing_record_count": 0,
                "trusted_observability_coverage_clear": True,
            }
        },
        {
            "summary": {
                "ready_for_preference_tuning": True,
                "ready_for_revision_tuning": True,
                "ready_for_supervised_mix_tuning": True,
                "supervised_mix_record_count": 3,
                "revision_record_count": 1,
            }
        },
        briefing,
    )

    human_text = _human_text_fields(
        briefing.next_actions,
        briefing.recommended_commands,
        handoff.operational_highlights,
        handoff.export_targets,
    )

    assert "反馈看板" in human_text
    assert "训练候选包" in human_text
    assert "合并训练" in human_text
    assert "项目就绪报告" in human_text
    assert "dashboard" not in human_text
    assert "training pack" not in human_text
    assert "feedback mix" not in human_text
    assert "combined" not in human_text
    assert "readiness" not in human_text
    assert "project readiness" not in human_text
    assert "revision" not in human_text


def test_runtime_feedback_briefing_flags_result_quality_review_gap() -> None:
    service = _build_service()
    dashboard_payload = {
        "summary": {
            "record_count": 5,
            "helpful_rate": 0.4,
            "accepted_rate": 0.2,
            "preference_record_count": 2,
            "revision_record_count": 2,
            "result_quality_feedback_record_count": 3,
            "result_quality_needs_review_record_count": 2,
            "result_quality_review_action_record_count": 1,
            "result_quality_review_clear": False,
            "trusted_observability_observed_record_count": 5,
            "trusted_observability_missing_record_count": 0,
            "trusted_observability_observed_rate": 1.0,
            "trusted_observability_coverage_clear": True,
            "trusted_observability_semantic_evidence_record_count": 5,
        },
        "distributions": {
            "result_quality_warning_label_distribution": {"图表数据集引用漂移": 2},
            "result_quality_review_action_distribution": {"mark_for_revision": 1},
            "failed_trace_stage_distribution": {"visualization": 2, "execution": 1},
        },
    }
    training_pack_payload = {
        "summary": {
            "ready_for_preference_tuning": True,
            "ready_for_revision_tuning": True,
            "ready_for_supervised_mix_tuning": True,
            "supervised_mix_record_count": 4,
            "revision_record_count": 2,
        }
    }

    briefing = service.build_briefing(dashboard_payload, training_pack_payload)
    handoff = service.build_handoff(dashboard_payload, training_pack_payload, briefing)
    evidence_summary = _handoff_evidence_summary(handoff)
    export_target_text = "\n".join(
        str(target.get("description", "")) for target in handoff.export_targets
    )

    assert briefing.metrics["result_quality_feedback_record_count"] == 3
    assert briefing.metrics["result_quality_needs_review_record_count"] == 2
    assert briefing.metrics["result_quality_review_action_record_count"] == 1
    assert briefing.metrics["result_quality_review_clear"] is False
    assert briefing.metrics["result_quality_review_action_distribution"] == {
        "mark_for_revision": 1
    }
    assert any(
        blocker["key"] == "result_quality_review_gap" and "2 条反馈" in blocker["description"]
        for blocker in briefing.blockers
    )
    assert evidence_summary["result_quality_needs_review_record_count"] == 2
    assert evidence_summary["result_quality_review_action_distribution"] == {
        "mark_for_revision": 1
    }
    assert evidence_summary["result_quality_warning_label_distribution"] == {
        "图表数据集引用漂移": 2
    }
    assert evidence_summary["failed_trace_stage_distribution"] == {
        "visualization": 2,
        "sql_execution": 1,
    }
    assert "有帮助率" in export_target_text
    assert "helpful rate" not in export_target_text

    share_markdown = service.operational_export_service.render_share_markdown(
        "runtime_feedback", briefing, handoff
    )
    manifest = service.operational_export_service.build_archive_manifest(
        "runtime_feedback", briefing, handoff
    )
    manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}
    readme = service.operational_export_service.render_archive_readme(manifest)
    copy_snippet = share_markdown.split("```text\n", 1)[1].split("\n```", 1)[0]

    assert "结果质量复核：需复核 (2 条)" in share_markdown
    assert "有帮助率 / 接受率：0.4 / 0.2" in share_markdown
    assert "偏好样本 / 监督混合样本：2 / 4" in share_markdown
    assert "helpful / accepted" not in share_markdown
    assert "supervised mix" not in share_markdown
    assert "结果质量复核行动：标记为修订样本: 1" in share_markdown
    assert "revision 样本" not in share_markdown
    assert "mark_for_revision: 1" not in share_markdown
    assert "失败阶段分布：SQL 执行: 1，可视化: 2" in share_markdown
    assert "sql_execution: 1" not in share_markdown
    assert "失败阶段分布：SQL 执行: 1，可视化: 2" in copy_snippet
    assert manifest_summary_items["结果质量复核"] == "需复核 (2 条)"
    assert manifest_summary_items["结果质量复核行动"] == "标记为修订样本: 1"
    assert manifest_summary_items["失败阶段分布"] == "SQL 执行: 1，可视化: 2"
    assert "失败阶段分布：SQL 执行: 1，可视化: 2" in readme
    assert "sql_execution: 1" not in readme


def test_runtime_feedback_briefing_uses_reported_trusted_observability_missing_count() -> None:
    service = _build_service()
    dashboard_payload = {
        "summary": {
            "record_count": 4,
            "helpful_rate": 0.5,
            "accepted_rate": 0.25,
            "preference_record_count": 2,
            "revision_record_count": 2,
            "trusted_observability_observed_record_count": 4,
            "trusted_observability_missing_record_count": 2,
            "trusted_observability_observed_rate": 1.0,
            "trusted_observability_coverage_clear": False,
            "trusted_observability_semantic_evidence_record_count": 4,
        },
        "distributions": {
            "trusted_observability_evidence_type_distribution": {"trace_events": 4},
            "trusted_observability_missing_evidence_distribution": {
                "sql_generation_provenance": 2,
                "repair_attempts": 2,
            },
            "trusted_observability_review_action_distribution": {
                "fill_safety_decisions": 2,
                "fill_trace_events": 1,
            },
            "trusted_observability_semantic_evidence_count_distribution": {
                "semantic_matched_metric_count": 4
            },
        },
    }
    training_pack_payload = {
        "summary": {
            "ready_for_preference_tuning": True,
            "ready_for_revision_tuning": True,
            "ready_for_supervised_mix_tuning": True,
            "supervised_mix_record_count": 4,
            "revision_record_count": 2,
        }
    }

    briefing = service.build_briefing(dashboard_payload, training_pack_payload)
    handoff = service.build_handoff(dashboard_payload, training_pack_payload, briefing)
    evidence_summary = _handoff_evidence_summary(handoff)

    assert briefing.metrics["trusted_observability_missing_record_count"] == 2
    assert briefing.metrics["trusted_observability_coverage_clear"] is False
    assert any(
        blocker["key"] == "trusted_observability_gap" and "2 条反馈" in blocker["description"]
        for blocker in briefing.blockers
    )
    assert evidence_summary["trusted_observability_missing_record_count"] == 2
    assert evidence_summary["trusted_observability_coverage_clear"] is False
    assert evidence_summary["trusted_observability_missing_evidence_distribution"] == {
        "sql_generation_provenance": 2,
        "repair_attempts": 2,
    }
    assert briefing.metrics["trusted_observability_review_action_distribution"] == {
        "fill_safety_decisions": 2,
        "fill_trace_events": 1,
    }
    assert evidence_summary["trusted_observability_review_action_distribution"] == {
        "fill_safety_decisions": 2,
        "fill_trace_events": 1,
    }

    share_markdown = service.operational_export_service.render_share_markdown(
        "runtime_feedback", briefing, handoff
    )
    manifest = service.operational_export_service.build_archive_manifest(
        "runtime_feedback", briefing, handoff
    )
    manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}

    assert "可信观测审查动作：补齐 Trace 事件: 1，补齐安全决策: 2" in share_markdown
    assert "fill_safety_decisions: 2" not in share_markdown
    assert manifest_summary_items["可信观测审查动作"] == (
        "补齐 Trace 事件: 1，补齐安全决策: 2"
    )


def test_runtime_feedback_handoff_surfaces_trusted_observability_trace_failure_samples() -> None:
    service = _build_service()
    dashboard_payload = {
        "summary": {
            "record_count": 4,
            "helpful_rate": 0.5,
            "accepted_rate": 0.25,
            "preference_record_count": 2,
            "revision_record_count": 2,
            "trusted_observability_observed_record_count": 4,
            "trusted_observability_missing_record_count": 0,
            "trusted_observability_observed_rate": 1.0,
            "trusted_observability_coverage_clear": True,
            "trusted_observability_semantic_evidence_record_count": 4,
            "trusted_observability_trace_failure_record_count": 2,
        },
        "trusted_observability_trace_failure_samples": [
            "session-a: missing sql_generation_provenance",
            "session-b: missing repair_attempts",
        ],
    }
    training_pack_payload = {
        "summary": {
            "ready_for_preference_tuning": True,
            "ready_for_revision_tuning": True,
            "ready_for_supervised_mix_tuning": True,
            "supervised_mix_record_count": 4,
            "revision_record_count": 2,
        }
    }

    briefing = service.build_briefing(dashboard_payload, training_pack_payload)
    handoff = service.build_handoff(dashboard_payload, training_pack_payload, briefing)
    evidence_summary = _handoff_evidence_summary(handoff)
    share_markdown = service.operational_export_service.render_share_markdown(
        "runtime_feedback", briefing, handoff
    )
    manifest = service.operational_export_service.build_archive_manifest(
        "runtime_feedback", briefing, handoff
    )
    readme = service.operational_export_service.render_archive_readme(manifest)
    manifest_summary_items = {item["label"]: item["value"] for item in manifest["summary_items"]}
    copy_snippet = share_markdown.split("```text\n", 1)[1].split("\n```", 1)[0]

    assert evidence_summary["trusted_observability_trace_failure_record_count"] == 2
    assert evidence_summary["trusted_observability_trace_failure_samples"] == [
        "session-a: missing sql_generation_provenance",
        "session-b: missing repair_attempts",
    ]
    assert "可信观测失败轨迹样本：2 条" in share_markdown
    assert "可信观测失败轨迹样本：2 条" in copy_snippet
    assert manifest_summary_items["可信观测失败轨迹样本"] == "2 条"
    assert "可信观测失败轨迹样本：2 条" in readme
