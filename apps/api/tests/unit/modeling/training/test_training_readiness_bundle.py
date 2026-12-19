"""训练就绪交付摘要测试。

覆盖 preflight、启动包、adapter 评测、执行报告和运行时反馈包汇总后的就绪状态契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from modeling.training.build_training_readiness_bundle import TrainingReadinessBundleBuilder


def test_training_readiness_bundle_builds_summary(tmp_path: Path) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(
            {
                "ready_for_training": False,
                "bundle_kind": "combined",
                "variant": "chat",
                "record_counts": {"train": 14, "valid": 1, "test": 3},
                "required_modules": {"torch": False, "transformers": True},
                "gpu_probe": {"ok": True},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    launch_bundle = tmp_path / "launch_bundle.json"
    launch_bundle.write_text(
        json.dumps(
            {
                "bundle_kind": "combined",
                "variant": "chat",
                "launch_assets": {
                    "powershell": "launch.ps1",
                    "bash": "launch.sh",
                    "env": "training.env",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    adapter_eval = tmp_path / "adapter_eval.json"
    adapter_eval.write_text(
        json.dumps(
            {
                "summary": {
                    "exact_match_rate": 0.2,
                    "fallback_case_count": 5,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    training_execution_report = tmp_path / "training_execution_report.json"
    training_execution_report.write_text(
        json.dumps(
            {
                "summary": {
                    "execution_confirmed": True,
                    "run_label": "combined_smoke_dlcv",
                    "observed_global_step": 1,
                    "adapter_artifacts_ready": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    runtime_feedback_pack = tmp_path / "runtime_feedback_pack.json"
    runtime_feedback_pack.write_text(
        json.dumps(
            {
                "summary": {
                    "feedback_record_count": 8,
                    "preference_record_count": 8,
                    "revision_record_count": 3,
                    "supervised_mix_record_count": 11,
                    "instruction_mix_record_count": 11,
                    "chat_mix_record_count": 11,
                    "preference_skipped_result_quality_needs_review_count": 1,
                    "revision_skipped_result_quality_needs_review_count": 2,
                    "skipped_result_quality_needs_review_count": 3,
                    "skipped_result_quality_warning_code_distribution": {
                        "dataset_without_chart": 2,
                        "insight_evidence_ref_drift": 1,
                    },
                    "skipped_result_quality_warning_label_distribution": {
                        "数据集未覆盖": 2,
                        "洞察引用漂移": 1,
                    },
                    "skipped_result_quality_failed_trace_stage_distribution": {
                        "execution": 1,
                        "insight": 1,
                        "visualization": 1,
                    },
                    "skipped_result_quality_trace_failure_record_count": 2,
                    "skipped_result_quality_trace_failure_samples": [
                        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
                        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
                    ],
                    "trusted_observability_evidence_type_distribution": {
                        "repair_attempts": 1,
                        "semantic_context": 3,
                        "trace_events": 2,
                    },
                    "trusted_observability_missing_evidence_distribution": {
                        "repair_attempts": 2,
                        "safety_decisions": 1,
                        "sql_generation_provenance": 1,
                    },
                    "trusted_observability_review_action_distribution": {
                        "fill_repair_attempts": 2,
                        "fill_safety_decisions": 1,
                        "fill_sql_generation_provenance": 1,
                    },
                    "trusted_observability_semantic_evidence_count_distribution": {
                        "semantic_matched_dimension_count": 2,
                        "semantic_matched_metric_count": 4,
                        "semantic_schema_warning_count": 2,
                    },
                    "trusted_observability_trace_failure_record_count": 2,
                    "trusted_observability_trace_failure_samples": [
                        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
                        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
                    ],
                    "ready_for_preference_tuning": True,
                    "ready_for_revision_tuning": True,
                    "ready_for_supervised_mix_tuning": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "readiness.json"
    payload = TrainingReadinessBundleBuilder().build(
        preflight_report_path=preflight,
        launch_bundle_path=launch_bundle,
        adapter_eval_path=adapter_eval,
        training_execution_report_path=training_execution_report,
        runtime_feedback_pack_path=runtime_feedback_pack,
        output_path=output,
    )

    assert payload["summary"]["bundle_kind"] == "combined"
    assert payload["summary"]["adapter_fallback_case_count"] == 5
    assert payload["summary"]["latest_training_execution_evidence_observed"] is True
    assert payload["summary"]["latest_training_execution_confirmed"] is True
    assert payload["summary"]["latest_training_run_label"] == "combined_smoke_dlcv"
    assert payload["summary"]["latest_training_global_step"] == 1
    assert payload["summary"]["runtime_feedback_preference_count"] == 8
    assert payload["summary"]["runtime_feedback_revision_count"] == 3
    assert payload["summary"]["runtime_feedback_supervised_mix_count"] == 11
    assert payload["summary"]["runtime_feedback_instruction_mix_count"] == 11
    assert payload["summary"]["runtime_feedback_chat_mix_count"] == 11
    assert payload["summary"]["runtime_feedback_preference_skipped_result_quality_needs_review_count"] == 1
    assert payload["summary"]["runtime_feedback_revision_skipped_result_quality_needs_review_count"] == 2
    assert payload["summary"]["runtime_feedback_skipped_result_quality_needs_review_count"] == 3
    assert payload["summary"]["runtime_feedback_skipped_result_quality_warning_code_distribution"] == {
        "dataset_without_chart": 2,
        "insight_evidence_ref_drift": 1,
    }
    assert payload["summary"]["runtime_feedback_skipped_result_quality_warning_label_distribution"] == {
        "数据集未覆盖": 2,
        "洞察引用漂移": 1,
    }
    assert payload["summary"]["runtime_feedback_skipped_result_quality_failed_trace_stage_distribution"] == {
        "insight": 1,
        "sql_execution": 1,
        "visualization": 1,
    }
    assert payload["summary"]["runtime_feedback_skipped_result_quality_trace_failure_record_count"] == 2
    assert payload["summary"]["runtime_feedback_skipped_result_quality_trace_failure_samples"] == [
        "trace-pref-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
        "trace-rev-skip / visualization / failed / 图表链路失败 / CHART_SPEC_ERROR",
    ]
    assert payload["summary"]["runtime_feedback_trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 1,
        "semantic_context": 3,
        "trace_events": 2,
    }
    assert payload["summary"]["runtime_feedback_trusted_observability_missing_evidence_distribution"] == {
        "repair_attempts": 2,
        "safety_decisions": 1,
        "sql_generation_provenance": 1,
    }
    assert payload["summary"]["runtime_feedback_trusted_observability_review_action_distribution"] == {
        "fill_repair_attempts": 2,
        "fill_safety_decisions": 1,
        "fill_sql_generation_provenance": 1,
    }
    assert payload["summary"]["runtime_feedback_trusted_observability_coverage_clear"] is False
    assert payload["summary"]["runtime_feedback_trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_dimension_count": 2,
        "semantic_matched_metric_count": 4,
        "semantic_schema_warning_count": 2,
    }
    assert payload["summary"]["runtime_feedback_trusted_observability_trace_failure_record_count"] == 2
    assert payload["summary"]["runtime_feedback_trusted_observability_trace_failure_samples"] == [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
    ]
    assert payload["summary"]["runtime_feedback_ready_for_tuning"] is False
    assert payload["summary"]["runtime_feedback_ready_for_revision_tuning"] is False
    assert payload["summary"]["runtime_feedback_ready_for_supervised_mix_tuning"] is False
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 训练就绪包" in markdown
    assert "最新训练执行已确认: `是`" in markdown
    assert "最新训练运行标签: `combined_smoke_dlcv`" in markdown
    assert "Latest training execution confirmed" not in markdown
    assert "运行反馈隔离样本待复核: `3`" in markdown
    assert (
        "运行反馈隔离复核信号: `数据集未覆盖: 2 · 洞察引用漂移: 1`"
        in markdown
    )
    assert (
        "运行反馈可信观测语义证据: `命中指标: 4 · 命中维度: 2 · Schema 告警: 2`"
        in markdown
    )
    assert (
        "运行反馈可信观测失败轨迹记录: `2`"
        in markdown
    )
    assert "运行反馈隔离失败轨迹记录: `2`" in markdown
    assert (
        "运行反馈可信观测缺失证据: `SQL 生成证据: 1 · 安全决策: 1 · 修复尝试: 2`"
        in markdown
    )
    assert (
        "运行反馈可信观测复核行动: `补齐 SQL 生成证据: 1 · 补齐安全决策: 1 · 补齐修复尝试: 2`"
        in markdown
    )
    assert "运行反馈可信观测准入: `否`" in markdown
    assert "运行反馈调优准入: `否`" in markdown
    assert "Runtime feedback skipped result quality needs-review records" not in markdown
    assert "Runtime feedback trusted observability coverage clear" not in markdown
    assert output.exists()
    assert output.with_suffix(".md").exists()


def test_training_readiness_bundle_markdown_humanizes_unknown_bundle_fields(
    tmp_path: Path,
) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    launch_bundle = tmp_path / "launch_bundle.json"
    launch_bundle.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    adapter_eval = tmp_path / "adapter_eval.json"
    adapter_eval.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    output = tmp_path / "readiness.json"

    TrainingReadinessBundleBuilder().build(
        preflight_report_path=preflight,
        launch_bundle_path=launch_bundle,
        adapter_eval_path=adapter_eval,
        output_path=output,
    )

    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "包类型: `未记录`" in markdown
    assert "变体: `未记录`" in markdown
    assert "包类型: `unknown`" not in markdown
    assert "变体: `unknown`" not in markdown


def test_training_readiness_bundle_infers_bundle_fields_from_training_execution_report(
    tmp_path: Path,
) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    launch_bundle = tmp_path / "launch_bundle.json"
    launch_bundle.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    adapter_eval = tmp_path / "adapter_eval.json"
    adapter_eval.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    training_execution_report = tmp_path / "training_execution_report.json"
    training_execution_report.write_text(
        json.dumps(
            {
                "summary": {
                    "variant": "chat",
                    "execution_confirmed": True,
                },
                "pipeline_manifest": {
                    "bundle_manifest_path": (
                        "modeling/configs/generated/combined/bundle_manifest.json"
                    ),
                    "variant": "chat",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "readiness.json"

    payload = TrainingReadinessBundleBuilder().build(
        preflight_report_path=preflight,
        launch_bundle_path=launch_bundle,
        adapter_eval_path=adapter_eval,
        training_execution_report_path=training_execution_report,
        output_path=output,
    )

    assert payload["summary"]["bundle_kind"] == "combined"
    assert payload["summary"]["variant"] == "chat"
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "包类型: `combined`" in markdown
    assert "变体: `chat`" in markdown
    assert "`unknown`" not in markdown


def test_training_readiness_bundle_treats_confirmed_assets_as_ready_without_gpu(
    tmp_path: Path,
) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(
            {
                "ready_for_training": False,
                "bundle_kind": "combined",
                "variant": "chat",
                "record_counts": {"train": 134, "valid": 16, "test": 18},
                "required_modules": {"torch": True, "transformers": True, "datasets": True},
                "gpu_probe": {"ok": False},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    launch_bundle = tmp_path / "launch_bundle.json"
    launch_bundle.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    adapter_eval = tmp_path / "adapter_eval.json"
    adapter_eval.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    training_execution_report = tmp_path / "training_execution_report.json"
    training_execution_report.write_text(
        json.dumps(
            {
                "summary": {
                    "execution_confirmed": True,
                    "observed_global_step": 1,
                    "adapter_artifacts_ready": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "readiness.json"

    payload = TrainingReadinessBundleBuilder().build(
        preflight_report_path=preflight,
        launch_bundle_path=launch_bundle,
        adapter_eval_path=adapter_eval,
        training_execution_report_path=training_execution_report,
        output_path=output,
    )

    assert payload["summary"]["ready_for_training"] is True
    assert payload["summary"]["training_assets_ready"] is True
    assert payload["summary"]["training_environment_ready"] is False
    assert payload["summary"]["gpu_ok"] is False
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "训练资产就绪: `是`" in markdown
    assert "正式训练环境就绪: `否`" in markdown


def test_training_readiness_bundle_does_not_treat_placeholder_execution_report_as_evidence(
    tmp_path: Path,
) -> None:
    preflight = tmp_path / "preflight.json"
    preflight.write_text(
        json.dumps(
            {
                "ready_for_training": False,
                "bundle_kind": "combined",
                "variant": "chat",
                "record_counts": {"train": 0, "valid": 0, "test": 0},
                "required_modules": {},
                "gpu_probe": {"ok": False},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    launch_bundle = tmp_path / "launch_bundle.json"
    launch_bundle.write_text(json.dumps({}, ensure_ascii=False), encoding="utf-8")
    adapter_eval = tmp_path / "adapter_eval.json"
    adapter_eval.write_text(json.dumps({"summary": {}}, ensure_ascii=False), encoding="utf-8")
    training_execution_report = tmp_path / "training_execution_report.json"
    training_execution_report.write_text(
        json.dumps(
            {
                "summary": {
                    "run_label": "combined_smoke_dlcv",
                    "execution_confirmed": False,
                    "pipeline_manifest_available": False,
                    "observed_global_step": 0,
                    "adapter_artifacts_ready": False,
                },
                "paths": {
                    "pipeline_manifest_path": (
                        "modeling/training/runs/nl_ir_pipeline_combined_smoke_dlcv/"
                        "pipeline_manifest.json"
                    )
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "readiness.json"

    payload = TrainingReadinessBundleBuilder().build(
        preflight_report_path=preflight,
        launch_bundle_path=launch_bundle,
        adapter_eval_path=adapter_eval,
        training_execution_report_path=training_execution_report,
        output_path=output,
    )

    assert payload["summary"]["training_execution_report_available"] is True
    assert payload["summary"]["latest_training_execution_evidence_observed"] is False
    assert payload["summary"]["latest_training_execution_confirmed"] is False
    assert payload["summary"]["latest_training_run_label"] == "combined_smoke_dlcv"
    assert payload["summary"]["latest_training_global_step"] == 0
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "训练执行报告可用: `是`" in markdown
    assert "最新训练执行证据已观察: `否`" in markdown
    assert "最新训练执行已确认: `否`" in markdown
