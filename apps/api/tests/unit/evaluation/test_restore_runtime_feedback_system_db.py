"""运行反馈系统库恢复测试。

覆盖从可信 runtime_feedback 导出物恢复 datasource、query session 与 feedback 关系。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from evaluation.feedback.restore_runtime_feedback_system_db import (
    RuntimeFeedbackSystemDbRestorer,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.models.db import DatasourceModel, QuerySessionFeedbackModel, QuerySessionModel
from app.models.enums import DatasourceStatus


def test_runtime_feedback_restore_rehydrates_minimum_system_db_and_is_idempotent(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'system.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    input_path = tmp_path / "runtime_feedback.jsonl"
    row = {
        "feedback_id": "feedback-1",
        "session_id": "session-1",
        "tenant_id": "tenant-a",
        "raw_question": "上个月各门店营收如何",
        "status": "completed",
        "approval_status": "approved",
        "datasource_id": "datasource-1",
        "actor_user_id": "analyst-user",
        "actor_role": "analyst",
        "feedback_type": "workflow",
        "helpful": False,
        "rating": 2,
        "comment": "需要更聚焦关键差异。",
        "tags": ["runtime", "revision"],
        "ui_context": {"source": "runtime_feedback_smoke"},
        "trace": {
            "provider_summary": {"understanding_provider": "heuristic"},
            "semantic_context": {"matched_metrics": [{"name": "营收"}]},
            "sql_draft": {"steps": [{"sql": "select 1"}]},
            "execution_summary": {
                "session_status": "completed",
                "approval_status": "approved",
                "execution_status": "success",
                "dataset_count": 1,
                "chart_count": 1,
            },
            "repair_attempts": [{"status": "success"}],
        },
        "structured_request": {"intent_type": "trend"},
        "query_plan": {"strategy": "single_sql"},
        "created_at": "2026-07-03T05:02:48",
    }
    second_row = {
        **row,
        "feedback_id": "feedback-2",
        "session_id": "session-2",
        "raw_question": "本月各门店毛利如何",
    }
    input_path.write_text(
        "\n".join(
            [
                json.dumps(row, ensure_ascii=False),
                json.dumps(second_row, ensure_ascii=False),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    with session_factory() as db:
        first = RuntimeFeedbackSystemDbRestorer().restore(db=db, input_path=input_path)
        db.commit()
        second = RuntimeFeedbackSystemDbRestorer().restore(db=db, input_path=input_path)
        db.commit()

        datasource = db.get(DatasourceModel, "datasource-1")
        session = db.get(QuerySessionModel, "session-1")
        feedback = db.get(QuerySessionFeedbackModel, "feedback-1")
        assert first["created_datasource_count"] == 1
        assert first["created_session_count"] == 2
        assert first["created_feedback_count"] == 2
        assert second["created_datasource_count"] == 0
        assert second["created_session_count"] == 0
        assert second["created_feedback_count"] == 0
        assert second["existing_datasource_count"] == 1
        assert second["existing_feedback_count"] == 2
        assert datasource is not None
        assert datasource.status == DatasourceStatus.ARCHIVED.value
        assert datasource.tenant_id == "tenant-a"
        restored_from = datasource.options_json["restored_from"]
        assert not Path(restored_from).is_absolute()
        assert restored_from.endswith("/runtime_feedback.jsonl")
        assert session is not None
        assert session.tenant_id == "tenant-a"
        assert session.datasource_id == "datasource-1"
        assert session.raw_question == "上个月各门店营收如何"
        assert session.structured_request_json == {"intent_type": "trend"}
        assert session.query_plan_json == {"strategy": "single_sql"}
        assert session.grounded_context_json == {"matched_metrics": [{"name": "营收"}]}
        assert session.sql_draft_json == {"steps": [{"sql": "select 1"}]}
        assert session.execution_result_json["status"] == "success"
        assert session.execution_result_json["datasets"] == []
        assert (
            session.execution_result_json["derived_metrics"]["restored_execution_summary"][
                "dataset_count"
            ]
            == 1
        )
        assert session.repair_attempts_json == [{"status": "success"}]
        assert feedback is not None
        assert feedback.tenant_id == "tenant-a"
        assert feedback.session_id == "session-1"
        assert feedback.helpful is False
        assert feedback.rating == 2
        assert feedback.tags_json == ["runtime", "revision"]
        assert feedback.trace_json["provider_summary"] == {"understanding_provider": "heuristic"}


def test_runtime_feedback_restore_rejects_existing_cross_tenant_session_conflict(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'system.db'}", future=True)
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    input_path = tmp_path / "runtime_feedback.jsonl"
    input_path.write_text(
        json.dumps(
            {
                "feedback_id": "feedback-1",
                "session_id": "session-1",
                "tenant_id": "tenant-a",
                "raw_question": "上个月各门店营收如何",
                "datasource_id": "datasource-1",
                "actor_user_id": "analyst-user",
                "actor_role": "analyst",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    with session_factory() as db:
        db.add(
            DatasourceModel(
                id="datasource-existing",
                tenant_id="tenant-b",
                name="existing",
                db_type="sqlite",
                database_name="existing.db",
                status=DatasourceStatus.ACTIVE.value,
            )
        )
        db.add(
            QuerySessionModel(
                id="session-1",
                tenant_id="tenant-b",
                user_id="other-user",
                datasource_id="datasource-existing",
                raw_question="另一条问题",
            )
        )
        db.commit()

        with pytest.raises(ValueError, match="existing query session identity conflict"):
            RuntimeFeedbackSystemDbRestorer().restore(db=db, input_path=input_path)
