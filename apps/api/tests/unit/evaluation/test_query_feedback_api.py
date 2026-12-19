"""查询反馈 API 评测支撑测试。

覆盖 feedback submit/list/export 和 understanding feedback trace 展示契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.feedback.export_runtime_feedback import RuntimeFeedbackExporter

from app.main import app
from app.models.constants import RESULT_QUALITY_WARNING_LABELS
from tests.utils.client import TestClient
from tests.utils.demo_db import ANALYST_HEADERS, build_query_fixture


def test_query_session_feedback_submit_list_and_export(tmp_path: Path) -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收和毛利对比如何"},
            headers=ANALYST_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
            headers=ANALYST_HEADERS,
        )
        assert approve_response.status_code == 200

        feedback_response = client.post(
            f"/api/query-sessions/{session['id']}/feedback",
            json={
                "feedback_type": "result_quality",
                "helpful": True,
                "rating": 4,
                "comment": "图表和洞察都比较清晰",
                "tags": ["chart", "insight"],
                "ui_context": {
                    "page": "workbench",
                    "source": "session_card",
                    "result_quality_observed": True,
                    "result_quality_needs_review": True,
                    "result_quality_warning_codes": [
                        "dataset_without_chart",
                        "insight_suggestion_without_action",
                    ],
                    "result_quality_review_action": {
                        "key": "result_quality_review",
                        "target": "canvas",
                    },
                },
            },
            headers=ANALYST_HEADERS,
        )
        assert feedback_response.status_code == 200
        feedback = feedback_response.json()
        assert feedback["helpful"] is True
        assert feedback["rating"] == 4
        assert feedback["trace"]["runtime_backend"]
        assert "feedback_impact_summary" in feedback["trace"]
        assert "consumed" in feedback["trace"]["feedback_impact_summary"]
        assert feedback["trace"]["result_quality_summary"]["observed"] is True
        warning_codes = feedback["trace"]["result_quality_summary"]["warning_codes"]
        assert isinstance(warning_codes, list)
        assert feedback["trace"]["result_quality_summary"]["warning_labels"] == [
            RESULT_QUALITY_WARNING_LABELS.get(code, code) for code in warning_codes
        ]
        assert feedback["trace"]["semantic_context"] == session["semantic_context"]
        assert feedback["trace"]["semantic_context"]["semantic_version"]
        assert any(
            item["name"] == "营收"
            for item in feedback["trace"]["semantic_context"]["matched_metrics"]
        )
        assert session["sql_draft"]["steps"]
        assert feedback["trace"]["sql_draft"] == session["sql_draft"]
        sql_generation_provenance_count = sum(
            1
            for step in feedback["trace"]["sql_draft"]["steps"]
            if isinstance(step.get("derived_spec"), dict)
            and isinstance(step["derived_spec"].get("generation_provenance"), dict)
        )
        assert sql_generation_provenance_count > 0
        assert feedback["trace"]["trace_events"]
        assert any(
            event["stage"] == "understanding"
            for event in feedback["trace"]["trace_events"]
        )
        assert (
            feedback["trace"]["trusted_observability_summary"]["trace_event_count"]
            == len(feedback["trace"]["trace_events"])
        )
        assert feedback["trace"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ]["trace_events"] == len(feedback["trace"]["trace_events"])
        assert feedback["trace"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ]["semantic_context"] == 1
        assert feedback["trace"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ]["sql_generation_provenance"] == sql_generation_provenance_count

        list_response = client.get(f"/api/query-sessions/{session['id']}/feedback", headers=ANALYST_HEADERS)
        assert list_response.status_code == 200
        listed = list_response.json()
        assert len(listed) == 1
        assert listed[0]["comment"] == "图表和洞察都比较清晰"

        from app.core.database import SessionLocal

        db = SessionLocal()
        try:
            manifest = RuntimeFeedbackExporter().export(
                db=db,
                output_path=tmp_path / "runtime_feedback.jsonl",
            )
        finally:
            db.close()
        assert manifest["record_count"] >= 1
        assert (tmp_path / "runtime_feedback.jsonl").exists()
        exported_rows = [
            json.loads(line)
            for line in (tmp_path / "runtime_feedback.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        exported_feedback = next(item for item in exported_rows if item["feedback_id"] == feedback["id"])
        assert exported_feedback["tenant_id"] == session["tenant_id"]
        assert exported_feedback["trace"]["trace_events"] == feedback["trace"]["trace_events"]
        assert exported_feedback["trace"]["sql_draft"] == feedback["trace"]["sql_draft"]
        assert exported_feedback["trace"]["result_quality_summary"]["warning_labels"] == [
            RESULT_QUALITY_WARNING_LABELS.get(code, code)
            for code in exported_feedback["trace"]["result_quality_summary"]["warning_codes"]
        ]
        assert exported_feedback["trace"]["semantic_context"] == feedback["trace"]["semantic_context"]
        assert (
            exported_feedback["trace"]["trusted_observability_summary"][
                "trace_event_count"
            ]
            == len(exported_feedback["trace"]["trace_events"])
        )
        assert exported_feedback["trace"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ]["trace_events"] == len(exported_feedback["trace"]["trace_events"])
        assert exported_feedback["trace"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ]["semantic_context"] == 1
        assert exported_feedback["trace"]["trusted_observability_summary"][
            "evidence_type_distribution"
        ]["sql_generation_provenance"] == sql_generation_provenance_count
        assert exported_feedback["ui_context"]["result_quality_observed"] is True
        assert exported_feedback["ui_context"]["result_quality_warning_codes"] == [
            "dataset_without_chart",
            "insight_suggestion_without_action",
        ]
        assert exported_feedback["ui_context"]["result_quality_review_action"]["key"] == "result_quality_review"


def test_query_session_feedback_trace_surfaces_understanding_feedback_consumption() -> None:
    with TestClient(app) as client:
        datasource = build_query_fixture(client)

        def _create_completed_session() -> dict:
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
                headers=ANALYST_HEADERS,
            )
            assert session_response.status_code == 200
            session = session_response.json()

            approve_response = client.post(
                f"/api/query-sessions/{session['id']}/approval-decisions",
                json={"approved": True},
                headers=ANALYST_HEADERS,
            )
            assert approve_response.status_code == 200
            return approve_response.json()

        for _ in range(2):
            completed_session = _create_completed_session()
            feedback_response = client.post(
                f"/api/query-sessions/{completed_session['id']}/feedback",
                json={
                    "feedback_type": "result_quality",
                    "helpful": False,
                    "rating": 2,
                    "comment": "历史上这个对象经常识别偏掉。",
                    "tags": ["metric_mismatch", "needs_followup"],
                    "ui_context": {"page": "workbench"},
                },
                headers=ANALYST_HEADERS,
            )
            assert feedback_response.status_code == 200

        current_session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
            headers=ANALYST_HEADERS,
        )
        assert current_session_response.status_code == 200
        current_session = current_session_response.json()
        signal_trace = current_session["understanding_trace"]["feedback_signal_trace"]
        assert signal_trace["summary"]["active_signal_count"] >= 1
        assert "semantic_object_mismatch" in signal_trace["summary"]["active_signal_types"]

        feedback_response = client.post(
            f"/api/query-sessions/{current_session['id']}/feedback",
            json={
                "feedback_type": "workflow",
                "helpful": True,
                "rating": 4,
                "comment": "这次理解比之前稳了。",
                "tags": ["accepted"],
                "ui_context": {"page": "workbench"},
            },
            headers=ANALYST_HEADERS,
        )
        assert feedback_response.status_code == 200
        feedback_payload = feedback_response.json()
        impact_summary = feedback_payload["trace"]["feedback_impact_summary"]
        assert impact_summary["consumed"] is True
        assert "understanding" in impact_summary["consumers"]
