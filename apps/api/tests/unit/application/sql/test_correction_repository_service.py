"""sql application 修正库服务测试。

覆盖 correction repository 精确召回、签名回退召回、防危险错配和 repair 策略优先级调整。
不覆盖 SQL repair runtime loop 的全部策略序列。
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.application.sql.correction_repository import CorrectionRepositoryService
from app.application.sql.repair_service import SQLRepairService
from app.core.database import Base
from app.models.db import CorrectionRepositoryModel, DatasourceModel, QuerySessionModel
from app.models.enums import ExecutionErrorType
from app.models.schemas import (
    ExecutionResult,
    QueryPlan,
    SemanticConfig,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)


@pytest.fixture
def repository_db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        bind=engine,
        tables=[
            DatasourceModel.__table__,
            CorrectionRepositoryModel.__table__,
        ],
    )
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = session_factory()
    db.add(
        DatasourceModel(
            id="ds1",
            tenant_id="tenant-a",
            name="demo-ds",
            db_type="sqlite",
            database_name="demo.sqlite",
        )
    )
    db.commit()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _build_runtime_session() -> QuerySessionModel:
    return QuerySessionModel(
        id="session-1",
        tenant_id="tenant-a",
        user_id="analyst-1",
        user_role="analyst",
        datasource_id="ds1",
        raw_question="最近7天各门店营收怎么样",
        status="failed",
        structured_request_json={
            "business_object": "orders",
            "metrics": ["total_revenue"],
            "dimensions": ["store_name"],
            "filters": [],
            "time_range": {"start": "2026-03-01", "end": "2026-03-07"},
        },
    )


def _build_empty_result_draft(sql: str = "SELECT 1") -> SqlDraft:
    return SqlDraft(
        approval_required=True,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql=sql,
                rationale="test",
            )
        ],
    )


def test_correction_repository_recall_exact_match(repository_db: Session) -> None:
    repair_service = SQLRepairService()
    correction_service = CorrectionRepositoryService()
    repair_service.attach_correction_repository_service(correction_service)

    session = _build_runtime_session()
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.OBJECT_NOT_FOUND,
        message="no such column: store_id",
        failed_step_id="main",
    )
    correction_service.record_successful_attempts(
        repository_db,
        session,
        [
            {
                "attempt_no": 1,
                "status": "succeeded",
                "trigger": "runtime",
                "strategy": "将维度 store_name 的字段从 store_id 映射为 store_name",
                "categories": ["missing_column"],
            }
        ],
        failure=failure,
    )
    repository_db.commit()

    recall = correction_service.recall_strategy_categories(
        repository_db,
        tenant_id="tenant-a",
        datasource_id="ds1",
        trigger="runtime",
        request_payload=session.structured_request_json,
        failure=failure,
    )

    assert recall["match_mode"] == "exact"
    assert recall["candidate_count"] == 1
    assert recall["suggested_categories"][0] == "missing_column"
    assert recall["safety_filtered_count"] == 0


def test_correction_repository_recall_fallback_match_for_stale_signature_entry(
    repository_db: Session,
) -> None:
    repository_db.add(
        CorrectionRepositoryModel(
            id="corr-stale-signature",
            tenant_id="tenant-a",
            datasource_id="ds1",
            trigger="runtime",
            error_type=ExecutionErrorType.EMPTY_RESULT,
            primary_category="time_range_expand",
            categories_json=["time_range_expand"],
            issue_signature="stale-signature",
            fix_signature="stale-fix",
            strategy_text="扩大时间窗口以缓解空结果问题",
            usage_count=4,
            success_count=4,
            issue_snapshot_json={
                "trigger": "runtime",
                "error_type": ExecutionErrorType.EMPTY_RESULT,
                "primary_category": "time_range_expand",
                "categories": ["time_range_expand"],
                "business_object": "orders",
                "metrics": ["total_revenue"],
                "dimensions": ["store_name"],
                "filter_dimensions": [],
                "has_filters": False,
                "time_range_present": True,
                "normalized_issue_message": "",
                "failed_step_id": "",
            },
            fix_snapshot_json={"categories": ["time_range_expand"], "strategy": "扩大时间窗口以缓解空结果问题"},
            sample_payload_json={},
            last_applied_at=datetime.now(UTC),
        )
    )
    repository_db.commit()

    recall = CorrectionRepositoryService().recall_strategy_categories(
        repository_db,
        tenant_id="tenant-a",
        datasource_id="ds1",
        trigger="runtime",
        request_payload={
            "business_object": "orders",
            "metrics": ["total_revenue"],
            "dimensions": ["store_name"],
            "filters": [],
            "time_range": {"start": "2026-03-01", "end": "2026-03-07"},
        },
        failure=ExecutionResult(
            status="failed",
            error_type=ExecutionErrorType.EMPTY_RESULT,
            message="结果为空",
        ),
    )

    assert recall["match_mode"] == "fallback"
    assert recall["candidate_count"] == 1
    assert recall["suggested_categories"][0] == "time_range_expand"


def test_correction_repository_blocks_dangerous_mismatch(repository_db: Session) -> None:
    repository_db.add(
        CorrectionRepositoryModel(
            id="corr-dangerous",
            tenant_id="tenant-a",
            datasource_id="ds1",
            trigger="runtime",
            error_type=ExecutionErrorType.OBJECT_NOT_FOUND,
            primary_category="missing_column",
            categories_json=["missing_column"],
            issue_signature="dangerous-signature",
            fix_signature="dangerous-fix",
            strategy_text="将维度 customer_name 的字段从 customer_id 映射为 customer_name",
            usage_count=2,
            success_count=2,
            issue_snapshot_json={
                "trigger": "runtime",
                "error_type": ExecutionErrorType.OBJECT_NOT_FOUND,
                "primary_category": "missing_column",
                "categories": ["missing_column"],
                "business_object": "orders",
                "metrics": ["total_revenue"],
                "dimensions": ["store_name"],
                "filter_dimensions": [],
                "has_filters": False,
                "time_range_present": False,
                "missing_identifier": "customer_id",
                "normalized_issue_message": "no such column: customer_id",
                "failed_step_id": "main",
            },
            fix_snapshot_json={"categories": ["missing_column"], "strategy": "映射 customer_id -> customer_name"},
            sample_payload_json={},
            last_applied_at=datetime.now(UTC),
        )
    )
    repository_db.commit()

    recall = CorrectionRepositoryService().recall_strategy_categories(
        repository_db,
        tenant_id="tenant-a",
        datasource_id="ds1",
        trigger="runtime",
        request_payload={
            "business_object": "orders",
            "metrics": ["total_revenue"],
            "dimensions": ["store_name"],
            "filters": [],
        },
        failure=ExecutionResult(
            status="failed",
            error_type=ExecutionErrorType.OBJECT_NOT_FOUND,
            message="no such column: store_id",
            failed_step_id="main",
        ),
    )

    assert recall["match_mode"] == "none"
    assert recall["candidate_count"] == 0
    assert recall["safety_filtered_count"] == 1


def test_correction_repository_recall_returns_none_when_no_candidate(repository_db: Session) -> None:
    recall = CorrectionRepositoryService().recall_strategy_categories(
        repository_db,
        tenant_id="tenant-a",
        datasource_id="ds1",
        trigger="runtime",
        request_payload={
            "business_object": "orders",
            "metrics": ["total_revenue"],
            "dimensions": ["store_name"],
            "filters": [],
        },
        failure=ExecutionResult(
            status="failed",
            error_type=ExecutionErrorType.UNKNOWN,
            message="still failing",
        ),
    )

    assert recall["match_mode"] == "none"
    assert recall["candidate_count"] == 0


def test_attempt_repair_uses_repository_priority_to_reorder_empty_result_strategies(
    repository_db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = SQLRepairService()
    correction_service = CorrectionRepositoryService()
    service.attach_correction_repository_service(correction_service)

    session = _build_runtime_session()
    session.structured_request_json = {
        "business_object": "orders",
        "metrics": ["total_revenue"],
        "dimensions": ["store_name"],
        "filters": [{"dimension_name": "store_name", "operator": "=", "value": "朝阳店"}],
        "time_range": {"start": "2026-03-01", "end": "2026-03-07"},
    }
    failure = ExecutionResult(
        status="failed",
        error_type=ExecutionErrorType.EMPTY_RESULT,
        message="query success but empty",
    )
    correction_service.record_successful_attempts(
        repository_db,
        session,
        [
            {
                "attempt_no": 1,
                "status": "succeeded",
                "trigger": "runtime",
                "strategy": "扩大时间窗口以缓解空结果问题",
                "categories": ["time_range_expand"],
            }
        ],
        failure=failure,
    )
    repository_db.commit()

    captured_requests: list[StructuredQueryRequest] = []
    draft_counter = {"value": 0}

    def fake_prepare_repair_baseline(*args, **kwargs):  # type: ignore[no-untyped-def]
        request = StructuredQueryRequest(
            business_object="orders",
            metrics=["total_revenue"],
            dimensions=["store_name"],
            filters=[{"dimension_name": "store_name", "operator": "=", "value": "朝阳店"}],
            time_range={"start": "2026-03-01", "end": "2026-03-07"},
        )
        plan = QueryPlan(strategy="single_sql", steps=[])
        semantic = SemanticConfig()
        draft = _build_empty_result_draft("SELECT 1")
        return request, plan, semantic, draft, [], False, False

    def fake_generate(request, plan, grounded_context, semantic, row_limit):  # type: ignore[no-untyped-def]
        captured_requests.append(request.model_copy(deep=True))
        draft_counter["value"] += 1
        return _build_empty_result_draft(f"SELECT {draft_counter['value']}")

    def fake_execute(*args, **kwargs):  # type: ignore[no-untyped-def]
        raise HTTPException(
            status_code=400,
            detail=ExecutionResult(
                status="failed",
                error_type=ExecutionErrorType.UNKNOWN,
                message="still failing",
            ).model_dump(mode="json"),
        )

    monkeypatch.setattr(
        service.baseline_preparer,
        "prepare",
        fake_prepare_repair_baseline,
    )
    monkeypatch.setattr(
        service.strategy_application,
        "prune_empty_tables_for_empty_result",
        lambda *args, **kwargs: [],
    )
    monkeypatch.setattr(service.sql_generator, "generate", fake_generate)
    monkeypatch.setattr(service.runtime_loop, "execute_repaired_draft", fake_execute)

    repaired_draft, repaired_result, attempts = service.attempt_repair(
        datasource=DatasourceModel(
            id="ds1",
            tenant_id="tenant-a",
            name="demo-ds",
            db_type="sqlite",
            database_name="demo.sqlite",
        ),
        semantic=SemanticConfig(),
        request=StructuredQueryRequest(),
        plan=QueryPlan(strategy="single_sql", steps=[]),
        grounded_context={"candidate_tables": []},
        current_draft=_build_empty_result_draft("SELECT 0"),
        failure=failure,
        db=repository_db,
        tenant_id="tenant-a",
        row_limit=50,
        max_attempts=1,
    )

    assert repaired_draft is None
    assert repaired_result is None
    assert len(captured_requests) == 1
    assert captured_requests[0].filters != []
    assert captured_requests[0].time_range["start"] < "2026-03-01"
    assert attempts[0]["repository_recall"]["match_mode"] == "exact"
    assert attempts[0]["repository_recall"]["suggested_categories"][0] == "time_range_expand"
