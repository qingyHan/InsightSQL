"""运行时反馈偏好导出测试。

覆盖 preference label 构建和偏好训练数据集输出契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.feedback.export_runtime_feedback_preferences import (
    RuntimeFeedbackPreferenceExporter,
)


def test_runtime_feedback_preference_export_builds_labels(tmp_path: Path) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "feedback_id": "f1",
                        "session_id": "s1",
                        "raw_question": "最近30天哪个门店营收最高？",
                        "feedback_type": "visualization_preference",
                        "helpful": True,
                        "rating": 5,
                        "comment": "结果可信",
                        "tags": ["runtime"],
                        "ui_context": {
                            "page": "workbench",
                            "visualization_overrides": [{"chart_key": "main-门店营收分布", "chart_type": "treemap"}],
                            "trusted_observability_trace_failure_samples": [
                                "trace-ui / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
                            ],
                            "trusted_observability_evidence_type_distribution": {
                                "semantic_context": 1,
                                "trace_events": 1,
                            },
                            "trusted_observability_semantic_evidence_counts": {
                                "semantic_matched_metric_count": 1,
                            },
                            "trusted_observability_missing_evidence_distribution": {
                                "safety_decisions": 1,
                            },
                        },
                        "trace": {
                            "runtime_backend": "local_hybrid_api",
                            "understanding_trace": {"provider": "local", "model": "demo-model"},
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
                        "feedback_type": "result_quality",
                        "helpful": False,
                        "rating": 2,
                        "comment": "需要重写",
                        "tags": ["runtime"],
                        "ui_context": {"page": "workbench"},
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "openai", "model": "compatible-model"},
                            "trusted_observability_summary": {
                                "evidence_type_distribution": {
                                    "semantic_context": 1,
                                    "safety_decisions": 1,
                                },
                                "trace_failed_event_samples": [
                                    {
                                        "trace_id": "trace-summary",
                                        "stage": "insight",
                                        "status": "blocked",
                                        "message": "洞察证据不足",
                                        "error_type": "INSIGHT_EVIDENCE_MISSING",
                                    }
                                ],
                                "semantic_matched_metric_count": 2,
                                "semantic_schema_warning_count": 1,
                                "missing_evidence_distribution": {
                                    "sql_generation_provenance": 1,
                                },
                            },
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
    output_path = tmp_path / "runtime_feedback_preference.jsonl"

    manifest = RuntimeFeedbackPreferenceExporter().export(feedback_path=feedback_path, output_path=output_path)

    rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert manifest["record_count"] == 2
    assert manifest["accepted_count"] == 1
    assert manifest["needs_revision_count"] == 1
    assert "average_preference_score" in manifest
    assert manifest["trusted_observability_evidence_type_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 2,
        "trace_events": 1,
    }
    assert manifest["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_metric_count": 3,
        "semantic_schema_warning_count": 1,
    }
    assert manifest["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }
    assert manifest["trusted_observability_review_action_distribution"] == {
        "fill_safety_decisions": 1,
        "fill_sql_generation_provenance": 1,
    }
    assert manifest["trusted_observability_trace_failure_record_count"] == 2
    assert manifest["trusted_observability_trace_failure_samples"] == [
        "trace-ui / 可视化 / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-summary / 洞察生成 / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
    ]
    assert rows[0]["output"]["preference_label"] == "accepted"
    assert rows[0]["output"]["target_action"] == "adopt_visualization_preference"
    assert rows[0]["output"]["preference_score"] > 0
    assert rows[0]["metadata"]["model_backed"] is True
    assert rows[0]["metadata"]["visualization_override_count"] == 1
    assert rows[0]["metadata"]["trusted_observability_evidence_type_distribution"] == {
        "semantic_context": 1,
        "trace_events": 1,
    }
    assert rows[0]["metadata"]["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
    }
    assert rows[0]["metadata"]["trusted_observability_review_actions"] == [
        {
            "key": "fill_safety_decisions",
            "evidence_type": "safety_decisions",
            "label": "补齐安全决策",
            "reason": "样本缺少安全网关决策，无法说明只读、权限或敏感字段判断。",
            "count": 1,
        }
    ]
    assert rows[0]["metadata"]["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_metric_count": 1,
    }
    assert rows[0]["metadata"]["trusted_observability_trace_failure_samples"] == [
        "trace-ui / 可视化 / failed / 图表推荐失败 / CHART_SPEC_ERROR",
    ]
    assert rows[1]["output"]["target_action"] == "revise_answer"
    assert rows[1]["output"]["preference_band"] == "negative"
    assert rows[1]["metadata"]["model_backed"] is True
    assert rows[1]["metadata"]["trusted_observability_evidence_type_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 1,
    }
    assert rows[1]["metadata"]["trusted_observability_missing_evidence_distribution"] == {
        "sql_generation_provenance": 1,
    }
    assert rows[1]["metadata"]["trusted_observability_review_actions"] == [
        {
            "key": "fill_sql_generation_provenance",
            "evidence_type": "sql_generation_provenance",
            "label": "补齐 SQL 生成证据",
            "reason": "样本缺少 SQL 生成 owner/compiler/dialect 证据，无法定位生成链路责任。",
            "count": 1,
        }
    ]
    assert rows[1]["metadata"]["trusted_observability_trace_failure_samples"] == [
        "trace-summary / 洞察生成 / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
    ]


def test_runtime_feedback_preference_export_skips_result_quality_needs_review(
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
                        "comment": "图表没有覆盖主结果，先人工复核",
                        "ui_context": {
                            "result_quality_needs_review": True,
                            "result_quality_warning_codes": ["dataset_without_chart"],
                        },
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "openai", "model": "gpt-test"},
                            "result_quality_summary": {
                                "observed": True,
                                "needs_review": True,
                                "warning_codes": ["dataset_without_chart"],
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
                        "raw_question": "上个月渠道营收趋势怎么样？",
                        "feedback_type": "workflow",
                        "helpful": False,
                        "rating": 2,
                        "comment": "等待时间偏长",
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {
                                "provider": "compatible_api",
                                "model": "compatible-model",
                            },
                        },
                        "structured_request": {"intent_type": "trend"},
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
                        "helpful": True,
                        "rating": 5,
                        "comment": "用户觉得可以，但洞察链路阻塞，先人工复核",
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "openai"},
                            "trace_events": [
                                {
                                    "trace_id": "trace-insight",
                                    "stage": "insight",
                                    "status": "blocked",
                                    "message": "洞察证据不足",
                                    "technical_detail": {
                                        "error_type": "INSIGHT_EVIDENCE_MISSING",
                                    },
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
    output_path = tmp_path / "runtime_feedback_preference.jsonl"

    manifest = RuntimeFeedbackPreferenceExporter().export(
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
        "dataset_without_chart": 1
    }
    assert manifest["skipped_result_quality_warning_label_distribution"] == {
        "数据集未覆盖": 1
    }
    assert manifest["skipped_result_quality_failed_trace_stage_distribution"] == {
        "insight": 1
    }
    assert manifest["skipped_result_quality_trace_failure_record_count"] == 1
    assert manifest["skipped_result_quality_trace_failure_samples"] == [
        "trace-insight / 洞察生成 / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
    ]
    assert rows[0]["metadata"]["feedback_id"] == "f2"
    assert rows[0]["metadata"]["model_backed"] is True
