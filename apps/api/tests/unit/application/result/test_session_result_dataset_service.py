"""result application 会话结果存储测试。

覆盖结果数据集双写双读、session row execution result 回填、状态历史和修复尝试全量表保留。
不覆盖图表推荐和洞察生成。
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

from app.application.audit.service import AuditService
from app.application.query.session_lifecycle import SessionLifecycleService
from app.application.query.session_projection import SessionProjectionService
from app.application.query.session_repair_attempts import SessionRepairAttemptService
from app.application.query.session_state_history import SessionStateHistoryService
from app.application.result.session_result_dataset import SessionResultDatasetService
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.request_context import RequestContext
from app.domain.result.chart_service import ChartService
from app.domain.result.result_service import ResultService
from app.models.db import (
    DatasourceModel,
    QuerySessionModel,
    QuerySessionResultDatasetModel,
    SessionRepairAttemptModel,
)
from app.models.enums import ApprovalStatus, QuerySessionStatus, UserRole
from app.models.schemas import (
    ExecutionDataset,
    ExecutionResult,
    SemanticConfig,
    StructuredQueryRequest,
)

Base.metadata.create_all(bind=engine)


def _build_session(db, *, tenant_id: str) -> QuerySessionModel:  # type: ignore[no-untyped-def]
    datasource = DatasourceModel(
        tenant_id=tenant_id,
        name=f"result-storage-{uuid4().hex[:8]}",
        db_type="sqlite",
        database_name=":memory:",
        status="ready",
    )
    db.add(datasource)
    db.flush()
    session = QuerySessionModel(
        tenant_id=tenant_id,
        user_id="tester",
        user_role="admin",
        datasource_id=datasource.id,
        raw_question="测试结果集拆分",
        status=QuerySessionStatus.COMPLETED.value,
        approval_status=ApprovalStatus.APPROVED.value,
        structured_request_json=StructuredQueryRequest(source_question="测试结果集拆分").model_dump(mode="json"),
        state_history_json=[],
        audit_log_json=[],
    )
    db.add(session)
    db.flush()
    return session


def _build_result() -> ExecutionResult:
    return ExecutionResult(
        status="success",
        elapsed_ms=42,
        warnings=["ok"],
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主结果集",
                columns=["门店", "营收"],
                rows=[{"门店": "朝阳店", "营收": 1280.5}],
                row_count=1,
            )
        ],
    )


def test_session_result_dataset_service_adapts_summary_only_restores() -> None:
    service = SessionResultDatasetService(get_settings())
    session = SimpleNamespace(
        execution_result_json={
            "session_status": "completed",
            "approval_status": "approved",
            "execution_status": "success",
            "dataset_count": 1,
            "chart_count": 1,
        }
    )

    payload = service.load_execution_result_payload(None, session)  # type: ignore[arg-type]
    result = ExecutionResult.model_validate(payload)

    assert result.status == "success"
    assert result.datasets == []
    assert result.derived_metrics["restored_execution_summary"]["dataset_count"] == 1
    assert "明细结果集不可用" in result.warnings[0]


def test_session_result_dataset_service_dual_write_and_dual_read(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_result_dataset_storage_enabled", True)
    monkeypatch.setattr(settings, "session_result_prefer_storage_read", True)
    monkeypatch.setattr(settings, "session_result_allow_session_row_fallback", True)
    monkeypatch.setattr(settings, "session_result_session_row_payload_mode", "summary")

    tenant_id = f"tenant-{uuid4().hex[:8]}"
    service = SessionResultDatasetService(settings)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        result = _build_result()
        session.execution_result_json = service.store_execution_result(db, session, result)
        db.commit()
        db.refresh(session)

        stored_rows = (
            db.query(QuerySessionResultDatasetModel)
            .filter(QuerySessionResultDatasetModel.session_id == session.id)
            .all()
        )
        assert len(stored_rows) == 1
        assert session.execution_result_json["dataset_count"] == 1
        assert session.execution_result_json["datasets"] == []
        assert session.execution_result_json["dataset_storage"]["dataset_count"] == 1

        loaded = service.load_execution_result(db, session)
        assert loaded is not None
        assert loaded.datasets[0].rows[0]["营收"] == 1280.5

        report = service.build_storage_report(db, tenant_id=tenant_id, limit=20)
        assert report["summary"]["session_with_storage_dataset_rows_count"] == 1
        assert report["summary"]["storage_consistent_session_count"] == 1
        assert report["summary"]["summary_mode_ready_session_count"] == 1
        assert report["summary"]["recommended_session_row_payload_mode"] == "summary"


def test_session_projection_service_reads_storage_backed_execution_result(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_result_dataset_storage_enabled", True)
    monkeypatch.setattr(settings, "session_result_prefer_storage_read", True)
    monkeypatch.setattr(settings, "session_result_allow_session_row_fallback", True)
    monkeypatch.setattr(settings, "session_result_session_row_payload_mode", "summary")

    tenant_id = f"tenant-{uuid4().hex[:8]}"
    service = SessionResultDatasetService(settings)
    state_history_service = SessionStateHistoryService(settings)
    repair_attempt_service = SessionRepairAttemptService(settings)
    audit_service = AuditService()
    projection = SessionProjectionService(
        ResultService(),
        ChartService(),
        service,
        state_history_service,
        repair_attempt_service,
        audit_service,
    )
    actor = RequestContext(user_id="admin", user_role=UserRole.ADMIN, tenant_id=tenant_id)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        session.execution_result_json = service.store_execution_result(db, session, _build_result())
        db.commit()
        db.refresh(session)

        serialized = projection.serialize(session, db=db, actor=actor, semantic=SemanticConfig())
        assert serialized.execution_result is not None
        assert serialized.execution_result.datasets[0].title == "主结果集"
        assert serialized.execution_result.datasets[0].rows[0]["门店"] == "朝阳店"


def test_session_result_dataset_service_backfills_session_row_execution_results(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_result_dataset_storage_enabled", True)
    monkeypatch.setattr(settings, "session_result_prefer_storage_read", True)
    monkeypatch.setattr(settings, "session_result_allow_session_row_fallback", True)
    monkeypatch.setattr(settings, "session_result_session_row_payload_mode", "summary")
    monkeypatch.setattr(settings, "session_result_backfill_batch_size", 20)

    tenant_id = f"tenant-{uuid4().hex[:8]}"
    service = SessionResultDatasetService(settings)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        session.execution_result_json = _build_result().model_dump(mode="json")
        db.commit()
        db.refresh(session)

        result = service.backfill_execution_results(db, tenant_id=tenant_id, limit=20, commit=True)
        db.refresh(session)

        stored_rows = (
            db.query(QuerySessionResultDatasetModel)
            .filter(QuerySessionResultDatasetModel.session_id == session.id)
            .all()
        )
        assert result["summary"]["backfilled_session_count"] == 1
        assert len(stored_rows) == 1
        assert session.execution_result_json["datasets"] == []
        loaded = service.load_execution_result(db, session)
        assert loaded is not None
        assert loaded.datasets[0].row_count == 1


def test_session_state_history_service_keeps_full_table_and_bounded_embedded_tail(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_state_history_embedded_tail_limit", 2)

    tenant_id = f"tenant-{uuid4().hex[:8]}"
    state_history_service = SessionStateHistoryService(settings)
    audit_service = AuditService()
    lifecycle_service = SessionLifecycleService(audit_service, state_history_service)
    repair_attempt_service = SessionRepairAttemptService(settings)
    projection = SessionProjectionService(
        ResultService(),
        ChartService(),
        SessionResultDatasetService(settings),
        state_history_service,
        repair_attempt_service,
        audit_service,
    )
    actor = RequestContext(user_id="admin", user_role=UserRole.ADMIN, tenant_id=tenant_id)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        lifecycle_service.transition_state(
            session,
            QuerySessionStatus.UNDERSTANDING,
            actor,
            module="understanding",
            note="开始理解",
        )
        lifecycle_service.transition_state(
            session,
            QuerySessionStatus.PLANNED,
            actor,
            module="planning",
            note="完成规划",
        )
        lifecycle_service.transition_state(
            session,
            QuerySessionStatus.SQL_DRAFT_READY,
            actor,
            module="sql",
            note="草案就绪",
        )
        db.commit()
        db.refresh(session)

        assert len(session.state_history_json or []) == 2
        timeline = state_history_service.load_timeline(db, session)
        assert len(timeline) == 3
        assert timeline[0]["to_status"] == QuerySessionStatus.UNDERSTANDING.value
        assert timeline[-1]["to_status"] == QuerySessionStatus.SQL_DRAFT_READY.value

        serialized = projection.serialize(session, db=db)
        assert len(serialized.state_history) == 3


def test_session_repair_attempt_service_keeps_full_table_and_bounded_embedded_tail(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_repair_attempt_embedded_tail_limit", 2)
    tenant_id = f"tenant-{uuid4().hex[:8]}"
    service = SessionRepairAttemptService(settings)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        merged = service.append_attempts(
            db,
            session,
            [
                {"attempt_no": 1, "trigger": "preflight", "status": "succeeded", "strategy": "A", "timestamp": "2026-04-09T00:00:00+00:00"},
                {"attempt_no": 2, "trigger": "runtime", "status": "failed", "strategy": "B", "timestamp": "2026-04-09T00:01:00+00:00"},
                {"attempt_no": 3, "trigger": "runtime", "status": "succeeded", "strategy": "C", "timestamp": "2026-04-09T00:02:00+00:00"},
            ],
        )
        db.commit()
        db.refresh(session)

        assert len(merged) == 3
        assert len(session.repair_attempts_json or []) == 2
        rows = (
            db.query(SessionRepairAttemptModel)
            .filter(SessionRepairAttemptModel.session_id == session.id)
            .order_by(SessionRepairAttemptModel.attempt_index.asc())
            .all()
        )
        assert len(rows) == 3
        loaded = service.load_attempts(db, session)
        assert len(loaded) == 3
        assert loaded[-1]["strategy"] == "C"


def test_audit_service_keeps_full_trace_and_bounded_embedded_tail(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_audit_log_embedded_tail_limit", 2)
    tenant_id = f"tenant-{uuid4().hex[:8]}"
    actor = RequestContext(user_id="admin", user_role=UserRole.ADMIN, tenant_id=tenant_id)
    audit_service = AuditService(settings)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        audit_service.append_session_event(session, actor, "llm_understanding_used", {"provider": "local"})
        audit_service.append_session_event(session, actor, "sql_draft_ready", {"steps": 1})
        audit_service.append_session_event(session, actor, "completed", {"datasets": 1})
        db.commit()
        db.refresh(session)

        assert len(session.audit_log_json or []) == 2
        loaded = audit_service.load_session_events(db, session)
        assert len(loaded) == 3
        assert audit_service.latest_session_payload(db, session, "llm_understanding_used") == {"provider": "local"}


def test_session_repair_attempt_service_backfills_embedded_attempts(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_repair_attempt_embedded_tail_limit", 2)
    tenant_id = f"tenant-{uuid4().hex[:8]}"
    service = SessionRepairAttemptService(settings)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        session.repair_attempts_json = [
            {"attempt_no": 1, "trigger": "preflight", "status": "succeeded", "strategy": "A"},
            {"attempt_no": 2, "trigger": "runtime", "status": "failed", "strategy": "B"},
        ]
        db.commit()

        payload = service.backfill_attempts(db, tenant_id=tenant_id, commit=True)
        db.refresh(session)

        assert payload["summary"]["backfilled_session_count"] == 1
        assert service.count_attempts(db, session.id) == 2


def test_audit_service_backfills_embedded_session_events(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    settings = get_settings()
    monkeypatch.setattr(settings, "session_audit_log_embedded_tail_limit", 2)
    tenant_id = f"tenant-{uuid4().hex[:8]}"
    service = AuditService(settings)

    with SessionLocal() as db:
        session = _build_session(db, tenant_id=tenant_id)
        session.audit_log_json = [
            {"action": "llm_understanding_used", "payload": {"provider": "local"}, "timestamp": "2026-04-09T00:00:00+00:00"},
            {"action": "sql_draft_ready", "payload": {"steps": 1}, "timestamp": "2026-04-09T00:01:00+00:00"},
        ]
        db.commit()

        payload = service.backfill_session_events(db, tenant_id=tenant_id, commit=True)
        assert payload["summary"]["backfilled_session_count"] == 1
        assert len(service.load_session_events(db, session)) == 2
