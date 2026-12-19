"""evaluation 会话载荷观测契约测试。

覆盖 trace events、semantic context、safety decisions 和标准化 repair attempts 的载荷抽取。
不覆盖完整 runner、报告渲染或真实查询执行。
"""

from __future__ import annotations

from evaluation.runners.session_payload import EvaluationSessionPayload


def test_evaluation_session_payload_consumes_trusted_query_observability_fields() -> None:
    payload = EvaluationSessionPayload.from_session(
        {
            "structured_request": {"metrics": ["营收"]},
            "query_plan": {},
            "execution_result": {
                "safety_decisions": [
                    {
                        "decision": "allow",
                        "policy": "readonly_select",
                        "risk_level": "low",
                    }
                ]
            },
            "grounded_context": {},
            "trace_events": [
                {
                    "trace_id": "trace-1",
                    "stage": "grounding",
                    "status": "succeeded",
                    "risk_flags": [{"code": "schema_drift"}],
                }
            ],
            "semantic_context": {
                "semantic_version": "semantic:demo-datasource:3",
                "matched_metrics": [{"name": "营收"}],
            },
            "safety_decisions": [
                {
                    "decision": "block",
                    "policy": "sensitive_field",
                    "risk_level": "high",
                },
                {
                    "decision": "allow",
                    "policy": "readonly_select",
                    "risk_level": "low",
                }
            ],
            "repair_attempts": [
                {
                    "category": "schema_reference",
                    "success": True,
                    "error_source": "schema_reference",
                }
            ],
        }
    )

    assert payload.trace_events[0]["trace_id"] == "trace-1"
    assert payload.semantic_context["semantic_version"] == "semantic:demo-datasource:3"
    assert payload.safety_decisions[0]["policy"] == "sensitive_field"
    assert payload.safety_decisions[1]["policy"] == "readonly_select"
    assert len(payload.safety_decisions) == 2
    assert payload.normalized_repair_attempts[0]["category"] == "schema_reference"
