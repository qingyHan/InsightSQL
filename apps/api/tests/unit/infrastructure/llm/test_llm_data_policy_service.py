"""LLM 数据出站策略测试。

覆盖阶段变量中的行级数据阻断、异常顶层字段告警、启发式证据放行和阶段摘要生成。
不覆盖真实 LLM 调用、prompt 渲染或审计日志查询 API。
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.infrastructure.llm.data_policy import LLMDataPolicyService


class FakeAuditLog:
    def __init__(self, detail_json, created_at: datetime) -> None:
        self.detail_json = detail_json
        self.created_at = created_at


def test_llm_data_policy_service_detects_row_level_payloads() -> None:
    service = LLMDataPolicyService()

    audit = service.evaluate_stage_variables(
        "insight",
        {
            "structured_request": {"metrics": ["营收"]},
            "result_summary": {
                "dataset_count": 1,
                "derived_metrics": {},
                "warnings": [],
                "rows": [{"store_name": "朝阳店", "revenue": 1000}],
            },
            "current_report": {"summary": "ok"},
            "allowed_evidence_refs": ["dataset:step_1"],
            "few_shot_examples": [],
        },
    )

    assert audit["allowed"] is False
    assert audit["policy_action"] == "block"
    assert audit["blocked"] is True
    assert "result_summary.rows" in audit["prohibited_paths"]
    assert audit["contains_dataset_rows"] is True


def test_llm_data_policy_service_warns_on_unexpected_top_level_key() -> None:
    service = LLMDataPolicyService()

    audit = service.evaluate_stage_variables(
        "insight",
        {
            "structured_request": {"metrics": ["营收"]},
            "result_summary": {"dataset_count": 1, "derived_metrics": {}, "warnings": []},
            "current_report": {"summary": "ok"},
            "allowed_evidence_refs": ["dataset:step_1"],
            "few_shot_examples": [],
            "extra_context": {"safe": True},
        },
    )

    assert audit["allowed"] is False
    assert audit["policy_action"] == "warn"
    assert audit["blocked"] is False
    assert audit["warned"] is True
    assert "extra_context" in audit["unexpected_top_level_keys"]


def test_llm_data_policy_service_allows_understanding_heuristic_evidence() -> None:
    service = LLMDataPolicyService()

    audit = service.evaluate_stage_variables(
        "understanding",
        {
            "semantic_metrics": [{"name": "营收"}],
            "semantic_dimensions": [{"name": "门店"}],
            "schema_summary": [{"table": "sales_orders", "columns": ["order_amount"]}],
            "raw_question": "最近30天各门店销售额怎么样？",
            "current_date": "2026-04-16",
            "current_request": {"metrics": [], "dimensions": [], "intent_type": "unknown"},
            "heuristic_evidence": {"metric_matches": [{"canonical_name": "营收"}]},
            "clarification_candidates": [],
            "feedback_signals": {},
            "allowed_metrics": ["营收"],
            "allowed_dimensions": ["门店"],
            "allowed_tables": ["sales_orders"],
            "few_shot_examples": [],
        },
    )

    assert audit["allowed"] is True
    assert audit["policy_action"] == "allow"
    assert audit["blocked"] is False


def test_llm_data_policy_service_builds_stage_summary() -> None:
    service = LLMDataPolicyService()
    now = datetime.now(UTC)
    payload = service.build_access_summary(
        [
            FakeAuditLog({"data_policy_audit": {"stage": "understanding", "allowed": True}}, now),
            FakeAuditLog(
                {
                    "data_policy_audit": {
                        "stage": "insight",
                        "allowed": False,
                        "prohibited_paths": ["result_summary.rows"],
                    }
                },
                now,
            ),
        ]
    )

    assert payload["summary"]["audited_event_count"] == 2
    assert payload["summary"]["violation_count"] == 1
    assert payload["summary"]["warn_event_count"] == 1
    assert payload["summary"]["block_event_count"] == 0
    stages = {item["stage"]: item for item in payload["stage_profiles"]}
    assert stages["understanding"]["violation_count"] == 0
    assert stages["insight"]["violation_count"] == 1
    assert stages["insight"]["top_violation_path"] == "result_summary.rows"
