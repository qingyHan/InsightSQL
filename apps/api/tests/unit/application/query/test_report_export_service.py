"""query application 报告导出服务测试。

覆盖 report export HTML 中趋势和排行 storyboard 摘要渲染。
不覆盖 PDF/ZIP 下载端点和浏览器渲染。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZipFile

from app.application.query.report_export import ReportExportService
from app.models.enums import ApprovalStatus, QuerySessionStatus
from app.models.schemas import (
    ChartSpec,
    ExecutionResult,
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionHandoffRead,
    QuerySessionRead,
)


def test_report_export_service_renders_trend_storyboard_summary_in_html() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-trend-storyboard",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="最近几个月营收趋势怎么样",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="按月查看营收走势，并补充阶段变化，帮助识别波动区间。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[
            ChartSpec(
                chart_type="line",
                title="月度营收趋势",
                dataset_step_id="main",
                option={},
                data_binding={"x": "日期", "y": "营收"},
                interaction={"view_template": "trend_storyboard", "view_role": "trend_main"},
                layout={"span": 16, "template": "trend_storyboard", "role": "trend_main"},
                recommendation={"template": "trend_storyboard", "template_role": "trend_main"},
            ),
            ChartSpec(
                chart_type="variance_bar",
                title="月度营收趋势 · 阶段变化",
                dataset_step_id="main",
                option={},
                data_binding={"x": "日期", "y": "变化值"},
                interaction={"view_template": "trend_storyboard", "view_role": "change_summary"},
                layout={"span": 8, "template": "trend_storyboard", "role": "change_summary"},
                recommendation={"template": "trend_storyboard", "template_role": "change_summary"},
            ),
        ],
        insight_report={"summary": "整体走势向上，但中间存在一次明显回落。"},
        follow_up_context={},
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )

    html = service.render_session_html(session)

    assert "可视化编排" in html
    assert "编排模板：趋势分析视图" in html
    assert "趋势主图" in html
    assert "阶段变化" in html


def test_report_export_service_uses_human_blocker_fallback_title() -> None:
    service = ReportExportService()
    briefing = QuerySessionBriefingRead(
        exported_at=datetime.now(UTC),
        session_id="session-fallback-title",
        current_stage="needs_review",
        stage_summary=[],
        blockers=[
            {
                "key": "approval_guard_blocked",
                "level": "high",
                "description": "逻辑计划守卫要求先复核。",
            }
        ],
        next_actions=[],
        recommended_follow_ups=[],
        memory_summary={},
        metrics={},
    )

    markdown = service.render_session_briefing_markdown(briefing)

    assert "### 阻塞项" in markdown
    assert "approval_guard_blocked" not in markdown
    assert "blocker" not in markdown


def test_report_export_service_renders_ranking_storyboard_summary_in_html() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-ranking-storyboard",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="哪些 SKU 营收排名靠前",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="按 SKU 排名查看营收，并补充头部集中度，帮助判断关键少数贡献。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[
            ChartSpec(
                chart_type="pareto",
                title="SKU 销售排行",
                dataset_step_id="main",
                option={},
                data_binding={"x": "SKU", "value": "营收", "line": "累计占比"},
                interaction={"view_template": "ranking_storyboard", "view_role": "ranking_main"},
                layout={"span": 16, "template": "ranking_storyboard", "role": "ranking_main"},
                recommendation={"template": "ranking_storyboard", "template_role": "ranking_main"},
            ),
            ChartSpec(
                chart_type="donut",
                title="SKU 销售排行 · 头部集中度",
                dataset_step_id="main",
                option={},
                data_binding={"name": "分组", "value": "贡献占比"},
                interaction={"view_template": "ranking_storyboard", "view_role": "head_share"},
                layout={"span": 8, "template": "ranking_storyboard", "role": "head_share"},
                recommendation={"template": "ranking_storyboard", "template_role": "head_share"},
            ),
        ],
        insight_report={"summary": "头部 SKU 贡献明显高于尾部，具备关键少数特征。"},
        follow_up_context={},
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )

    html = service.render_session_html(session)

    assert "可视化编排" in html
    assert "编排模板：排名分析视图" in html
    assert "排序主图" in html
    assert "头部集中度" in html


def test_report_export_service_renders_result_quality_trust_summary_in_html() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-result-quality",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="本周经营表现是否稳定",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="汇总经营结果，并输出可信质量摘要。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": "经营表现整体稳定，但仍需复核一条建议。"},
        follow_up_context={
            "result_quality": {
                "visualization": {
                    "coverage_status": "covered",
                    "chart_count": 2,
                    "non_empty_dataset_count": 2,
                    "explained_chart_count": 2,
                    "chart_explanation_coverage": 1.0,
                    "chart_result_consistency_checked_count": 2,
                    "chart_result_consistency_coverage": 1.0,
                    "chart_result_mismatch_count": 0,
                    "warning_codes": ["chart_dataset_ref_drift"],
                },
                "insight": {
                    "coverage_status": "needs_review",
                    "statement_count": 4,
                    "evidence_ref_count": 4,
                    "actionable_suggestion_count": 1,
                    "suggestion_count": 2,
                    "suggestion_actionability_coverage": 0.5,
                    "non_actionable_suggestion_count": 1,
                    "warning_codes": ["insight_suggestion_without_action"],
                },
            }
        },
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )

    html = service.render_session_html(session)

    assert "结果可信证据" in html
    assert "图表覆盖：covered" in html
    assert "图表解释覆盖率：100%" in html
    assert "图表结果一致性：2/2，异常 0" in html
    assert "洞察证据：needs_review" in html
    assert "建议可行动率：50%（1/2）" in html
    assert "图表数据集引用漂移" in html
    assert "建议不可行动" in html


def test_report_export_service_renders_result_quality_trust_summary_in_pdf(monkeypatch) -> None:
    import reportlab.platypus as platypus
    from reportlab.platypus import Paragraph as OriginalParagraph

    rendered_texts: list[str] = []

    def capturing_paragraph(text: str, *args: object, **kwargs: object) -> object:
        rendered_texts.append(text)
        return OriginalParagraph(text, *args, **kwargs)

    monkeypatch.setattr(platypus, "Paragraph", capturing_paragraph)

    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-result-quality-pdf",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="本周经营表现是否稳定",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="汇总经营结果，并输出可信质量摘要。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": "经营表现整体稳定，但仍需复核一条建议。"},
        follow_up_context={
            "result_quality": {
                "visualization": {
                    "coverage_status": "covered",
                    "chart_count": 2,
                    "non_empty_dataset_count": 2,
                    "chart_explanation_coverage": 1.0,
                    "chart_result_consistency_checked_count": 2,
                    "chart_result_mismatch_count": 0,
                    "warning_codes": ["chart_dataset_ref_drift"],
                },
                "insight": {
                    "coverage_status": "needs_review",
                    "statement_count": 4,
                    "evidence_ref_count": 4,
                    "actionable_suggestion_count": 1,
                    "suggestion_count": 2,
                    "suggestion_actionability_coverage": 0.5,
                    "warning_codes": ["insight_suggestion_without_action"],
                },
            }
        },
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )

    pdf_bytes = service.render_session_pdf(session)

    assert pdf_bytes.startswith(b"%PDF")
    assert "结果可信证据" in rendered_texts
    assert "图表解释覆盖率：100%" in rendered_texts
    assert "复核信号：图表数据集引用漂移 / 建议不可行动" in rendered_texts


def test_report_export_service_renders_trusted_observability_summary_in_pdf(monkeypatch) -> None:
    import reportlab.platypus as platypus
    from reportlab.platypus import Paragraph as OriginalParagraph

    rendered_texts: list[str] = []

    def capturing_paragraph(text: str, *args: object, **kwargs: object) -> object:
        rendered_texts.append(text)
        return OriginalParagraph(text, *args, **kwargs)

    monkeypatch.setattr(platypus, "Paragraph", capturing_paragraph)

    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-trusted-observability-pdf",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="本周经营表现是否稳定",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="汇总经营结果，并输出可信观测摘要。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": "经营表现整体稳定。"},
        follow_up_context={},
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )
    briefing = QuerySessionBriefingRead(
        exported_at=now,
        session_id=session.id,
        current_stage="completed",
        metrics={"within_target_completion": True},
    )
    handoff = QuerySessionHandoffRead(
        exported_at=now,
        session_id=session.id,
        briefing=briefing,
        evidence_summary={
            "trusted_observability_summary": {
                "semantic_version": "semantic:demo-ds:42",
                "semantic_matched_metric_count": 2,
                "semantic_matched_dimension_count": 1,
                "semantic_matched_term_count": 1,
                "semantic_time_rule_count": 1,
                "semantic_sensitive_field_count": 1,
                "semantic_role_policy_count": 1,
                "semantic_schema_warning_count": 1,
                "trace_event_count": 3,
                "trace_failed_stage_count": 1,
                "trace_failed_event_samples": [
                    {
                        "trace_id": "trace-2",
                        "stage": "execution",
                        "status": "failed",
                        "message": "SQL execution failed",
                        "error_type": "SQLITE_ERROR",
                        "risk_flags": ["runtime_binding_drift"],
                    }
                ],
                "safety_decision_count": 1,
                "safety_decision_block_count": 1,
                "normalized_repair_attempt_count": 2,
                "normalized_repair_success_count": 1,
                "evidence_type_distribution": {
                    "trace_events": 3,
                    "semantic_context": 1,
                    "safety_decisions": 1,
                    "repair_attempts": 2,
                },
                "missing_evidence_distribution": {
                    "sql_generation_provenance": 1,
                },
            },
            "trusted_observability_evidence_type_distribution": {
                "trace_events": 3,
                "semantic_context": 1,
                "safety_decisions": 1,
                "repair_attempts": 2,
            },
            "trusted_observability_missing_evidence_distribution": {
                "sql_generation_provenance": 1,
            },
        },
    )

    pdf_bytes = service.render_session_pdf(session, briefing=briefing, handoff=handoff)

    assert pdf_bytes.startswith(b"%PDF")
    assert "可信观测证据" in rendered_texts
    assert any("Trace 事件 3" in text for text in rendered_texts)
    assert not any("执行轨迹 3" in text for text in rendered_texts)
    assert any("语义上下文 1" in text for text in rendered_texts)
    assert any("SQL 生成证据 1" in text for text in rendered_texts)
    assert "语义版本：semantic:demo-ds:42" in rendered_texts
    assert "语义指标数：2" in rendered_texts
    assert "语义维度数：1" in rendered_texts
    assert "业务术语数：1" in rendered_texts
    assert "时间规则数：1" in rendered_texts
    assert "敏感字段数：1" in rendered_texts
    assert "权限策略数：1" in rendered_texts
    assert "语义告警数：1" in rendered_texts
    assert (
        "失败轨迹样本：trace-2 / execution / failed / SQL execution failed / SQLITE_ERROR / runtime_binding_drift"
        in rendered_texts
    )
    assert "安全阻断数：1" in rendered_texts


def test_report_export_service_carries_trusted_observability_into_share_sync_snippet() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-trusted-observability-share",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="本周经营表现是否稳定",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="汇总经营结果，并输出可信观测摘要。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": "经营表现整体稳定。"},
        follow_up_context={},
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )
    briefing = QuerySessionBriefingRead(
        exported_at=now,
        session_id=session.id,
        current_stage="completed",
        next_actions=[{"label": "继续复核", "reason": "先确认 SQL 与洞察证据。"}],
        metrics={"within_target_completion": True},
    )
    handoff = QuerySessionHandoffRead(
        exported_at=now,
        session_id=session.id,
        briefing=briefing,
        evidence_summary={
            "insight_summary": "经营表现整体稳定。",
            "dataset_count": 1,
            "chart_count": 1,
            "feedback_count": 0,
            "trusted_observability_summary": {
                "semantic_version": "semantic:demo-ds:42",
                "trace_event_count": 3,
                "trace_failed_stage_count": 1,
                "trace_failed_event_samples": [
                    {
                        "trace_id": "trace-2",
                        "stage": "execution",
                        "status": "failed",
                        "message": "SQL execution failed",
                        "error_type": "SQLITE_ERROR",
                        "risk_flags": ["runtime_binding_drift"],
                    }
                ],
                "safety_decision_count": 1,
                "normalized_repair_attempt_count": 2,
                "evidence_type_distribution": {
                    "trace_events": 3,
                    "semantic_context": 1,
                    "safety_decisions": 1,
                    "repair_attempts": 2,
                },
                "missing_evidence_distribution": {
                    "sql_generation_provenance": 1,
                },
            },
            "trusted_observability_evidence_type_distribution": {
                "trace_events": 3,
                "semantic_context": 1,
                "safety_decisions": 1,
                "repair_attempts": 2,
            },
            "trusted_observability_missing_evidence_distribution": {
                "sql_generation_provenance": 1,
            },
        },
    )

    share_markdown = service.render_session_share_markdown(session, briefing, handoff)

    assert "## 可信观测证据" in share_markdown
    assert (
        "失败轨迹样本：trace-2 / execution / failed / SQL execution failed / SQLITE_ERROR / runtime_binding_drift"
        in share_markdown
    )
    assert (
        "可信观测：证据 Trace 事件 3；修复尝试 2；安全决策 1；语义上下文 1，缺失 SQL 生成证据 1，语义版本 semantic:demo-ds:42"
        in share_markdown
    )
    assert "可信观测：证据 执行轨迹 3" not in share_markdown


def test_report_export_service_carries_result_quality_into_share_and_archive() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    session = QuerySessionRead(
        id="session-result-quality-export",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="本周经营表现是否稳定",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary="汇总经营结果，并输出可信质量摘要。",
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": "经营表现整体稳定，但仍需复核一条建议。"},
        follow_up_context={
            "result_quality": {
                "visualization": {
                    "coverage_status": "covered",
                    "chart_count": 2,
                    "non_empty_dataset_count": 2,
                    "chart_explanation_coverage": 1.0,
                    "chart_result_consistency_checked_count": 2,
                    "chart_result_mismatch_count": 0,
                    "warning_codes": ["chart_dataset_ref_drift"],
                },
                "insight": {
                    "coverage_status": "needs_review",
                    "statement_count": 4,
                    "evidence_ref_count": 4,
                    "actionable_suggestion_count": 1,
                    "suggestion_count": 2,
                    "suggestion_actionability_coverage": 0.5,
                    "warning_codes": ["insight_suggestion_without_action"],
                },
            }
        },
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )
    briefing = QuerySessionBriefingRead(
        exported_at=now,
        session_id=session.id,
        current_stage="completed",
        next_actions=[{"label": "继续复核", "reason": "先确认不可行动建议是否需要改写。"}],
        metrics={"within_target_completion": True},
    )
    handoff = QuerySessionHandoffRead(
        exported_at=now,
        session_id=session.id,
        briefing=briefing,
        evidence_summary={
            "insight_summary": "经营表现整体稳定，但仍需复核一条建议。",
            "dataset_count": 1,
            "chart_count": 2,
            "feedback_count": 0,
        },
        export_targets=[
            {
                "key": "share_md",
                "label": "Markdown 分享摘要",
                "filename": "share.md",
                "path": "/api/query-sessions/session-result-quality-export/export/share.md",
                "description": "一页分享摘要。",
                "recommended_for": "business",
            }
        ],
    )

    share_markdown = service.render_session_share_markdown(session, briefing, handoff)
    manifest = service.build_session_archive_manifest(session, briefing, handoff)
    archive_readme = service.render_session_archive_readme(manifest)

    assert "## 结果可信证据" in share_markdown
    assert "图表解释覆盖率：100%" in share_markdown
    assert "图表数据集引用漂移" in share_markdown
    assert "建议不可行动" in share_markdown
    assert "可信证据：图表 covered，洞察 needs_review，复核信号 图表数据集引用漂移 / 建议不可行动" in share_markdown
    assert manifest["result_quality"]["available"] is True
    assert "图表覆盖：covered（2 图 / 2 非空数据集）" in manifest["result_quality"][
        "summary_lines"
    ]
    assert manifest["result_quality"]["warning_labels"] == [
        "图表数据集引用漂移",
        "建议不可行动",
    ]
    assert "## 结果可信证据" in archive_readme
    assert "建议可行动率：50%（1/2）" in archive_readme


def test_report_export_service_redacts_raw_secrets_from_session_archive() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    raw_secret = "sk-queryarchive123456"
    session = QuerySessionRead(
        id="session-secret-archive",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question="最近 7 天门店营收",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary=f"provider_token={raw_secret}",
        understanding_trace={
            "provider": "api",
            "provider_response_preview": f"Authorization=Bearer {raw_secret}",
        },
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": f"token={raw_secret}"},
        follow_up_context={},
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )
    evidence_pack = QuerySessionEvidencePackRead(
        exported_at=now,
        session=session,
        summary={"provider_token": raw_secret},
        trace_summary={"provider_error": f"Bearer {raw_secret}"},
    )
    briefing = QuerySessionBriefingRead(
        exported_at=now,
        session_id=session.id,
        current_stage="completed",
        metrics={"provider_token": raw_secret},
    )
    handoff = QuerySessionHandoffRead(
        exported_at=now,
        session_id=session.id,
        briefing=briefing,
        evidence_summary={"provider_token": raw_secret},
        operational_highlights=[
            {"label": "provider", "detail": f"Authorization=Bearer {raw_secret}"}
        ],
    )

    archive_bytes = service.build_session_archive(
        session,
        evidence_pack,
        briefing,
        handoff,
    )

    with ZipFile(BytesIO(archive_bytes)) as archive:
        serialized_text_members = "\n".join(
            archive.read(name).decode("utf-8", errors="ignore")
            for name in archive.namelist()
            if not name.endswith(".pdf")
        )

    assert raw_secret not in serialized_text_members
    assert f"Bearer {raw_secret}" not in serialized_text_members
    assert "[redacted:query_archive_secret]" in serialized_text_members


def test_report_export_service_redaction_preserves_falsey_non_secret_values() -> None:
    service = ReportExportService()

    assert service.redact_session_export_text(0) == "0"
    assert service.redact_session_export_text(False) == "False"
    assert service.redact_session_export_text(None) == ""


def test_report_export_service_redacts_raw_secrets_from_direct_session_exports() -> None:
    service = ReportExportService()
    now = datetime.now(UTC)
    raw_secret = "sk-querydirect123456"
    session = QuerySessionRead(
        id="session-secret-direct",
        user_id="tester",
        user_role="analyst",
        datasource_id="demo-ds",
        raw_question=f"最近 7 天门店营收 token={raw_secret}",
        status=QuerySessionStatus.COMPLETED,
        approval_status=ApprovalStatus.APPROVED,
        understanding_summary=f"provider_token={raw_secret}",
        understanding_trace={"provider_response_preview": f"Authorization=Bearer {raw_secret}"},
        structured_request={},
        query_plan={},
        grounded_context={},
        sql_draft={"approval_required": True, "steps": []},
        execution_result=ExecutionResult(status="success"),
        chart_specs=[],
        insight_report={"summary": f"token={raw_secret}"},
        follow_up_context={},
        repair_attempts=[],
        state_history=[],
        audit_log=[],
        created_at=now,
        updated_at=now,
    )
    briefing = QuerySessionBriefingRead(
        exported_at=now,
        session_id=session.id,
        current_stage="completed",
        metrics={"provider_token": raw_secret},
    )
    handoff = QuerySessionHandoffRead(
        exported_at=now,
        session_id=session.id,
        briefing=briefing,
        evidence_summary={"insight_summary": f"Bearer {raw_secret}"},
        operational_highlights=[
            {"label": "provider", "detail": f"Authorization=Bearer {raw_secret}"}
        ],
    )

    manifest = service.build_session_archive_manifest(session, briefing, handoff)
    direct_exports = "\n".join(
        [
            service.render_session_html(session, briefing=briefing, handoff=handoff),
            service.render_session_briefing_markdown(briefing),
            service.render_session_handoff_markdown(handoff),
            service.render_session_share_markdown(session, briefing, handoff),
            service.render_session_archive_readme(manifest),
            json.dumps(manifest, ensure_ascii=False),
        ]
    )

    assert raw_secret not in direct_exports
    assert f"Bearer {raw_secret}" not in direct_exports
    assert "[redacted:query_archive_secret]" in direct_exports
