"""result application 可视化偏好测试。

覆盖从会话反馈中提取 visualization override 信号。
不覆盖图表配置生成和前端展示。
"""

from uuid import uuid4

from app.application.result.visualization_preference import VisualizationPreferenceService
from app.core.database import Base, SessionLocal, engine
from app.core.request_context import RequestContext
from app.models.db import DatasourceModel, QuerySessionFeedbackModel, QuerySessionModel
from app.models.enums import ApprovalStatus, QuerySessionStatus, UserRole

Base.metadata.create_all(bind=engine)


def test_visualization_preference_service_extracts_override_signal_from_feedback_entry() -> None:
    service = VisualizationPreferenceService()
    session = QuerySessionModel(
        id="session-1",
        parent_session_id=None,
        user_id="analyst-user",
        user_role="analyst",
        datasource_id="ds-1",
        raw_question="SKU 销售排行",
        status="completed",
        approval_status="approved",
        understanding_summary="SKU 销售排行",
        clarification_questions=[],
        clarification_answers={},
        structured_request_json={
            "intent_type": "overview",
            "metrics": ["营收"],
            "dimensions": ["SKU"],
            "filters": [],
        },
        query_plan_json={},
        grounded_context_json={},
        sql_draft_json={},
        execution_result_json={
            "status": "success",
            "datasets": [
                {
                    "step_id": "main",
                    "title": "SKU 销售排行",
                    "columns": ["SKU", "营收"],
                    "rows": [
                        {"SKU": "A001", "营收": 120.0},
                        {"SKU": "A002", "营收": 95.0},
                        {"SKU": "A003", "营收": 88.0},
                        {"SKU": "A004", "营收": 80.0},
                        {"SKU": "A005", "营收": 74.0},
                        {"SKU": "A006", "营收": 66.0},
                        {"SKU": "A007", "营收": 58.0},
                        {"SKU": "A008", "营收": 49.0},
                    ],
                    "row_count": 8,
                    "masked_fields": [],
                }
            ],
            "elapsed_ms": 36,
            "warnings": [],
            "derived_metrics": {},
        },
        chart_specs_json=[
            {
                "chart_type": "treemap",
                "title": "SKU 销售排行",
                "dataset_step_id": "main",
                "option": {},
                "option_candidates": {},
                "data_binding": {},
                "interaction": {},
                "highlight_rules": [],
                "layout": {},
                "recommendation": {},
            }
        ],
        insight_report_json={},
        follow_up_context_json={},
        repair_attempts_json=[],
        state_history_json=[],
        audit_log_json=[],
    )
    feedback = QuerySessionFeedbackModel(
        id="feedback-1",
        session_id="session-1",
        actor_user_id="analyst-user",
        actor_role="analyst",
        feedback_type="visualization_preference",
        helpful=True,
        rating=5,
        comment="Pareto 更适合汇报。",
        tags_json=["visual_override"],
        ui_context_json={
            "visualization_overrides": [
                {
                    "chart_key": "main-SKU 销售排行",
                    "chart_type": "pareto",
                }
            ]
        },
        trace_json={},
    )
    feedback.session = session

    signals = service._signals_from_feedback_entries([feedback], scope="user")

    assert len(signals) == 1
    assert signals[0].preferred_chart_type == "pareto"
    assert signals[0].original_chart_type == "treemap"
    assert signals[0].profile_features["column_count"] == 2
    assert signals[0].profile_features["numeric_field_count"] == 1
    assert signals[0].profile_features["row_band"] == "small"
    assert signals[0].weight == 1.0


def test_visualization_preference_service_builds_context_from_datasource_feedback() -> None:
    service = VisualizationPreferenceService()
    tenant_id = f"tenant-{uuid4().hex[:8]}"
    actor = RequestContext(
        user_id="analyst-user",
        user_role=UserRole.ANALYST,
        tenant_id=tenant_id,
    )

    with SessionLocal() as db:
        datasource = DatasourceModel(
            tenant_id=tenant_id,
            name=f"visual-preference-{uuid4().hex[:8]}",
            db_type="sqlite",
            database_name=":memory:",
            status="ready",
        )
        db.add(datasource)
        db.flush()

        session = QuerySessionModel(
            tenant_id=tenant_id,
            user_id=actor.user_id,
            user_role=actor.user_role.value,
            datasource_id=datasource.id,
            raw_question="上个月各门店营收怎么样",
            status=QuerySessionStatus.COMPLETED.value,
            approval_status=ApprovalStatus.APPROVED.value,
            structured_request_json={
                "intent_type": "ranking",
                "source_question": "上个月各门店营收怎么样",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "filters": [],
            },
            execution_result_json={
                "status": "success",
                "datasets": [
                    {
                        "step_id": "main",
                        "title": "门店营收排行",
                        "columns": ["门店", "营收"],
                        "rows": [
                            {"门店": "朝阳店", "营收": 1280.5},
                            {"门店": "海淀店", "营收": 980.0},
                        ],
                        "row_count": 2,
                        "masked_fields": [],
                    }
                ],
                "elapsed_ms": 42,
                "warnings": [],
                "derived_metrics": {},
            },
            chart_specs_json=[
                {
                    "chart_type": "donut",
                    "title": "门店营收排行",
                    "dataset_step_id": "main",
                }
            ],
            clarification_questions=[],
            clarification_answers={},
            query_plan_json={},
            grounded_context_json={},
            sql_draft_json={},
            insight_report_json={},
            follow_up_context_json={},
            repair_attempts_json=[],
            state_history_json=[],
            audit_log_json=[],
        )
        db.add(session)
        db.flush()

        db.add(
            QuerySessionFeedbackModel(
                tenant_id=tenant_id,
                session_id=session.id,
                actor_user_id=actor.user_id,
                actor_role=actor.user_role.value,
                feedback_type="visualization_preference",
                helpful=True,
                rating=5,
                comment="门店营收排序时改成柱状图更好讲述。",
                tags_json=["visual_override"],
                ui_context_json={
                    "visualization_overrides": [
                        {
                            "chart_key": "main-门店营收排行",
                            "chart_type": "bar",
                        }
                    ]
                },
                trace_json={},
            )
        )
        db.commit()

        context = service.build_context(
            db,
            datasource_id=datasource.id,
            actor=actor,
        )

    assert context.same_user_signal_count == 1
    assert context.datasource_signal_count == 0
    assert context.feedback_entry_count == 1
    assert len(context.signals) == 1
    assert context.signals[0].preferred_chart_type == "bar"
    assert context.signals[0].scope == "user"
