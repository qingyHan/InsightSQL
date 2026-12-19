"""understanding application 反馈适配测试。

覆盖 active understanding signals 构建、反馈消费汇总和 unknown intent 历史信号处理。
不覆盖理解主流程的全部 slot 解析。
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.application.query.feedback_impact import FeedbackImpactService
from app.application.understanding.feedback_adapter import UnderstandingFeedbackAdapter
from app.core.database import Base
from app.models.db import DatasourceModel, QuerySessionFeedbackModel, QuerySessionModel
from app.models.enums import IntentType
from app.models.schemas import ClarificationQuestion, StructuredQueryRequest


def _build_db() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(
        bind=engine,
        tables=[
            DatasourceModel.__table__,
            QuerySessionModel.__table__,
            QuerySessionFeedbackModel.__table__,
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
    return db


def test_understanding_feedback_adapter_builds_active_signals() -> None:
    db = _build_db()
    try:
        for index in range(1, 3):
            session = QuerySessionModel(
                id=f"session-neg-{index}",
                tenant_id="tenant-a",
                user_id="analyst-1",
                user_role="analyst",
                datasource_id="ds1",
                raw_question="业务数据怎么样",
                status="completed",
                approval_status="approved",
                structured_request_json={
                    "intent_type": IntentType.OVERVIEW.value,
                    "business_object": "sales_orders",
                    "metrics": [],
                    "dimensions": ["门店"],
                },
                clarification_questions=[
                    {"key": "metric", "question": "请选择指标"},
                    {"key": "time_range", "question": "请选择时间范围"},
                ],
            )
            feedback = QuerySessionFeedbackModel(
                id=f"fb-neg-{index}",
                tenant_id="tenant-a",
                session_id=session.id,
                actor_user_id="analyst-1",
                actor_role="analyst",
                helpful=False,
                feedback_type="result_quality",
                tags_json=["metric_mismatch", "needs_followup"],
                comment="默认对象和指标不太对",
                trace_json={
                    "understanding_trace": {
                        "structured_request": {
                            "intent_type": IntentType.OVERVIEW.value,
                            "business_object": "sales_orders",
                            "metrics": [],
                        }
                    }
                },
            )
            db.add(session)
            db.add(feedback)
        db.commit()

        adapter = UnderstandingFeedbackAdapter()
        current_session = QuerySessionModel(
            id="session-current",
            tenant_id="tenant-a",
            user_id="analyst-1",
            user_role="analyst",
            datasource_id="ds1",
            raw_question="业务数据怎么样",
        )
        request = StructuredQueryRequest(
            source_question="业务数据怎么样",
            intent_type=IntentType.OVERVIEW,
            business_object="sales_orders",
            metrics=[],
            dimensions=["门店"],
        )
        clarification_questions = [
            ClarificationQuestion(key="metric", question="请选择指标", options=["营收"]),
            ClarificationQuestion(key="time_range", question="请选择时间范围", options=["最近30天"]),
        ]

        payload = adapter.build_signals(
            db,
            session=current_session,
            request=request,
            clarification_questions=clarification_questions,
        )

        active_signal_types = payload["summary"]["active_signal_types"]
        assert "default_metric_fallback_negative" in active_signal_types
        assert "clarification_slot_frequency" in active_signal_types
        assert "semantic_object_mismatch" in active_signal_types
    finally:
        db.close()
        db.bind.dispose()


def test_feedback_impact_service_summarizes_understanding_consumption() -> None:
    service = FeedbackImpactService()
    signal_trace = {
        "scope": {"datasource_id": "ds1"},
        "signals": [
            {"signal_type": "semantic_object_mismatch", "active": True},
            {"signal_type": "clarification_slot_frequency", "active": True},
        ],
        "summary": {"active_signal_count": 2, "prompt_included": True},
        "effects": [
            {"signal_type": "semantic_object_mismatch", "effect_type": "confidence_penalty"},
        ],
    }

    impact = service.build_understanding_impact(signal_trace)

    assert impact["consumer"] == "understanding"
    assert impact["consumed"] is True
    assert impact["active_signal_count"] == 2
    assert impact["used_signal_count"] == 1
    assert "semantic_object_mismatch" in impact["signal_types"]


def test_understanding_feedback_adapter_uses_unknown_intent_as_unscoped_history() -> None:
    db = _build_db()
    try:
        for index in range(1, 3):
            session = QuerySessionModel(
                id=f"session-unknown-intent-{index}",
                tenant_id="tenant-a",
                user_id="analyst-1",
                user_role="analyst",
                datasource_id="ds1",
                raw_question="未知意图查询",
                status="completed",
                approval_status="approved",
                structured_request_json={
                    "intent_type": IntentType.UNKNOWN.value,
                    "business_object": "sales_orders",
                    "metrics": ["营收"],
                    "dimensions": ["门店"],
                },
                clarification_questions=[],
            )
            feedback = QuerySessionFeedbackModel(
                id=f"fb-unknown-intent-{index}",
                tenant_id="tenant-a",
                session_id=session.id,
                actor_user_id="analyst-1",
                actor_role="analyst",
                helpful=False,
                feedback_type="result_quality",
                tags_json=["metric_mismatch", "needs_followup"],
                comment="对象识别与语义不一致",
                trace_json={
                    "understanding_trace": {
                        "structured_request": {
                            "intent_type": IntentType.UNKNOWN.value,
                            "business_object": "sales_orders",
                            "metrics": ["营收"],
                        }
                    }
                },
            )
            db.add(session)
            db.add(feedback)

        db.commit()

        adapter = UnderstandingFeedbackAdapter()
        current_session = QuerySessionModel(
            id="session-current-unknown",
            tenant_id="tenant-a",
            user_id="analyst-1",
            user_role="analyst",
            datasource_id="ds1",
            raw_question="未知意图查询",
        )
        request = StructuredQueryRequest(
            source_question="未知意图查询",
            intent_type=IntentType.UNKNOWN,
            business_object=None,
            metrics=["营收"],
            dimensions=["门店"],
        )

        payload = adapter.build_signals(
            db,
            session=current_session,
            request=request,
            clarification_questions=[],
        )

        active_signal_types = payload["summary"]["active_signal_types"]
        assert "semantic_object_mismatch" in active_signal_types
        assert payload["summary"]["negative_feedback_sample_count"] == 2
    finally:
        db.close()
        db.bind.dispose()
