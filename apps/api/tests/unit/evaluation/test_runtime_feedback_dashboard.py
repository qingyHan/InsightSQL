"""运行时反馈 dashboard 测试。

覆盖 feedback summary、质量指标和 dashboard payload 生成契约。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from evaluation.feedback.runtime_feedback_dashboard import RuntimeFeedbackDashboardBuilder


@pytest.mark.parametrize(
    ("provider", "provider_label"),
    [
        ("fallback", "回退链路"),
        ("heuristic_fast_path", "规则快速路径"),
    ],
)
def test_runtime_feedback_dashboard_does_not_count_non_model_backed_provider_as_model_backed(
    provider: str,
    provider_label: str,
    tmp_path: Path,
) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_manifest_path = tmp_path / "runtime_feedback_manifest.json"
    preference_path = tmp_path / "runtime_feedback_preference.jsonl"
    preference_manifest_path = tmp_path / "runtime_feedback_preference_manifest.json"
    revision_manifest_path = tmp_path / "runtime_feedback_revision_manifest.json"

    feedback_path.write_text(
        json.dumps(
            {
                "session_id": f"s-{provider}",
                "feedback_type": "result_quality",
                "helpful": True,
                "rating": 4,
                "comment": "非模型链路样本不能算 model-backed",
                "trace": {
                    "runtime_backend": "local_api",
                    "understanding_trace": {
                        "provider": provider,
                        "model": "heuristic",
                        "used_fallback": provider == "fallback",
                    },
                    "trace_events": [{"stage": "execution", "status": "succeeded"}],
                    "semantic_context": {"matched_metrics": [{"name": "营收"}]},
                    "safety_decisions": [{"decision": "allow"}],
                    "sql_draft": {
                        "steps": [
                            {
                                "step_id": "main",
                                "derived_spec": {
                                    "generation_provenance": {
                                        "owner": "multi_source_sql_compiler"
                                    }
                                },
                            }
                        ]
                    },
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_manifest_path.write_text(
        json.dumps({"record_count": 1, "helpful_count": 1, "unhelpful_count": 0}),
        encoding="utf-8",
    )
    preference_path.write_text("", encoding="utf-8")
    preference_manifest_path.write_text(json.dumps({"record_count": 0}), encoding="utf-8")
    revision_manifest_path.write_text(json.dumps({"record_count": 0}), encoding="utf-8")

    output_path = tmp_path / "runtime_feedback_dashboard.json"
    payload = RuntimeFeedbackDashboardBuilder().build(
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest_path,
        preference_path=preference_path,
        preference_manifest_path=preference_manifest_path,
        revision_manifest_path=revision_manifest_path,
        output_path=output_path,
    )

    assert payload["distributions"]["provider_distribution"] == {provider: 1}
    assert payload["summary"]["model_backed_feedback_record_count"] == 0
    assert payload["summary"]["remaining_model_backed_record_count"] == 10
    assert payload["summary"]["provider_mix_ready"] is False
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "- 本地/API 路由: 1" in markdown
    assert f"- {provider_label}: 1" in markdown
    assert f"[本地/API 路由/{provider_label}]" in markdown
    assert "[local_api/" not in markdown
    assert f"/{provider}]" not in markdown


def test_runtime_feedback_dashboard_builds_summary(tmp_path: Path) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_manifest_path = tmp_path / "runtime_feedback_manifest.json"
    preference_path = tmp_path / "runtime_feedback_preference.jsonl"
    preference_manifest_path = tmp_path / "runtime_feedback_preference_manifest.json"
    revision_manifest_path = tmp_path / "runtime_feedback_revision_manifest.json"
    collection_workbook_manifest_path = (
        tmp_path / "runtime_feedback_collection_workbook_manifest.json"
    )

    feedback_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "session_id": "s1",
                        "feedback_type": "visualization_preference",
                        "helpful": True,
                        "rating": 5,
                        "comment": "结果可信，图表也清楚",
                        "tags": ["runtime", "chart"],
                        "ui_context": {
                            "visualization_overrides": [{"chart_key": "main-门店营收分布", "chart_type": "treemap"}],
                            "result_quality_observed": True,
                            "result_quality_needs_review": True,
                            "result_quality_warning_codes": [
                                "dataset_without_chart",
                                "insight_suggestion_without_action",
                            ],
                            "result_quality_review_action": {
                                "key": "result_quality_review",
                                "target": "canvas",
                            },
                            "trusted_observability_trace_failure_samples": [
                                "trace-visualization / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR / chart_dataset_ref_drift",
                            ],
                            "trusted_observability_semantic_evidence_counts": {
                                "semantic_matched_metric_count": 1,
                                "semantic_matched_dimension_count": 1,
                                "semantic_matched_term_count": 1,
                                "semantic_time_rule_count": 1,
                                "semantic_sensitive_field_count": 1,
                                "semantic_role_policy_count": 1,
                                "semantic_schema_warning_count": 1,
                            },
                        },
                        "trace": {
                            "runtime_backend": "local_hybrid_api",
                            "understanding_trace": {"provider": "local"},
                            "sql_draft": {
                                "approval_required": True,
                                "steps": [
                                    {
                                        "step_id": "main",
                                        "sql": "SELECT store_name, SUM(amount) AS revenue FROM sales_orders GROUP BY store_name",
                                        "derived_spec": {
                                            "generation_provenance": {
                                                "source": "logical_plan_compiler",
                                                "owner": "multi_source_sql_compiler",
                                                "compiler_mode": "multi_source_metric_cte",
                                                "dialect": "sqlite",
                                            }
                                        },
                                    }
                                ],
                            },
                            "trace_events": [
                                {
                                    "trace_id": "trace-visualization",
                                    "stage": "visualization",
                                    "status": "failed",
                                    "message": "图表推荐失败",
                                    "error": {"error_type": "CHART_SPEC_ERROR"},
                                    "risk_flags": [{"code": "chart_dataset_ref_drift"}],
                                },
                                {
                                    "trace_id": "trace-insight",
                                    "stage": "insight",
                                    "status": "blocked",
                                    "message": "洞察证据不足",
                                    "technical_detail": {
                                        "error_type": "INSIGHT_EVIDENCE_MISSING",
                                    },
                                    "risk_flags": [{"code": "insight_evidence_ref_drift"}],
                                },
                                {"stage": "execution", "status": "succeeded"},
                            ],
                            "result_quality_summary": {
                                "observed": True,
                                "needs_review": True,
                                "warning_codes": [
                                    "dataset_without_chart",
                                    "insight_suggestion_without_action",
                                ],
                            },
                        },
                        "created_at": "2026-03-16T10:00:00",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "session_id": "s2",
                        "feedback_type": "workflow",
                        "helpful": False,
                        "rating": 2,
                        "comment": "审批后的等待时间偏长",
                        "tags": ["runtime", "workflow"],
                        "trace": {
                            "runtime_backend": "compatible_api",
                            "understanding_trace": {"provider": "compatible_api"},
                            "trusted_observability_summary": {
                                "evidence_type_distribution": {
                                    "semantic_context": 1,
                                    "safety_decisions": 2,
                                },
                                "semantic_matched_metric_count": 2,
                                "semantic_matched_dimension_count": 1,
                                "semantic_matched_term_count": 1,
                                "semantic_time_rule_count": 1,
                                "semantic_sensitive_field_count": 1,
                                "semantic_role_policy_count": 1,
                                "semantic_schema_warning_count": 1,
                            },
                            "feedback_impact_summary": {
                                "consumed": True,
                                "consumers": ["understanding"],
                                "signal_types": ["semantic_object_mismatch"],
                            },
                        },
                        "created_at": "2026-03-16T11:00:00",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_manifest_path.write_text(
        json.dumps(
            {"record_count": 2, "helpful_count": 1, "unhelpful_count": 1, "has_comments": 2},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    preference_path.write_text(
        "\n".join(
            [
                json.dumps({"output": {"preference_label": "accepted"}}, ensure_ascii=False),
                json.dumps({"output": {"preference_label": "needs_revision"}}, ensure_ascii=False),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    preference_manifest_path.write_text(
        json.dumps(
            {"record_count": 2, "accepted_count": 1, "needs_revision_count": 1, "average_preference_score": 0.125},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    revision_manifest_path.write_text(
        json.dumps({"record_count": 1, "feedback_type_distribution": {"workflow": 1}}, ensure_ascii=False),
        encoding="utf-8",
    )
    collection_workbook_manifest_path.write_text(
        json.dumps(
            {
                "candidate_count": 47,
                "pending_count": 47,
                "planned_feedback_record_count": 44,
                "planned_preference_label_count": 4,
                "planned_revision_label_count": 9,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_path = tmp_path / "runtime_feedback_dashboard.json"
    payload = RuntimeFeedbackDashboardBuilder().build(
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest_path,
        preference_path=preference_path,
        preference_manifest_path=preference_manifest_path,
        revision_manifest_path=revision_manifest_path,
        collection_workbook_manifest_path=collection_workbook_manifest_path,
        output_path=output_path,
    )

    assert payload["summary"]["record_count"] == 2
    assert payload["summary"]["helpful_rate"] == 0.5
    assert payload["summary"]["accepted_rate"] == 0.5
    assert payload["summary"]["average_preference_score"] == 0.125
    assert payload["summary"]["revision_record_count"] == 1
    assert payload["summary"]["visualization_override_record_count"] == 1
    assert payload["summary"]["result_quality_feedback_record_count"] == 1
    assert payload["summary"]["result_quality_needs_review_record_count"] == 0
    assert payload["summary"]["result_quality_review_action_record_count"] == 1
    assert payload["summary"]["trusted_observability_observed_record_count"] == 2
    assert payload["summary"]["trusted_observability_observed_rate"] == 1.0
    assert payload["summary"]["trusted_observability_missing_record_count"] == 2
    assert payload["summary"]["trusted_observability_coverage_clear"] is False
    assert payload["summary"]["trusted_observability_semantic_evidence_record_count"] == 2
    assert payload["summary"]["trusted_observability_trace_failure_record_count"] == 1
    assert payload["trusted_observability_trace_failure_samples"] == [
        "trace-visualization / 可视化 / failed / 图表推荐失败 / CHART_SPEC_ERROR / chart_dataset_ref_drift",
        "trace-insight / 洞察生成 / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING / insight_evidence_ref_drift",
    ]
    assert payload["distributions"]["trusted_observability_evidence_type_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 2,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }
    assert payload["distributions"]["trusted_observability_missing_evidence_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }
    assert payload["distributions"]["trusted_observability_review_action_distribution"] == {
        "fill_repair_attempts": 2,
        "fill_safety_decisions": 1,
        "fill_sql_generation_provenance": 1,
        "fill_trace_events": 1,
    }
    assert payload["distributions"]["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_metric_count": 3,
        "semantic_matched_dimension_count": 2,
        "semantic_matched_term_count": 2,
        "semantic_time_rule_count": 2,
        "semantic_sensitive_field_count": 2,
        "semantic_role_policy_count": 2,
        "semantic_schema_warning_count": 2,
    }
    assert payload["summary"]["remaining_record_count"] == 48
    assert payload["summary"]["remaining_preference_count"] == 8
    assert payload["summary"]["remaining_revision_count"] == 9
    assert payload["summary"]["model_backed_feedback_record_count"] == 2
    assert payload["summary"]["remaining_model_backed_record_count"] == 8
    assert payload["summary"]["provider_mix_ready"] is False
    assert payload["summary"]["ready_for_operational_tuning"] is False
    assert payload["collection_workbook_summary"]["candidate_count"] == 47
    assert payload["collection_workbook_summary"]["planned_feedback_record_count"] == 44
    assert payload["distributions"]["provider_distribution"]["local"] == 1
    assert payload["distributions"]["feedback_type_distribution"]["workflow"] == 1
    assert payload["distributions"]["visualization_override_distribution"]["treemap"] == 1
    assert payload["distributions"]["result_quality_warning_code_distribution"] == {
        "dataset_without_chart": 1,
        "insight_suggestion_without_action": 1,
    }
    assert payload["result_quality_warning_labels"]["dataset_without_chart"] == "数据集未覆盖"
    assert payload["result_quality_warning_labels"]["insight_suggestion_without_action"] == (
        "建议不可行动"
    )
    assert payload["distributions"]["result_quality_warning_label_distribution"] == {
        "建议不可行动": 1,
        "数据集未覆盖": 1,
    }
    assert payload["distributions"]["result_quality_review_action_distribution"] == {
        "result_quality_review": 1
    }
    assert payload["distributions"]["failed_trace_stage_distribution"] == {
        "insight": 1,
        "visualization": 1,
    }
    assert len(payload["recent_comments"]) == 2
    assert output_path.exists()
    exported_payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert exported_payload["collection_workbook_summary"]["candidate_count"] == 47
    assert output_path.with_suffix(".md").exists()
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "可信观测覆盖率: `1.0`" in markdown
    assert "可信观测缺失记录: `2`" in markdown
    assert "可信观测准入: `否`" in markdown
    assert "可信观测语义证据记录: `2`" in markdown
    assert "模型驱动反馈记录: `2`" in markdown
    assert "模型驱动反馈占比: `1.0`" in markdown
    assert "目标偏好反馈记录: `10`" in markdown
    assert "偏好反馈剩余缺口: `8`" in markdown
    assert "目标修订反馈记录: `10`" in markdown
    assert "修订反馈剩余缺口: `9`" in markdown
    assert "目标模型驱动反馈记录: `10`" in markdown
    assert "模型驱动反馈剩余缺口: `8`" in markdown
    assert "模型来源准入: `否`" in markdown
    assert "可进入运营调优: `否`" in markdown
    assert "## 摘要" in markdown
    assert "有帮助反馈: `1`" in markdown
    assert "无帮助反馈: `1`" in markdown
    assert "有帮助比例: `0.5`" in markdown
    assert "评论记录: `2`" in markdown
    assert "平均评分: `3.5`" in markdown
    assert "偏好样本: `2`" in markdown
    assert "修订样本: `1`" in markdown
    assert "接受样本: `1`" in markdown
    assert "需修订样本: `1`" in markdown
    assert "接受比例: `0.5`" in markdown
    assert "平均偏好分: `0.125`" in markdown
    assert "可视化覆盖样本: `1`" in markdown
    assert "反馈已消费记录: `1`" in markdown
    assert "反馈已消费比例: `0.5`" in markdown
    assert "意图理解已消费记录: `1`" in markdown
    assert "## Summary" not in markdown
    assert "Helpful count" not in markdown
    assert "Unhelpful count" not in markdown
    assert "Helpful rate" not in markdown
    assert "Comment count" not in markdown
    assert "Average rating" not in markdown
    assert "Preference records" not in markdown
    assert "Revision records" not in markdown
    assert "Accepted count" not in markdown
    assert "Needs revision count" not in markdown
    assert "Accepted rate" not in markdown
    assert "Average preference score" not in markdown
    assert "Visualization override records" not in markdown
    assert "Feedback consumed records" not in markdown
    assert "Feedback consumed rate" not in markdown
    assert "Understanding consumed records" not in markdown
    assert "Trusted observability observed rate" not in markdown
    assert "Trusted observability coverage clear" not in markdown
    assert "Model-backed feedback" not in markdown
    assert "Target preference records" not in markdown
    assert "Remaining preference gap" not in markdown
    assert "Target revision records" not in markdown
    assert "Remaining revision gap" not in markdown
    assert "Target model-backed feedback records" not in markdown
    assert "Remaining model-backed feedback gap" not in markdown
    assert "Provider mix ready" not in markdown
    assert "Ready for operational tuning" not in markdown
    assert "## 运行后端分布" in markdown
    assert "## Runtime Backend Distribution" not in markdown
    assert "- 本地混合 API: 1" in markdown
    assert "- 兼容 API: 1" in markdown
    assert "`local_hybrid_api`: 1" not in markdown
    assert "`compatible_api`: 1" not in markdown
    assert "## 供应商分布" in markdown
    assert "## Provider Distribution" not in markdown
    assert "- 本地模型: 1" in markdown
    assert "`local`: 1" not in markdown
    assert "## 反馈类型分布" in markdown
    assert "## Feedback Type Distribution" not in markdown
    assert "- 图表偏好: 1" in markdown
    assert "- 工作流体验: 1" in markdown
    assert "`visualization_preference`: 1" not in markdown
    assert "`workflow`: 1" not in markdown
    assert "- 运行态: 2" in markdown
    assert "## 标签分布" in markdown
    assert "## Top Tags" not in markdown
    assert "## 可视化覆盖分布" in markdown
    assert "## Visualization Override Distribution" not in markdown
    assert "- 矩形树图: 1" in markdown
    assert "`treemap`: 1" not in markdown
    assert "## 反馈影响消费方" in markdown
    assert "## Feedback Impact Consumers" not in markdown
    assert "## 最新评论" in markdown
    assert "结果可信，图表也清楚" in markdown
    assert "审批后的等待时间偏长" in markdown
    assert "## Recent Comments" not in markdown
    assert "- 意图理解: 1" in markdown
    assert "`understanding`: 1" not in markdown
    assert "## 反馈信号类型" in markdown
    assert "## Feedback Signal Types" not in markdown
    assert "- 语义对象不一致: 1" in markdown
    assert "`semantic_object_mismatch`: 1" not in markdown
    assert "## 可信观测缺失证据" in markdown
    assert "- 修复尝试: 2" in markdown
    assert "`repair_attempts`: 2" not in markdown
    assert "## 可信观测复核行动" in markdown
    assert "- 补齐修复尝试: 2" in markdown
    assert "`fill_repair_attempts`: 2" not in markdown
    assert "## 可信观测语义证据" in markdown
    assert "- 命中指标: 3" in markdown
    assert "`semantic_matched_metric_count`: 3" not in markdown
    assert "## 可信观测失败轨迹样本" in markdown
    assert "trace-insight / 洞察生成 / blocked / 洞察证据不足" in markdown
    assert "图表偏好 / 评分 `5`: 结果可信，图表也清楚" in markdown
    assert "[本地混合 API/本地模型]" in markdown
    assert "[local_hybrid_api/local]" not in markdown
    assert "`visualization_preference` / rating" not in markdown
    assert " / rating `" not in markdown
    assert "评分 `" in markdown
    assert "## 结果质量告警标签" in markdown
    assert "- 数据集未覆盖: 1" in markdown
    assert "## 结果质量复核行动" in markdown
    assert "- 结果质量复核: 1" in markdown
    assert "`result_quality_review`: 1" not in markdown
    assert "## 失败轨迹阶段分布" in markdown
    assert "- 可视化: 1" in markdown
    assert "- 洞察生成: 1" in markdown
    assert "`visualization`: 1" not in markdown
    payload["distributions"]["failed_trace_stage_distribution"] = {
        "approval": 1,
        "execution": 1,
    }
    legacy_markdown = RuntimeFeedbackDashboardBuilder().render_markdown(payload)
    assert "- SQL 安全: 1" in legacy_markdown
    assert "- SQL 执行: 1" in legacy_markdown
    assert "`approval`: 1" not in legacy_markdown
    assert "`execution`: 1" not in legacy_markdown


def test_runtime_feedback_dashboard_blocks_operational_tuning_when_result_quality_needs_review(
    tmp_path: Path,
) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_manifest_path = tmp_path / "runtime_feedback_manifest.json"
    preference_path = tmp_path / "runtime_feedback_preference.jsonl"
    preference_manifest_path = tmp_path / "runtime_feedback_preference_manifest.json"
    revision_manifest_path = tmp_path / "runtime_feedback_revision_manifest.json"

    feedback_rows = []
    for index in range(50):
        row = {
            "session_id": f"s{index}",
            "feedback_type": "workflow",
            "helpful": True,
            "rating": 5,
            "trace": {
                "runtime_backend": "compatible_api",
                "understanding_trace": {"provider": "compatible_api"},
            },
        }
        if index == 0:
            row["ui_context"] = {
                "result_quality_observed": True,
                "result_quality_needs_review": True,
                "result_quality_warning_codes": ["dataset_without_chart"],
            }
            row["trace"]["result_quality_summary"] = {
                "observed": True,
                "needs_review": True,
                "warning_codes": ["dataset_without_chart"],
            }
        if index == 1:
            row["trace"]["trace_events"] = [
                {"stage": "insight", "status": "blocked"},
                {"stage": "execution", "status": "succeeded"},
            ]
        feedback_rows.append(row)

    feedback_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in feedback_rows) + "\n",
        encoding="utf-8",
    )
    feedback_manifest_path.write_text(
        json.dumps({"record_count": 50, "helpful_count": 50}, ensure_ascii=False),
        encoding="utf-8",
    )
    preference_path.write_text(
        "\n".join(
            json.dumps({"output": {"preference_label": "accepted"}}, ensure_ascii=False)
            for _ in range(10)
        )
        + "\n",
        encoding="utf-8",
    )
    preference_manifest_path.write_text(
        json.dumps({"record_count": 10, "accepted_count": 10}, ensure_ascii=False),
        encoding="utf-8",
    )
    revision_manifest_path.write_text(
        json.dumps({"record_count": 10}, ensure_ascii=False),
        encoding="utf-8",
    )

    output_path = tmp_path / "runtime_feedback_dashboard.json"
    payload = RuntimeFeedbackDashboardBuilder().build(
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest_path,
        preference_path=preference_path,
        preference_manifest_path=preference_manifest_path,
        revision_manifest_path=revision_manifest_path,
        output_path=output_path,
    )

    assert payload["summary"]["remaining_record_count"] == 0
    assert payload["summary"]["remaining_preference_count"] == 0
    assert payload["summary"]["remaining_revision_count"] == 0
    assert payload["summary"]["remaining_model_backed_record_count"] == 0
    assert payload["summary"]["provider_mix_ready"] is True
    assert payload["summary"]["result_quality_feedback_record_count"] == 2
    assert payload["summary"]["result_quality_needs_review_record_count"] == 2
    assert payload["summary"]["result_quality_review_clear"] is False
    assert payload["summary"]["ready_for_operational_tuning"] is False
    assert "结果质量复核准入: `否`" in output_path.with_suffix(".md").read_text(
        encoding="utf-8"
    )


def test_runtime_feedback_dashboard_blocks_operational_tuning_when_trusted_observability_missing(
    tmp_path: Path,
) -> None:
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_manifest_path = tmp_path / "runtime_feedback_manifest.json"
    preference_path = tmp_path / "runtime_feedback_preference.jsonl"
    preference_manifest_path = tmp_path / "runtime_feedback_preference_manifest.json"
    revision_manifest_path = tmp_path / "runtime_feedback_revision_manifest.json"

    feedback_rows = [
        {
            "session_id": f"s{index}",
            "feedback_type": "workflow",
            "helpful": True,
            "rating": 5,
            "trace": {
                "runtime_backend": "compatible_api",
                "understanding_trace": {"provider": "compatible_api"},
                "trace_events": [{"stage": "execution", "status": "succeeded"}],
            },
        }
        for index in range(50)
    ]
    feedback_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in feedback_rows) + "\n",
        encoding="utf-8",
    )
    feedback_manifest_path.write_text(
        json.dumps({"record_count": 50, "helpful_count": 50}, ensure_ascii=False),
        encoding="utf-8",
    )
    preference_path.write_text(
        "\n".join(
            json.dumps({"output": {"preference_label": "accepted"}}, ensure_ascii=False)
            for _ in range(10)
        )
        + "\n",
        encoding="utf-8",
    )
    preference_manifest_path.write_text(
        json.dumps({"record_count": 10, "accepted_count": 10}, ensure_ascii=False),
        encoding="utf-8",
    )
    revision_manifest_path.write_text(
        json.dumps({"record_count": 10}, ensure_ascii=False),
        encoding="utf-8",
    )

    payload = RuntimeFeedbackDashboardBuilder().build(
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest_path,
        preference_path=preference_path,
        preference_manifest_path=preference_manifest_path,
        revision_manifest_path=revision_manifest_path,
    )

    assert payload["summary"]["trusted_observability_observed_record_count"] == 50
    assert payload["summary"]["trusted_observability_missing_record_count"] == 50
    assert payload["summary"]["trusted_observability_coverage_clear"] is False
    assert payload["summary"]["ready_for_operational_tuning"] is False
