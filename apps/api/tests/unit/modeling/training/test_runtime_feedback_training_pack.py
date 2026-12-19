"""运行时反馈训练包构建测试。

覆盖反馈、偏好、修订和 dashboard 输入汇总到训练数据包的质量门槛契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from modeling.training.package_runtime_feedback_training_pack import (
    RuntimeFeedbackTrainingPackBuilder,
)


def test_runtime_feedback_training_pack_builds_summary(tmp_path: Path) -> None:
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_dataset = tmp_path / "runtime_feedback_preference.jsonl"
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_dataset = tmp_path / "runtime_feedback_revision.jsonl"
    runtime_dashboard = tmp_path / "runtime_dashboard.json"

    feedback_manifest.write_text(
        json.dumps({"record_count": 8, "helpful_count": 6, "unhelpful_count": 2}, ensure_ascii=False),
        encoding="utf-8",
    )
    preference_manifest.write_text(
        json.dumps(
            {
                "record_count": 8,
                "accepted_count": 6,
                "needs_revision_count": 2,
                "average_preference_score": 0.42,
                "skipped_result_quality_needs_review_count": 1,
                "skipped_result_quality_warning_code_distribution": {
                    "custom_result_quality_warning": 1,
                    "dataset_without_chart": 1,
                },
                "skipped_result_quality_warning_label_distribution": {
                    "自定义复核信号": 1,
                    "数据集未覆盖": 1,
                },
                "skipped_result_quality_failed_trace_stage_distribution": {
                    "insight": 1
                },
                "skipped_result_quality_trace_failure_record_count": 1,
                "skipped_result_quality_trace_failure_samples": [
                    "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
                ],
                "trusted_observability_evidence_type_distribution": {
                    "semantic_context": 2,
                    "trace_events": 2,
                },
                "trusted_observability_missing_evidence_distribution": {
                    "repair_attempts": 1,
                    "safety_decisions": 1,
                },
                "trusted_observability_review_action_distribution": {
                    "fill_repair_attempts": 1,
                    "fill_safety_decisions": 1,
                },
                "trusted_observability_semantic_evidence_count_distribution": {
                    "semantic_matched_metric_count": 4,
                    "semantic_schema_warning_count": 1,
                },
                "trusted_observability_trace_failure_record_count": 1,
                "trusted_observability_trace_failure_samples": [
                    "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    preference_dataset.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "task": "runtime_feedback_preference",
                        "input": {"tags": ["accepted"]},
                        "metadata": {"session_id": "s-1"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps({"task": "runtime_feedback_preference", "metadata": {"session_id": "s-2"}}, ensure_ascii=False),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    revision_manifest.write_text(
        json.dumps(
            {
                "record_count": 3,
                "feedback_type_distribution": {"workflow": 2},
                "skipped_result_quality_needs_review_count": 2,
                "skipped_result_quality_warning_code_distribution": {
                    "dataset_without_chart": 1,
                    "insight_evidence_ref_drift": 1,
                },
                "skipped_result_quality_failed_trace_stage_distribution": {
                    "execution": 1,
                    "visualization": 1,
                },
                "skipped_result_quality_trace_failure_record_count": 1,
                "skipped_result_quality_trace_failure_samples": [
                    "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
                ],
                "trusted_observability_evidence_type_distribution": {
                    "repair_attempts": 1,
                    "semantic_context": 1,
                },
                "trusted_observability_missing_evidence_distribution": {
                    "repair_attempts": 1,
                    "sql_generation_provenance": 1,
                },
                "trusted_observability_review_action_distribution": {
                    "fill_repair_attempts": 1,
                    "fill_sql_generation_provenance": 1,
                },
                "trusted_observability_semantic_evidence_count_distribution": {
                    "semantic_matched_dimension_count": 2,
                    "semantic_schema_warning_count": 1,
                },
                "trusted_observability_trace_failure_record_count": 1,
                "trusted_observability_trace_failure_samples": [
                    "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    revision_dataset.write_text(
        "\n".join(
            [
                json.dumps({"task": "runtime_feedback_revision", "metadata": {"session_id": "r-1"}}, ensure_ascii=False),
                json.dumps({"task": "runtime_feedback_revision", "metadata": {"session_id": "r-2"}}, ensure_ascii=False),
                json.dumps({"task": "runtime_feedback_revision", "metadata": {"session_id": "r-3"}}, ensure_ascii=False),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    runtime_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "helpful_rate": 0.75,
                    "accepted_rate": 0.75,
                    "visualization_override_record_count": 2,
                },
                "result_quality_warning_labels": {
                    "dataset_without_chart": "数据集未覆盖",
                    "insight_evidence_ref_drift": "洞察引用漂移",
                },
                "distributions": {
                    "tag_distribution": {
                        "accepted": 1,
                        "runtime": 1,
                        "visual_override": 2,
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_path = tmp_path / "runtime_feedback_training_pack.json"
    output_dataset_dir = tmp_path / "training_pack"
    payload = RuntimeFeedbackTrainingPackBuilder().build(
        feedback_manifest_path=feedback_manifest,
        preference_dataset_path=preference_dataset,
        preference_manifest_path=preference_manifest,
        revision_dataset_path=revision_dataset,
        revision_manifest_path=revision_manifest,
        runtime_dashboard_path=runtime_dashboard,
        output_path=output_path,
        output_dataset_dir=output_dataset_dir,
        min_records=5,
        min_negative_records=2,
        min_revision_records=3,
    )

    assert payload["summary"]["feedback_record_count"] == 8
    assert payload["summary"]["preference_record_count"] == 8
    assert payload["summary"]["revision_record_count"] == 3
    assert payload["summary"]["supervised_mix_record_count"] == 5
    assert payload["summary"]["instruction_mix_record_count"] == 5
    assert payload["summary"]["chat_mix_record_count"] == 5
    assert payload["summary"]["preference_skipped_result_quality_needs_review_count"] == 1
    assert payload["summary"]["revision_skipped_result_quality_needs_review_count"] == 2
    assert payload["summary"]["skipped_result_quality_needs_review_count"] == 3
    assert payload["summary"]["skipped_result_quality_warning_code_distribution"] == {
        "custom_result_quality_warning": 1,
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert payload["summary"]["skipped_result_quality_warning_label_distribution"] == {
        "自定义复核信号": 1,
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert payload["summary"]["skipped_result_quality_failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert payload["summary"]["skipped_result_quality_trace_failure_record_count"] == 2
    assert payload["summary"]["skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    assert payload["summary"]["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 1,
        "semantic_context": 3,
        "trace_events": 2,
    }
    assert payload["summary"]["trusted_observability_missing_evidence_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }
    assert payload["summary"]["trusted_observability_review_action_distribution"] == {
        "fill_repair_attempts": 2,
        "fill_safety_decisions": 1,
        "fill_sql_generation_provenance": 1,
    }
    assert payload["summary"]["trusted_observability_coverage_clear"] is False
    assert payload["summary"]["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_dimension_count": 2,
        "semantic_matched_metric_count": 4,
        "semantic_schema_warning_count": 2,
    }
    assert payload["summary"]["trusted_observability_trace_failure_record_count"] == 2
    assert payload["summary"]["trusted_observability_trace_failure_samples"] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert payload["summary"]["ready_for_preference_tuning"] is False
    assert payload["summary"]["ready_for_revision_tuning"] is False
    assert payload["summary"]["ready_for_supervised_mix_tuning"] is False
    assert (
        "结果质量待复核样本已被隔离，当前 3 条需先完成复核"
        in payload["summary"]["unmet_conditions"]
    )
    assert any(
        "可信观测证据缺失" in item
        and "SQL 生成证据: 1" in item
        and "安全决策: 1" in item
        and "修复尝试: 2" in item
        for item in payload["summary"]["unmet_conditions"]
    )
    assert payload["summary"]["visualization_override_record_count"] == 2
    assert payload["summary"]["tag_distribution"]["visual_override"] == 2
    assert payload["summary"]["tag_distribution"]["accepted"] == 1
    assert (output_dataset_dir / "runtime_feedback_instruction_mix.jsonl").exists()
    assert (output_dataset_dir / "runtime_feedback_chat_mix.jsonl").exists()
    assert (output_dataset_dir / "runtime_feedback_supervised_mix.jsonl").exists()
    assert (output_dataset_dir / "runtime_feedback_training_pack_manifest.json").exists()
    pack_manifest = json.loads(
        (output_dataset_dir / "runtime_feedback_training_pack_manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert pack_manifest["ready_for_preference_tuning"] is False
    assert pack_manifest["ready_for_revision_tuning"] is False
    assert pack_manifest["skipped_result_quality_warning_label_distribution"] == {
        "自定义复核信号": 1,
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert pack_manifest["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 1,
        "semantic_context": 3,
        "trace_events": 2,
    }
    assert pack_manifest["trusted_observability_missing_evidence_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }
    assert pack_manifest["trusted_observability_review_action_distribution"] == {
        "fill_repair_attempts": 2,
        "fill_safety_decisions": 1,
        "fill_sql_generation_provenance": 1,
    }
    assert pack_manifest["trusted_observability_coverage_clear"] is False
    assert pack_manifest["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_dimension_count": 2,
        "semantic_matched_metric_count": 4,
        "semantic_schema_warning_count": 2,
    }
    assert pack_manifest["trusted_observability_trace_failure_record_count"] == 2
    assert pack_manifest["trusted_observability_trace_failure_samples"] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert pack_manifest["skipped_result_quality_trace_failure_record_count"] == 2
    assert pack_manifest["skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "隔离样本结果质量待复核记录: `3`" in markdown
    assert (
        "隔离样本结果质量复核信号: `数据集未覆盖: 2 · 洞察引用漂移: 1 · 自定义复核信号: 1`"
        in markdown
    )
    assert "Skipped result quality warning codes:" not in markdown
    assert "Skipped result quality needs-review records" not in markdown
    assert "`{'数据集未覆盖': 2" not in markdown
    assert "dataset_without_chart" not in markdown
    assert "insight_evidence_ref_drift" not in markdown
    assert (
        "隔离样本失败轨迹阶段: `SQL 执行: 1 · 可视化: 1 · 洞察生成: 1`"
        in markdown
    )
    assert (
        "可信观测语义证据: `命中指标: 4 · 命中维度: 2 · Schema 告警: 2`"
        in markdown
    )
    assert "可信观测失败轨迹记录: `2`" in markdown
    assert "隔离样本失败轨迹记录: `2`" in markdown
    assert (
        "可信观测缺失证据: `SQL 生成证据: 1 · 安全决策: 1 · 修复尝试: 2`"
        in markdown
    )
    assert (
        "可信观测复核行动: `补齐 SQL 生成证据: 1 · 补齐安全决策: 1 · 补齐修复尝试: 2`"
        in markdown
    )
    assert "供应商分布: `未知: 5`" in markdown
    assert "标签分布: `运行态: 1 · 图表调整: 2 · 保留结果: 1`" in markdown
    assert "Provider distribution" not in markdown
    assert "Tag distribution" not in markdown
    assert "Helpful rate" not in markdown
    assert "Ready for supervised mix tuning" not in markdown
    assert "visual_override" not in markdown
    assert "accepted': 1" not in markdown
    assert "可信观测准入: `否`" in markdown
    assert "Trusted observability coverage clear" not in markdown
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()


def test_runtime_feedback_training_pack_blocks_when_trusted_observability_missing(
    tmp_path: Path,
) -> None:
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_dataset = tmp_path / "runtime_feedback_preference.jsonl"
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_dataset = tmp_path / "runtime_feedback_revision.jsonl"
    runtime_dashboard = tmp_path / "runtime_dashboard.json"

    feedback_manifest.write_text(
        json.dumps({"record_count": 23}, ensure_ascii=False),
        encoding="utf-8",
    )
    preference_manifest.write_text(
        json.dumps(
            {
                "record_count": 20,
                "accepted_count": 17,
                "needs_revision_count": 3,
                "average_preference_score": 0.5,
                "trusted_observability_evidence_type_distribution": {
                    "trace_events": 20,
                    "semantic_context": 18,
                },
                "trusted_observability_missing_evidence_distribution": {
                    "sql_generation_provenance": 2,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    preference_dataset.write_text(
        "\n".join(
            json.dumps(
                {
                    "task": "runtime_feedback_preference",
                    "question": f"case {index}",
                    "input": {"tags": ["accepted"]},
                    "output": {"accepted": True},
                    "metadata": {"session_id": f"s-{index}"},
                },
                ensure_ascii=False,
            )
            for index in range(20)
        )
        + "\n",
        encoding="utf-8",
    )
    revision_manifest.write_text(
        json.dumps({"record_count": 3}, ensure_ascii=False),
        encoding="utf-8",
    )
    revision_dataset.write_text(
        "\n".join(
            json.dumps(
                {
                    "task": "runtime_feedback_revision",
                    "question": f"revision {index}",
                    "input": {},
                    "output": {},
                    "metadata": {"session_id": f"r-{index}"},
                },
                ensure_ascii=False,
            )
            for index in range(3)
        )
        + "\n",
        encoding="utf-8",
    )
    runtime_dashboard.write_text(
        json.dumps(
            {
                "summary": {
                    "helpful_rate": 1.0,
                    "accepted_rate": 0.85,
                    "visualization_override_record_count": 0,
                },
                "distributions": {"tag_distribution": {"accepted": 20}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    payload = RuntimeFeedbackTrainingPackBuilder().build(
        feedback_manifest_path=feedback_manifest,
        preference_dataset_path=preference_dataset,
        preference_manifest_path=preference_manifest,
        revision_dataset_path=revision_dataset,
        revision_manifest_path=revision_manifest,
        runtime_dashboard_path=runtime_dashboard,
        min_revision_records=4,
    )

    assert payload["summary"]["trusted_observability_missing_evidence_distribution"] == {
        "sql_generation_provenance": 2,
    }
    assert payload["summary"]["trusted_observability_coverage_clear"] is False
    assert payload["summary"]["ready_for_preference_tuning"] is False
    assert payload["summary"]["ready_for_revision_tuning"] is False
    assert payload["summary"]["ready_for_supervised_mix_tuning"] is False
    assert any(
        "可信观测证据缺失" in item
        and "SQL 生成证据: 2" in item
        for item in payload["summary"]["unmet_conditions"]
    )
    assert "修订样本数不足，当前 3 < 4" in payload["summary"]["unmet_conditions"]
    assert all("revision 样本数不足" not in item for item in payload["summary"]["unmet_conditions"])
