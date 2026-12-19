"""交付中心运营 Markdown 标签测试。

覆盖交付中心 briefing、handoff、归档 README 和分享文案中的阶段标签人读化。
不覆盖真实归档文件写入、API 路由、前端展示和完整交付包生成流程。
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.application.operations.archive_manifest_builder import (
    OperationalArchiveManifestBuilder,
)
from app.application.operations.export_service import OperationalExportService
from app.application.operations.markdown_renderer import OperationalMarkdownRenderer
from app.models.operation_schemas import (
    AccessControlBriefingRead,
    AccessControlHandoffRead,
    DeliveryCenterBriefingRead,
    DeliveryCenterHandoffRead,
    RuntimeFeedbackBriefingRead,
    RuntimeFeedbackHandoffRead,
    SystemRuntimeBriefingRead,
    SystemRuntimeHandoffRead,
    TrainingOpsBriefingRead,
    TrainingOpsHandoffRead,
)


def _delivery_briefing(stage: str = "release_quality_review_required") -> DeliveryCenterBriefingRead:
    return DeliveryCenterBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage=stage,
        stage_summary=[],
        blockers=[],
        next_actions=[],
        recommended_commands=[],
        documentation_targets=[],
        report_targets=[],
        metrics={},
    )


def _human_manifest_text(manifest: dict[str, object]) -> str:
    values: list[str] = []
    for key in ("title", "intro", "headline", "current_stage_label"):
        value = manifest.get(key)
        if isinstance(value, str):
            values.append(value)
    for collection_key in (
        "summary_items",
        "landing_paths",
        "operational_highlights",
        "next_actions",
        "recommended_commands",
        "artifacts",
    ):
        collection = manifest.get(collection_key)
        if not isinstance(collection, list):
            continue
        for item in collection:
            if not isinstance(item, dict):
                continue
            for field in ("label", "value", "title", "detail", "reason", "description"):
                value = item.get(field)
                if isinstance(value, str):
                    values.append(value)
    return "\n".join(values)


def test_manifest_human_text_guard_scans_recommended_commands() -> None:
    manifest = {
        "recommended_commands": [
            {
                "label": "raw readiness blocker guard",
                "command": "make safe-command-name",
                "reason": "raw holdout term should be visible to the guard",
            }
        ]
    }

    human_text = _human_manifest_text(manifest)

    assert "raw readiness blocker guard" in human_text
    assert "raw holdout term should be visible to the guard" in human_text
    assert "safe-command-name" not in human_text


def test_delivery_center_markdown_renders_human_stage_labels() -> None:
    renderer = OperationalMarkdownRenderer()
    briefing = _delivery_briefing()
    handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[],
        export_targets=[],
    )

    briefing_markdown = renderer.render_delivery_center_briefing_markdown(briefing)
    handoff_markdown = renderer.render_delivery_center_handoff_markdown(handoff)

    assert "- 当前阶段：需复核发布质量" in briefing_markdown
    assert "- 当前阶段：需复核发布质量" in handoff_markdown
    assert "release_quality_review_required" not in briefing_markdown
    assert "release_quality_review_required" not in handoff_markdown
    assert "当前没有明显阻塞项" in briefing_markdown
    assert "当前没有明显 blocker" not in briefing_markdown


def test_handoff_markdown_renders_human_highlight_targets() -> None:
    renderer = OperationalMarkdownRenderer()
    briefing = _delivery_briefing()
    handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[
            {
                "title": "反馈质量需要复核",
                "detail": "先回到反馈闭环确认证据。",
                "target": "runtime-feedback",
            },
            {
                "title": "训练运营需要刷新",
                "detail": "刷新训练治理报告。",
                "target": "training-ops",
            },
            {
                "title": "权限边界需要复核",
                "detail": "确认敏感字段和角色范围。",
                "target": "access-control",
            },
            {
                "title": "主链需要验证",
                "detail": "回到查询工作台跑一轮。",
                "target": "workbench",
            },
        ],
        export_targets=[],
    )

    markdown = renderer.render_delivery_center_handoff_markdown(handoff)

    assert "建议跳转：运行反馈" in markdown
    assert "建议跳转：训练运营" in markdown
    assert "建议跳转：权限治理" in markdown
    assert "建议跳转：查询工作台" in markdown
    assert "runtime-feedback" not in markdown
    assert "training-ops" not in markdown
    assert "access-control" not in markdown
    assert "workbench" not in markdown


def test_system_runtime_handoff_markdown_renders_human_highlight_targets() -> None:
    renderer = OperationalMarkdownRenderer()
    briefing = SystemRuntimeBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage="release_quality_review_required",
        stage_summary=[],
        blockers=[],
        next_actions=[],
        recommended_commands=[],
        endpoints={},
        metrics={},
    )
    handoff = SystemRuntimeHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[
            {
                "title": "后台任务需要复核",
                "detail": "确认任务中心队列。",
                "target": "tasks",
            },
            {
                "title": "本地模型需要复核",
                "detail": "确认模型服务。",
                "target": "local-llm",
            },
        ],
        export_targets=[],
    )

    markdown = renderer.render_system_runtime_handoff_markdown(handoff)

    assert "建议跳转：后台任务" in markdown
    assert "建议跳转：本地模型服务" in markdown
    assert "tasks" not in markdown
    assert "local-llm" not in markdown


def test_briefing_markdown_preserves_recommended_command_labels_and_order() -> None:
    renderer = OperationalMarkdownRenderer()
    recommended_commands = [
        {
            "label": "启动本地模型服务",
            "command": "make start-local-llm-vllm",
            "reason": "发布门禁需要模型驱动预检。",
        },
        {
            "label": "验证本地模型服务",
            "command": "make verify-local-llm",
            "reason": "确认本地模型端点可用。",
        },
        {
            "label": "补录真实派生候选问题",
            "command": "make refresh-real-holdout",
            "reason": "补齐留出集候选样本。",
        },
    ]
    delivery_markdown = renderer.render_delivery_center_briefing_markdown(
        DeliveryCenterBriefingRead(
            exported_at=datetime(2026, 6, 20, tzinfo=UTC),
            current_stage="release_quality_review_required",
            stage_summary=[],
            blockers=[],
            next_actions=[],
            recommended_commands=recommended_commands,
            documentation_targets=[],
            report_targets=[],
            metrics={},
        )
    )
    system_markdown = renderer.render_system_runtime_briefing_markdown(
        SystemRuntimeBriefingRead(
            exported_at=datetime(2026, 6, 20, tzinfo=UTC),
            current_stage="release_quality_review_required",
            stage_summary=[],
            blockers=[],
            next_actions=[],
            recommended_commands=recommended_commands,
            endpoints={},
            metrics={},
        )
    )

    for markdown in (delivery_markdown, system_markdown):
        assert "启动本地模型服务：`make start-local-llm-vllm`" in markdown
        assert "验证本地模型服务：`make verify-local-llm`" in markdown
        assert "补录真实派生候选问题：`make refresh-real-holdout`" in markdown
        assert markdown.index("启动本地模型服务") < markdown.index("验证本地模型服务")
        assert markdown.index("验证本地模型服务") < markdown.index("补录真实派生候选问题")
        assert "发布门禁需要模型驱动预检。" in markdown


def test_operational_markdown_uses_human_blocker_fallback_title() -> None:
    renderer = OperationalMarkdownRenderer()
    briefing = DeliveryCenterBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage="release_quality_review_required",
        stage_summary=[],
        blockers=[
            {
                "key": "release_scorecard_gate_open",
                "level": "high",
                "description": "发布门禁需要先复核。",
            }
        ],
        next_actions=[],
        recommended_commands=[],
        documentation_targets=[],
        report_targets=[],
        metrics={},
    )

    markdown = renderer.render_delivery_center_briefing_markdown(briefing)

    assert "### 阻塞项" in markdown
    assert "release_scorecard_gate_open" not in markdown
    assert "blocker" not in markdown


def test_archive_readme_renders_human_stage_labels() -> None:
    builder = OperationalArchiveManifestBuilder()
    manifest = builder.build_manifest(
        title="InsightSQL 交付中心归档",
        intro="交付归档包。",
        current_stage="release_quality_review_required",
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        headline="等待发布质量复核。",
        summary_items=[],
        landing_paths=[],
        operational_highlights=[],
        next_actions=[],
        export_targets=[],
    )

    readme = builder.render_archive_readme(manifest)

    assert "- 当前阶段：需复核发布质量" in readme
    assert "release_quality_review_required" not in readme


def test_operational_share_copy_snippet_renders_human_stage_labels() -> None:
    service = OperationalExportService()
    briefing = _delivery_briefing()
    handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[],
        export_targets=[],
    )

    markdown = service.render_share_markdown("delivery_center", briefing, handoff)

    assert "【InsightSQL 交付中心同步】当前阶段：需复核发布质量" in markdown
    assert "当前阶段：release_quality_review_required" not in markdown


def test_delivery_center_handoff_markdown_renders_remote_api_status_labels() -> None:
    renderer = OperationalMarkdownRenderer()
    briefing = _delivery_briefing()
    handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[],
        export_targets=[],
        evidence_summary={
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": True,
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": False,
        },
    )

    markdown = renderer.render_delivery_center_handoff_markdown(handoff)

    assert "发布门禁运行反馈远程 API 配置: 是" in markdown
    assert "发布门禁运行反馈远程 API 连通性: 否" in markdown
    assert (
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
        not in markdown
    )
    assert (
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
        not in markdown
    )


def test_delivery_center_share_copy_includes_remote_api_status() -> None:
    service = OperationalExportService()
    briefing = _delivery_briefing()
    handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[],
        export_targets=[],
        evidence_summary={
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": True,
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": False,
        },
    )

    markdown = service.render_share_markdown("delivery_center", briefing, handoff)

    assert "远程 API：已配置 / 不可达" in markdown
    assert "remote_api_configured" not in markdown
    assert "remote_api_reachable" not in markdown


def test_delivery_remote_api_status_treats_non_boolean_values_as_unrecorded() -> None:
    service = OperationalExportService()

    status = service._delivery_remote_api_status(
        {
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": [],
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": {},
        }
    )

    assert status == "待记录 / 待记录"


def test_share_and_archive_exports_preserve_full_recommended_command_queue() -> None:
    service = OperationalExportService()
    recommended_commands = [
        {
            "label": "启动本地模型服务",
            "command": "make start-local-llm-vllm",
            "reason": "发布门禁需要模型驱动预检。",
        },
        {
            "label": "验证本地模型服务",
            "command": "make verify-local-llm",
            "reason": "确认本地模型端点可用。",
        },
        {
            "label": "修复模型驱动运行预检",
            "command": "make refresh-runtime-feedback-smoke",
            "reason": "刷新运行反馈预检证据。",
        },
        {
            "label": "采集模型驱动查询会话并刷新导出",
            "command": "make refresh-training-ops-assets",
            "reason": "补齐训练运营导出物。",
        },
        {
            "label": "补录真实派生候选问题",
            "command": "make refresh-real-holdout",
            "reason": "补齐留出集候选样本。",
        },
    ]
    briefing = DeliveryCenterBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage="release_quality_review_required",
        stage_summary=[],
        blockers=[],
        next_actions=[],
        recommended_commands=recommended_commands,
        documentation_targets=[],
        report_targets=[],
        metrics={},
    )
    handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=briefing,
        operational_highlights=[],
        export_targets=[],
    )

    share_markdown = service.render_share_markdown("delivery_center", briefing, handoff)
    archive_manifest = service.build_archive_manifest("delivery_center", briefing, handoff)
    archive_readme = service.render_archive_readme(archive_manifest)

    for payload in (share_markdown, archive_readme):
        assert "启动本地模型服务：`make start-local-llm-vllm`" in payload
        assert "验证本地模型服务：`make verify-local-llm`" in payload
        assert "补录真实派生候选问题：`make refresh-real-holdout`" in payload
        assert payload.index("启动本地模型服务") < payload.index("验证本地模型服务")
        assert payload.index("验证本地模型服务") < payload.index("补录真实派生候选问题")

    assert [
        item["label"] for item in archive_manifest["recommended_commands"]
    ] == [item["label"] for item in recommended_commands]
    assert archive_manifest["recommended_commands"][-1]["command"] == "make refresh-real-holdout"


def test_operational_exports_do_not_surface_raw_readiness_terms() -> None:
    service = OperationalExportService()
    training_briefing = TrainingOpsBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage="release_quality_review_required",
        stage_summary=[],
        blockers=[],
        next_actions=[],
        recommended_commands=[],
        report_targets=[],
        metrics={},
    )
    training_handoff = TrainingOpsHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=training_briefing,
        operational_highlights=[],
        report_targets=[],
        export_targets=[],
    )

    training_share = service.render_share_markdown(
        "training_ops", training_briefing, training_handoff
    )
    training_manifest = service.build_archive_manifest(
        "training_ops", training_briefing, training_handoff
    )
    training_human_text = "\n".join(
        [
            training_share,
            _human_manifest_text(training_manifest),
            service.render_archive_readme(training_manifest),
        ]
    )

    assert "就绪报告、治理、留出集与报告归档" in training_human_text
    assert "就绪状态和阻塞项" in training_human_text
    assert "readiness" not in training_human_text
    assert "blocker" not in training_human_text
    assert "holdout" not in training_human_text

    delivery_briefing = _delivery_briefing()
    delivery_handoff = DeliveryCenterHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=delivery_briefing,
        operational_highlights=[],
        export_targets=[],
    )
    delivery_manifest = service.build_archive_manifest(
        "delivery_center", delivery_briefing, delivery_handoff
    )
    delivery_human_text = _human_manifest_text(delivery_manifest)

    assert "项目就绪报告" in delivery_human_text
    assert "项目级就绪状态与阶段性验收" in delivery_human_text
    assert "比对项目就绪报告与最新运营快照" in delivery_human_text
    assert "project readiness" not in delivery_human_text
    assert "readiness" not in delivery_human_text


def test_operational_landing_paths_do_not_surface_raw_runtime_terms() -> None:
    service = OperationalExportService()
    runtime_briefing = RuntimeFeedbackBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage="release_quality_review_required",
        stage_summary=[],
        blockers=[],
        next_actions=[],
        recommended_commands=[],
        metrics={},
    )
    runtime_handoff = RuntimeFeedbackHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=runtime_briefing,
        operational_highlights=[],
        export_targets=[
            {
                "key": "dashboard_json",
                "label": "运行反馈看板",
                "filename": "runtime-feedback-dashboard-latest.json",
            },
            {
                "key": "training_pack_json",
                "label": "训练候选包",
                "filename": "runtime-feedback-training-pack-latest.json",
            },
        ],
    )
    runtime_manifest = service.build_archive_manifest(
        "runtime_feedback", runtime_briefing, runtime_handoff
    )
    runtime_human_text = _human_manifest_text(runtime_manifest)

    assert "反馈看板和训练候选包" in runtime_human_text
    assert "dashboard" not in runtime_human_text
    assert "training pack" not in runtime_human_text

    access_briefing = AccessControlBriefingRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        current_stage="release_quality_review_required",
        stage_summary=[],
        blockers=[],
        next_actions=[],
        recommended_commands=[],
        metrics={},
    )
    access_handoff = AccessControlHandoffRead(
        exported_at=datetime(2026, 6, 20, tzinfo=UTC),
        briefing=access_briefing,
        operational_highlights=[],
        export_targets=[],
    )
    access_manifest = service.build_archive_manifest(
        "access_control", access_briefing, access_handoff
    )
    access_human_text = _human_manifest_text(access_manifest)

    assert "需要细看阻塞项、失效过滤和当前角色范围" in access_human_text
    assert "blocker" not in access_human_text
