"""查询运行时事件契约测试。

覆盖 pipeline stage event 标准 envelope、枚举序列化、summary/warnings 等载荷字段。
不覆盖事件发布 broker、HTTP/SSE 边界或完整查询执行流程。
"""

from __future__ import annotations

from enum import StrEnum

import pytest

from app.query_runtime import (
    PipelineStage,
    PipelineStageStatus,
    build_pipeline_stage_event,
    publish_pipeline_stage_event,
)


class DemoEnum(StrEnum):
    VALUE = "value"


def test_build_pipeline_stage_event_uses_standard_envelope() -> None:
    event = build_pipeline_stage_event(
        "session-1",
        stage=PipelineStage.SQL_GENERATION,
        status=PipelineStageStatus.SUCCEEDED,
        module="sql_generator",
        message="SQL 草案生成完成",
        summary={"steps": 2, "enum": DemoEnum.VALUE},
        warnings=["missing limit"],
    )

    assert event["event_type"] == "pipeline_stage"
    assert event["session_id"] == "session-1"
    assert event["payload"]["stage"] == "sql_generation"
    assert event["payload"]["status"] == "succeeded"
    assert event["payload"]["module"] == "sql_generator"
    assert event["payload"]["summary"] == {"steps": 2, "enum": "value"}
    assert event["payload"]["warnings"] == ["missing limit"]


def test_build_pipeline_stage_event_rejects_unknown_stage() -> None:
    with pytest.raises(ValueError):
        build_pipeline_stage_event(
            "session-1",
            stage="unknown",
            status=PipelineStageStatus.SUCCEEDED,
        )


def test_build_pipeline_stage_event_normalizes_nested_payloads() -> None:
    event = build_pipeline_stage_event(
        "session-1",
        stage="planning",
        status="failed",
        summary={"items": {DemoEnum.VALUE, "other"}},
        guard_flags=[{"code": DemoEnum.VALUE, "payload": {"nested": DemoEnum.VALUE}}],
    )

    assert sorted(event["payload"]["summary"]["items"]) == ["other", "value"]
    assert event["payload"]["guard_flags"] == [
        {"code": "value", "payload": {"nested": "value"}}
    ]


def test_build_pipeline_stage_event_exposes_trace_event_contract_fields() -> None:
    event = build_pipeline_stage_event(
        "session-1",
        stage=PipelineStage.GROUNDING,
        status=PipelineStageStatus.SUCCEEDED,
        module="grounding",
        trace_id="trace-grounding-1",
        input_summary={"question": "上月营收"},
        output_summary={"matched_metrics": ["营收"]},
        evidence_refs=[{"type": "metric", "name": "营收"}],
        risk_flags=[{"code": "schema_drift", "severity": "medium"}],
        duration_ms=18,
        visible_level="user",
        user_summary="已匹配营收指标",
        technical_detail={"candidate_tables": ["orders"]},
    )

    payload = event["payload"]
    assert payload["trace_id"] == "trace-grounding-1"
    assert payload["input_summary"] == {"question": "上月营收"}
    assert payload["output_summary"] == {"matched_metrics": ["营收"]}
    assert payload["evidence_refs"] == [{"type": "metric", "name": "营收"}]
    assert payload["risk_flags"] == [{"code": "schema_drift", "severity": "medium"}]
    assert payload["duration_ms"] == 18
    assert payload["visible_level"] == "user"
    assert payload["error"] is None
    assert payload["user_summary"] == "已匹配营收指标"
    assert payload["technical_detail"] == {"candidate_tables": ["orders"]}


def test_publish_pipeline_stage_event_forwards_trace_event_contract_fields(monkeypatch) -> None:
    published: dict[str, object] = {}

    def fake_publish(session_id: str, event: dict[str, object]) -> None:
        published["session_id"] = session_id
        published["event"] = event

    from app.infrastructure.events.query_event_broker import query_event_broker

    monkeypatch.setattr(query_event_broker, "publish", fake_publish)

    publish_pipeline_stage_event(
        "session-1",
        stage="grounding",
        status="succeeded",
        trace_id="trace-grounding-1",
        input_summary={"question": "上月营收"},
        output_summary={"matched_metrics": ["营收"]},
        evidence_refs=[{"type": "metric", "name": "营收"}],
        risk_flags=[{"code": "schema_drift"}],
        duration_ms=18,
        visible_level="user",
        user_summary="已匹配营收指标",
        technical_detail={"candidate_tables": ["orders"]},
    )

    event = published["event"]
    assert isinstance(event, dict)
    assert event["payload"]["trace_id"] == "trace-grounding-1"  # type: ignore[index]
    assert event["payload"]["input_summary"] == {"question": "上月营收"}  # type: ignore[index]
