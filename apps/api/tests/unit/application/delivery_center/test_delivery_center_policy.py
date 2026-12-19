"""交付中心标签策略测试。

职责边界：验证交付中心快照漂移摘要中的训练与反馈指标使用人读中文标签。
不覆盖：交付中心 API 路由、归档打包、前端渲染和完整治理报告刷新流程。
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.application.delivery_center.builder import (
    _build_snapshot_drift,
    _read_recommended_actions,
    build_delivery_briefing,
)
from app.models.operation_schemas import DeliveryCenterSummaryRead


def test_snapshot_drift_labels_are_human_readable_for_training_artifact_counts() -> None:
    project_summary = {
        "runtime_feedback_revision_count": 1,
        "runtime_feedback_supervised_mix_count": 1,
        "adapter_fallback_case_count": 1,
        "combined_train_count": 1,
    }
    refresh_summary = {
        "runtime_feedback_revision_count": 2,
        "runtime_feedback_supervised_mix_count": 2,
        "adapter_fallback_case_count": 2,
        "combined_train_count": 2,
    }

    drift_by_key = {
        item["key"]: item["label"]
        for item in _build_snapshot_drift(project_summary, refresh_summary)
    }

    assert drift_by_key["runtime_feedback_revision_count"] == "修订反馈样本"
    assert drift_by_key["runtime_feedback_supervised_mix_count"] == "监督微调混合样本"
    assert drift_by_key["adapter_fallback_case_count"] == "适配器回退案例"
    assert drift_by_key["combined_train_count"] == "合并训练样本"


def test_recommended_actions_are_humanized_at_delivery_center_boundary() -> None:
    actions = _read_recommended_actions(
        {
            "recommended_actions": [
                {
                    "label": "Refresh runtime feedback readiness",
                    "command": "make refresh-runtime-feedback-assets",
                    "reason": (
                        "project readiness still depends on runtime feedback revision; "
                        "metadata.derived_from_session_id must stay intact."
                    ),
                }
            ]
        },
        "recommended_actions",
    )

    text = "\n".join(f"{item['label']}\n{item['reason']}" for item in actions)

    assert actions[0]["command"] == "make refresh-runtime-feedback-assets"
    assert "运行反馈" in text
    assert "项目就绪报告" in text
    assert "修订反馈" in text
    assert "metadata.derived_from_session_id" in text
    assert "runtime feedback" not in text
    assert "project readiness" not in text
    assert "revision" not in text
    assert "readiness" not in text


def test_missing_release_scorecard_is_a_fail_closed_delivery_stage() -> None:
    summary = DeliveryCenterSummaryRead(
        exported_at=datetime.now(UTC),
        overview={
            "full_verify_ok": True,
            "system_verify_ok": True,
            "acceptance_check_count": 2,
            "acceptance_passed_count": 2,
            "security_baseline_ready": True,
            "release_scorecard_runtime_feedback_quality_gate_clear": True,
            "full_verify_release_scorecard_ready": None,
            "full_verify_release_scorecard_status": "missing",
        },
    )

    briefing = build_delivery_briefing(summary)
    scorecard_stage = next(
        item
        for item in briefing.stage_summary
        if item["key"] == "full_verify_release_scorecard_gate"
    )

    assert briefing.current_stage == "release_quality_review_required"
    assert scorecard_stage["status"] == "attention"
