"""运行时反馈修订导出测试。

覆盖正向反馈过滤和 revision dataset 导出契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.feedback.export_runtime_feedback_revisions import RuntimeFeedbackRevisionExporter


def test_runtime_feedback_revision_export_filters_positive_feedback(tmp_path: Path) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "feedback_id": "f1",
                        "session_id": "s1",
                        "raw_question": "最近30天哪个门店营收最高？",
                        "feedback_type": "result_quality",
                        "helpful": True,
                        "rating": 5,
                        "comment": "结果可信",
                        "trace": {"runtime_backend": "local_hybrid_api", "understanding_trace": {"provider": "local"}},
                        "structured_request": {"intent_type": "ranking"},
                        "query_plan": {"strategy": "single_sql"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "feedback_id": "f2",
                        "session_id": "s2",
                        "raw_question": "上个月哪个门店营收下滑最明显？",
                        "feedback_type": "workflow",
                        "helpful": False,
                        "rating": 2,
                        "comment": "希望缩短审批后的等待时间",
                        "ui_context": {
                            "trusted_observability_trace_failure_samples": [
                                "trace-ui / approval / blocked / 审批等待超时 / TASK_TIMEOUT",
                            ],
                            "trusted_observability_evidence_type_distribution": {
                                "repair_attempts": 1,
                                "semantic_context": 1,
                            },
                            "trusted_observability_semantic_evidence_counts": {
                                "semantic_matched_dimension_count": 2,
                            },
                            "trusted_observability_missing_evidence_distribution": {
                                "safety_decisions": 1,
                                "sql_generation_provenance": 1,
                            },
                        },
                        "trace": {"runtime_backend": "compatible_api", "understanding_trace": {"provider": "compatible_api"}},
                        "structured_request": {"intent_type": "anomaly"},
                        "query_plan": {"strategy": "single_sql"},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "runtime_feedback_revision.jsonl"

    manifest = RuntimeFeedbackRevisionExporter().export(feedback_path=feedback_path, output_path=output_path)

    rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert manifest["record_count"] == 1
    assert manifest["feedback_type_distribution"]["workflow"] == 1
    assert manifest["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 1,
        "semantic_context": 1,
    }
    assert manifest["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_dimension_count": 2,
    }
    assert manifest["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }
    assert manifest["trusted_observability_review_action_distribution"] == {
        "fill_safety_decisions": 1,
        "fill_sql_generation_provenance": 1,
    }
    assert manifest["trusted_observability_trace_failure_record_count"] == 1
    assert manifest["trusted_observability_trace_failure_samples"] == [
        "trace-ui / SQL 安全 / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert rows[0]["task"] == "runtime_feedback_revision"
    assert rows[0]["metadata"]["model_backed"] is True
    assert rows[0]["metadata"]["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 1,
        "semantic_context": 1,
    }
    assert rows[0]["metadata"]["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }
    assert rows[0]["metadata"]["trusted_observability_review_actions"] == [
        {
            "key": "fill_sql_generation_provenance",
            "evidence_type": "sql_generation_provenance",
            "label": "补齐 SQL 生成证据",
            "reason": "样本缺少 SQL 生成 owner/compiler/dialect 证据，无法定位生成链路责任。",
            "count": 1,
        },
        {
            "key": "fill_safety_decisions",
            "evidence_type": "safety_decisions",
            "label": "补齐安全决策",
            "reason": "样本缺少安全网关决策，无法说明只读、权限或敏感字段判断。",
            "count": 1,
        },
    ]
    assert rows[0]["metadata"]["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_dimension_count": 2,
    }
    assert rows[0]["metadata"]["trusted_observability_trace_failure_samples"] == [
        "trace-ui / SQL 安全 / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert rows[0]["output"]["target_action"] == "revise_answer"


def test_runtime_feedback_revision_export_skips_result_quality_needs_review(
    tmp_path: Path,
) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "feedback_id": "f1",
                        "session_id": "s1",
                        "raw_question": "最近30天哪个门店营收最高？",
                        "feedback_type": "result_quality",
                        "helpful": False,
                        "rating": 2,
                        "comment": "洞察证据引用漂移，先人工复核",
                        "ui_context": {
                            "result_quality_warning_codes": ["insight_evidence_ref_drift"],
                        },
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "openai"},
                            "result_quality_summary": {
                                "observed": True,
                                "needs_review": True,
                                "warning_codes": ["insight_evidence_ref_drift"],
                            },
                        },
                        "structured_request": {"intent_type": "ranking"},
                        "query_plan": {"strategy": "single_sql"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "feedback_id": "f2",
                        "session_id": "s2",
                        "raw_question": "上个月哪个门店营收下滑最明显？",
                        "feedback_type": "workflow",
                        "helpful": False,
                        "rating": 2,
                        "comment": "希望缩短审批后的等待时间",
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "compatible_api"},
                        },
                        "structured_request": {"intent_type": "anomaly"},
                        "query_plan": {"strategy": "single_sql"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "feedback_id": "f3",
                        "session_id": "s3",
                        "raw_question": "最近7天哪些品类转化率异常？",
                        "feedback_type": "result_quality",
                        "helpful": False,
                        "rating": 2,
                        "comment": "图表链路失败，先人工复核",
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "openai"},
                            "trace_events": [
                                {
                                    "trace_id": "trace-visualization",
                                    "stage": "visualization",
                                    "status": "failed",
                                    "message": "图表链路失败",
                                    "error": {"error_type": "CHART_SPEC_ERROR"},
                                },
                                {"stage": "execution", "status": "succeeded"},
                            ],
                        },
                        "structured_request": {"intent_type": "anomaly"},
                        "query_plan": {"strategy": "single_sql"},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    output_path = tmp_path / "runtime_feedback_revision.jsonl"

    manifest = RuntimeFeedbackRevisionExporter().export(
        feedback_path=feedback_path,
        output_path=output_path,
    )

    rows = [
        json.loads(line)
        for line in output_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert manifest["record_count"] == 1
    assert manifest["skipped_result_quality_needs_review_count"] == 2
    assert manifest["skipped_result_quality_warning_code_distribution"] == {
        "insight_evidence_ref_drift": 1
    }
    assert manifest["skipped_result_quality_warning_label_distribution"] == {
        "洞察引用漂移": 1
    }
    assert manifest["skipped_result_quality_failed_trace_stage_distribution"] == {
        "visualization": 1
    }
    assert manifest["skipped_result_quality_trace_failure_record_count"] == 1
    assert manifest["skipped_result_quality_trace_failure_samples"] == [
        "trace-visualization / 可视化 / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    assert manifest["feedback_type_distribution"]["workflow"] == 1
    assert "result_quality" not in manifest["feedback_type_distribution"]
    assert rows[0]["metadata"]["feedback_id"] == "f2"
    assert rows[0]["metadata"]["model_backed"] is True
