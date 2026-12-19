"""会话训练导出测试。

覆盖 completed session 导出、provider/fallback filter 和 bootstrap feedback origin 标记。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from evaluation.training import session_training_export as export_module
from evaluation.training.session_training_export import SessionTrainingExporter

from app.application.query_service_registry import query_service_registry
from app.core.database import SessionLocal
from app.main import app
from app.models.db import AuditLogModel, QuerySessionModel
from tests.utils.client import TestClient
from tests.utils.demo_db import build_query_fixture
from tests.utils.fake_llm import (
    FakeFallbackUnderstandingLLMService,
    FakeLocalPlanningLLMService,
    FakeLocalUnderstandingLLMService,
)

query_service = query_service_registry.query_service


class FakeTrainingInsightLLMService:
    async def run_stage(self, stage: str, *, route_score: int, variables: dict, executor):  # type: ignore[no-untyped-def]
        payload = executor(
            "system",
            "user",
            type("Decision", (), {"model": "training-local-insight", "provider": "local"})(),
            1,
            type(
                "ProviderResponse",
                (),
                {
                    "content": json.dumps(
                        {
                            "summary": "本地测试洞察摘要。",
                            "suggestions": [
                                {
                                    "level": "B",
                                    "statement": "建议继续验证训练导出链路。",
                                    "evidence_refs": ["dataset:main"],
                                    "confidence": 0.72,
                                    "actionability": True,
                                }
                            ],
                        },
                        ensure_ascii=False,
                    )
                },
            )(),
        )
        return payload, {
            "stage": stage,
            "provider": "local",
            "model": "training-local-insight",
            "attempts": 1,
            "prompt_tokens": 64,
            "completion_tokens": 32,
            "total_tokens": 96,
            "estimated_cost": 0.0,
            "used_fallback": False,
            "reason": "test-local-training-insight",
        }


def test_session_training_export_writes_completed_sessions(tmp_path: Path) -> None:
    original_llm_service = query_service.understanding_service.llm_service
    original_planning_llm_service = query_service.planning_service.llm_service
    original_insight_llm_service = query_service.insight_service.llm_service
    original_backend = query_service.settings.llm_backend
    try:
        query_service.understanding_service.llm_service = FakeLocalUnderstandingLLMService()
        query_service.planning_service.llm_service = FakeLocalPlanningLLMService()
        query_service.insight_service.llm_service = FakeTrainingInsightLLMService()
        query_service.settings.llm_backend = "local_hybrid_api"
        with TestClient(app) as client:
            datasource = build_query_fixture(client)
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "最近30天店铺销售额对比如何"},
            )
            assert session_response.status_code == 200
            session = session_response.json()
            approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
            assert approve_response.status_code == 200

        with SessionLocal() as db:
            exporter = SessionTrainingExporter(db)
            manifest = exporter.export(output_dir=tmp_path / "session-exports")
    finally:
        query_service.understanding_service.llm_service = original_llm_service
        query_service.planning_service.llm_service = original_planning_llm_service
        query_service.insight_service.llm_service = original_insight_llm_service
        query_service.settings.llm_backend = original_backend

    nl_ir_path = tmp_path / "session-exports" / "session_nl_ir.jsonl"
    ir_sql_path = tmp_path / "session-exports" / "session_ir_sql.jsonl"
    insight_path = tmp_path / "session-exports" / "session_result_insight.jsonl"
    assert manifest["session_count"] >= 1
    assert nl_ir_path.exists()
    assert ir_sql_path.exists()
    assert insight_path.exists()

    nl_ir_rows = [json.loads(line) for line in nl_ir_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert nl_ir_rows
    assert all(row["task"] == "nl_to_ir" for row in nl_ir_rows)
    assert any(row["trace"]["provider"] == "local" for row in nl_ir_rows)
    assert manifest["provider_distribution"].get("local", 0) >= 1


def test_session_training_export_supports_provider_and_fallback_filters(tmp_path: Path) -> None:
    original_llm_service = query_service.understanding_service.llm_service
    original_planning_llm_service = query_service.planning_service.llm_service
    original_insight_llm_service = query_service.insight_service.llm_service
    original_backend = query_service.settings.llm_backend
    try:
        query_service.planning_service.llm_service = FakeLocalPlanningLLMService()
        query_service.insight_service.llm_service = FakeTrainingInsightLLMService()
        with TestClient(app) as client:
            datasource = build_query_fixture(client)

            query_service.understanding_service.llm_service = FakeLocalUnderstandingLLMService()
            query_service.settings.llm_backend = "local_hybrid_api"
            local_session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "最近30天店铺销售额对比如何"},
            )
            assert local_session_response.status_code == 200
            local_session = local_session_response.json()
            approve_local = client.post(f"/api/query-sessions/{local_session['id']}/approval-decisions", json={"approved": True})
            assert approve_local.status_code == 200

            query_service.understanding_service.llm_service = FakeFallbackUnderstandingLLMService()
            fallback_session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "上个月各门店营业额对比如何"},
            )
            assert fallback_session_response.status_code == 200
            fallback_session = fallback_session_response.json()
            if fallback_session["status"] == "clarify_pending":
                clarify_response = client.post(
                    f"/api/query-sessions/{fallback_session['id']}/clarification-responses",
                    json={"answers": {"time_range": "上个月"}},
                )
                assert clarify_response.status_code == 200
                fallback_session = clarify_response.json()
            approve_fallback = client.post(f"/api/query-sessions/{fallback_session['id']}/approval-decisions", json={"approved": True})
            assert approve_fallback.status_code == 200

        with SessionLocal() as db:
            exporter = SessionTrainingExporter(db)
            local_manifest = exporter.export(output_dir=tmp_path / "local-only", provider="local")
            fallback_manifest = exporter.export(output_dir=tmp_path / "fallback-only", fallback_only=True)
    finally:
        query_service.understanding_service.llm_service = original_llm_service
        query_service.planning_service.llm_service = original_planning_llm_service
        query_service.insight_service.llm_service = original_insight_llm_service
        query_service.settings.llm_backend = original_backend

    local_rows = [
        json.loads(line)
        for line in (tmp_path / "local-only" / "session_nl_ir.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    fallback_rows = [
        json.loads(line)
        for line in (tmp_path / "fallback-only" / "session_nl_ir.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert local_rows
    assert fallback_rows
    assert all(row["trace"]["provider"] == "local" for row in local_rows)
    assert all(bool(row["trace"]["used_fallback"]) for row in fallback_rows)
    assert local_manifest["provider_distribution"]["local"] >= 1
    assert fallback_manifest["fallback_session_count"] >= 1


def test_session_training_export_marks_bootstrap_feedback_origin(tmp_path: Path) -> None:
    original_llm_service = query_service.understanding_service.llm_service
    original_planning_llm_service = query_service.planning_service.llm_service
    original_insight_llm_service = query_service.insight_service.llm_service
    original_backend = query_service.settings.llm_backend
    try:
        query_service.understanding_service.llm_service = FakeLocalUnderstandingLLMService()
        query_service.planning_service.llm_service = FakeLocalPlanningLLMService()
        query_service.insight_service.llm_service = FakeTrainingInsightLLMService()
        query_service.settings.llm_backend = "local_hybrid_api"
        with TestClient(app) as client:
            datasource = build_query_fixture(client)
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "最近30天各门店营收和毛利对比如何"},
            )
            assert session_response.status_code == 200
            session = session_response.json()
            approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
            assert approve_response.status_code == 200
            feedback_response = client.post(
                f"/api/query-sessions/{session['id']}/feedback",
                json={
                    "feedback_type": "result_quality",
                    "helpful": True,
                    "rating": 5,
                    "comment": "bootstrap signal",
                    "tags": ["bootstrap"],
                    "ui_context": {"page": "query_workbench", "source": "bootstrap_training_signals"},
                },
            )
            assert feedback_response.status_code == 200

        with SessionLocal() as db:
            exporter = SessionTrainingExporter(db)
            manifest = exporter.export(output_dir=tmp_path / "session-exports", datasource_id=datasource["id"])
    finally:
        query_service.understanding_service.llm_service = original_llm_service
        query_service.planning_service.llm_service = original_planning_llm_service
        query_service.insight_service.llm_service = original_insight_llm_service
        query_service.settings.llm_backend = original_backend

    nl_ir_rows = [
        json.loads(line)
        for line in (tmp_path / "session-exports" / "session_nl_ir.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert manifest["bootstrap_session_count"] >= 1
    assert len(nl_ir_rows) == 1
    assert nl_ir_rows[0]["bootstrap_source"] is True
    assert nl_ir_rows[0]["bootstrap_feedback_count"] == 1


def test_session_training_export_falls_back_to_feedback_trace_when_audit_missing(
    tmp_path: Path,
) -> None:
    original_llm_service = query_service.understanding_service.llm_service
    original_planning_llm_service = query_service.planning_service.llm_service
    original_insight_llm_service = query_service.insight_service.llm_service
    original_backend = query_service.settings.llm_backend
    try:
        query_service.understanding_service.llm_service = FakeLocalUnderstandingLLMService()
        query_service.planning_service.llm_service = FakeLocalPlanningLLMService()
        query_service.insight_service.llm_service = FakeTrainingInsightLLMService()
        query_service.settings.llm_backend = "local_hybrid_api"
        with TestClient(app) as client:
            datasource = build_query_fixture(client)
            session_response = client.post(
                "/api/query-sessions",
                json={"datasource_id": datasource["id"], "question": "最近30天各门店销售额走势如何"},
            )
            assert session_response.status_code == 200
            session = session_response.json()
            approve_response = client.post(
                f"/api/query-sessions/{session['id']}/approval-decisions",
                json={"approved": True},
            )
            assert approve_response.status_code == 200
            feedback_response = client.post(
                f"/api/query-sessions/{session['id']}/feedback",
                json={
                    "feedback_type": "result_quality",
                    "helpful": True,
                    "rating": 5,
                    "comment": "model-backed trace fallback sample",
                    "tags": ["runtime", "accepted"],
                    "ui_context": {"page": "query_workbench", "source": "runtime_feedback_smoke"},
                },
            )
            assert feedback_response.status_code == 200

        with SessionLocal() as db:
            session_row = db.get(QuerySessionModel, session["id"])
            assert session_row is not None
            session_row.audit_log_json = []
            db.query(AuditLogModel).filter(AuditLogModel.entity_id == session["id"]).delete(
                synchronize_session=False,
            )
            db.commit()

            exporter = SessionTrainingExporter(db)
            manifest = exporter.export(
                output_dir=tmp_path / "session-exports",
                datasource_id=datasource["id"],
            )
    finally:
        query_service.understanding_service.llm_service = original_llm_service
        query_service.planning_service.llm_service = original_planning_llm_service
        query_service.insight_service.llm_service = original_insight_llm_service
        query_service.settings.llm_backend = original_backend

    nl_ir_rows = [
        json.loads(line)
        for line in (tmp_path / "session-exports" / "session_nl_ir.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    exported_row = next(row for row in nl_ir_rows if row["id"] == session["id"])
    assert exported_row["trace"]["provider"] == "local"
    assert exported_row["trace"]["model"] == "xiyan_sql_qwencoder_7b"
    assert manifest["provider_distribution"]["local"] >= 1


def test_session_training_export_cli_accepts_explicit_system_database_url(
    monkeypatch, tmp_path: Path, capsys
) -> None:
    calls: dict[str, object] = {}

    class FakeDb:
        def __enter__(self) -> FakeDb:
            calls["entered_db"] = self
            return self

        def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
            calls["closed_db"] = self

    class FakeExporter:
        def __init__(self, db: object) -> None:
            calls["exporter_db"] = db

        def export(self, *, output_dir: Path, **kwargs: object) -> dict[str, object]:
            calls["output_dir"] = output_dir
            calls["export_kwargs"] = kwargs
            return {"output_dir": str(output_dir), "session_count": 0}

    class FakeEngine:
        def dispose(self) -> None:
            calls["disposed_engine"] = self

    def fake_build_engine_kwargs(database_url: str, settings: object) -> tuple[dict[str, object], dict[str, object]]:
        calls["build_engine_database_url"] = database_url
        calls["build_engine_settings"] = settings
        return {"pool_pre_ping": True}, {"check_same_thread": False}

    def fake_create_engine(database_url: str, **kwargs: object) -> FakeEngine:
        calls["create_engine_database_url"] = database_url
        calls["create_engine_kwargs"] = kwargs
        fake_engine = FakeEngine()
        calls["created_engine"] = fake_engine
        return fake_engine

    def fake_sessionmaker(**kwargs: object):
        calls["sessionmaker_kwargs"] = kwargs
        return FakeDb

    monkeypatch.setattr(export_module, "SessionTrainingExporter", FakeExporter)
    monkeypatch.setattr(export_module, "_build_engine_kwargs", fake_build_engine_kwargs, raising=False)
    monkeypatch.setattr(export_module, "create_engine", fake_create_engine, raising=False)
    monkeypatch.setattr(export_module, "sessionmaker", fake_sessionmaker, raising=False)
    monkeypatch.setattr(export_module, "get_settings", lambda: object(), raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "session_training_export.py",
            "--system-database-url",
            "sqlite:///runtime/runtime-feedback-smoke-system.db",
            "--output-dir",
            str(tmp_path / "session-exports"),
        ],
    )

    export_module.main()

    output = json.loads(capsys.readouterr().out)
    assert output["session_count"] == 0
    assert calls["build_engine_database_url"] == "sqlite:///runtime/runtime-feedback-smoke-system.db"
    assert calls["create_engine_database_url"] == "sqlite:///runtime/runtime-feedback-smoke-system.db"
    assert calls["sessionmaker_kwargs"] == {
        "bind": calls["created_engine"],
        "autoflush": False,
        "autocommit": False,
        "expire_on_commit": False,
    }
    assert calls["exporter_db"] is calls["entered_db"]
    assert calls["closed_db"] is calls["entered_db"]
    assert calls["disposed_engine"] is calls["created_engine"]
