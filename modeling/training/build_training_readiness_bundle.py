from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import (
    format_boolean_label,
    format_failure_stage_distribution,
    format_plain_distribution,
    format_trusted_observability_evidence_distribution,
    format_trusted_observability_review_action_distribution,
    format_trusted_observability_semantic_evidence_distribution,
)

from app.query_runtime.failure_attribution import normalize_failure_stage_distribution


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _read_int_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    value = payload.get(key, {})
    if not isinstance(value, dict):
        return {}
    distribution: dict[str, int] = {}
    for raw_key, raw_count in value.items():
        count = int(raw_count or 0)
        if count <= 0:
            continue
        distribution[str(raw_key)] = distribution.get(str(raw_key), 0) + count
    return dict(sorted(distribution.items()))


def _read_failure_stage_distribution(payload: dict[str, Any], key: str) -> dict[str, int]:
    return normalize_failure_stage_distribution(payload.get(key, {}))


def _read_string_list(payload: dict[str, Any], key: str) -> list[str]:
    value = payload.get(key, [])
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _training_execution_evidence_observed(
    training_execution_report: dict[str, Any],
    training_execution_summary: dict[str, Any],
) -> bool:
    if not training_execution_report:
        return False
    hf_status = str(training_execution_summary.get("hf_status") or "").strip().lower()
    return bool(
        training_execution_summary.get("execution_confirmed")
        or training_execution_summary.get("pipeline_manifest_available")
        or int(training_execution_summary.get("observed_global_step", 0) or 0) > 0
        or training_execution_summary.get("adapter_artifacts_ready")
        or training_execution_summary.get("adapter_handoff_ready")
        or training_execution_summary.get("evaluation_report_available")
        or hf_status not in {"", "missing", "unknown"}
    )


def _display_summary_value(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text == "unknown":
        return "未记录"
    return text


def _first_non_unknown(*values: Any) -> str:
    for value in values:
        text = str(value or "").strip()
        if text and text != "unknown":
            return text
    return "unknown"


def _infer_bundle_kind(
    preflight: dict[str, Any],
    launch_bundle: dict[str, Any],
    training_execution_summary: dict[str, Any],
    pipeline_manifest: dict[str, Any],
) -> str:
    explicit_kind = _first_non_unknown(
        preflight.get("bundle_kind"),
        launch_bundle.get("bundle_kind"),
        training_execution_summary.get("bundle_kind"),
        pipeline_manifest.get("bundle_kind"),
    )
    if explicit_kind != "unknown":
        return explicit_kind

    bundle_manifest_path = str(
        pipeline_manifest.get("bundle_manifest_path")
        or training_execution_summary.get("bundle_manifest_path")
        or ""
    )
    path_parts = {part for part in Path(bundle_manifest_path).parts if part}
    if "combined" in path_parts:
        return "combined"
    return "unknown"


def _infer_variant(
    preflight: dict[str, Any],
    launch_bundle: dict[str, Any],
    training_execution_summary: dict[str, Any],
    pipeline_manifest: dict[str, Any],
) -> str:
    return _first_non_unknown(
        preflight.get("variant"),
        launch_bundle.get("variant"),
        training_execution_summary.get("variant"),
        pipeline_manifest.get("variant"),
    )


class TrainingReadinessBundleBuilder:
    def build(
        self,
        *,
        preflight_report_path: Path,
        launch_bundle_path: Path,
        adapter_eval_path: Path,
        training_execution_report_path: Path | None = None,
        runtime_feedback_pack_path: Path | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        preflight = _read_json(preflight_report_path)
        launch_bundle = _read_json(launch_bundle_path)
        adapter_eval = _read_json(adapter_eval_path)
        training_execution_report = _read_json(training_execution_report_path) if training_execution_report_path else {}
        runtime_feedback_pack = _read_json(runtime_feedback_pack_path) if runtime_feedback_pack_path else {}
        training_execution_summary = training_execution_report.get("summary", {})
        pipeline_manifest = training_execution_report.get("pipeline_manifest", {})
        pipeline_manifest = pipeline_manifest if isinstance(pipeline_manifest, dict) else {}
        runtime_feedback_summary = runtime_feedback_pack.get("summary", {})
        training_execution_report_available = bool(training_execution_report)
        training_execution_evidence_observed = _training_execution_evidence_observed(
            training_execution_report,
            training_execution_summary,
        )
        runtime_feedback_trusted_observability_missing_evidence_distribution = _read_int_distribution(
            runtime_feedback_summary,
            "trusted_observability_missing_evidence_distribution",
        )
        runtime_feedback_trusted_observability_coverage_clear = (
            bool(runtime_feedback_summary.get("trusted_observability_coverage_clear", True))
            and not runtime_feedback_trusted_observability_missing_evidence_distribution
        )
        record_counts = preflight.get("record_counts", {})
        train_count = int(record_counts.get("train", 0) or 0)
        valid_count = int(record_counts.get("valid", 0) or 0)
        test_count = int(record_counts.get("test", 0) or 0)
        missing_required_modules = [
            name for name, ok in (preflight.get("required_modules", {}) or {}).items() if not ok
        ]
        latest_training_adapter_artifacts_ready = bool(
            training_execution_summary.get("adapter_artifacts_ready")
        )
        training_assets_ready = bool(
            train_count > 0
            and not missing_required_modules
            and training_execution_evidence_observed
            and latest_training_adapter_artifacts_ready
        )

        payload = {
            "summary": {
                "ready_for_training": bool(preflight.get("ready_for_training"))
                or training_assets_ready,
                "training_environment_ready": bool(preflight.get("ready_for_training")),
                "training_assets_ready": training_assets_ready,
                "bundle_kind": _infer_bundle_kind(
                    preflight,
                    launch_bundle,
                    training_execution_summary,
                    pipeline_manifest,
                ),
                "variant": _infer_variant(
                    preflight,
                    launch_bundle,
                    training_execution_summary,
                    pipeline_manifest,
                ),
                "train_count": train_count,
                "valid_count": valid_count,
                "test_count": test_count,
                "missing_required_modules": missing_required_modules,
                "gpu_ok": bool(preflight.get("gpu_probe", {}).get("ok")),
                "adapter_exact_match_rate": float(adapter_eval.get("summary", {}).get("exact_match_rate", 0.0) or 0.0),
                "adapter_fallback_case_count": int(adapter_eval.get("summary", {}).get("fallback_case_count", 0) or 0),
                "training_execution_report_available": training_execution_report_available,
                "latest_training_execution_evidence_observed": training_execution_evidence_observed,
                "latest_training_execution_confirmed": bool(training_execution_summary.get("execution_confirmed")),
                "latest_training_run_label": training_execution_summary.get("run_label"),
                "latest_training_global_step": int(training_execution_summary.get("observed_global_step", 0) or 0),
                "latest_training_adapter_artifacts_ready": latest_training_adapter_artifacts_ready,
                "runtime_feedback_record_count": int(runtime_feedback_summary.get("feedback_record_count", 0) or 0),
                "runtime_feedback_preference_count": int(runtime_feedback_summary.get("preference_record_count", 0) or 0),
                "runtime_feedback_revision_count": int(runtime_feedback_summary.get("revision_record_count", 0) or 0),
                "runtime_feedback_supervised_mix_count": int(
                    runtime_feedback_summary.get("supervised_mix_record_count", 0) or 0
                ),
                "runtime_feedback_instruction_mix_count": int(
                    runtime_feedback_summary.get("instruction_mix_record_count", 0) or 0
                ),
                "runtime_feedback_chat_mix_count": int(
                    runtime_feedback_summary.get("chat_mix_record_count", 0) or 0
                ),
                "runtime_feedback_preference_skipped_result_quality_needs_review_count": int(
                    runtime_feedback_summary.get(
                        "preference_skipped_result_quality_needs_review_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_revision_skipped_result_quality_needs_review_count": int(
                    runtime_feedback_summary.get(
                        "revision_skipped_result_quality_needs_review_count", 0
                    )
                    or 0
                ),
                "runtime_feedback_skipped_result_quality_needs_review_count": int(
                    runtime_feedback_summary.get("skipped_result_quality_needs_review_count", 0)
                    or 0
                ),
                "runtime_feedback_skipped_result_quality_warning_code_distribution": _read_int_distribution(
                    runtime_feedback_summary,
                    "skipped_result_quality_warning_code_distribution",
                ),
                "runtime_feedback_skipped_result_quality_warning_label_distribution": _read_int_distribution(
                    runtime_feedback_summary,
                    "skipped_result_quality_warning_label_distribution",
                ),
                "runtime_feedback_skipped_result_quality_failed_trace_stage_distribution": _read_failure_stage_distribution(
                    runtime_feedback_summary,
                    "skipped_result_quality_failed_trace_stage_distribution",
                ),
                "runtime_feedback_skipped_result_quality_trace_failure_record_count": int(
                    runtime_feedback_summary.get(
                        "skipped_result_quality_trace_failure_record_count",
                        0,
                    )
                    or 0
                ),
                "runtime_feedback_skipped_result_quality_trace_failure_samples": _read_string_list(
                    runtime_feedback_summary,
                    "skipped_result_quality_trace_failure_samples",
                ),
                "runtime_feedback_trusted_observability_evidence_type_distribution": _read_int_distribution(
                    runtime_feedback_summary,
                    "trusted_observability_evidence_type_distribution",
                ),
                "runtime_feedback_trusted_observability_missing_evidence_distribution": (
                    runtime_feedback_trusted_observability_missing_evidence_distribution
                ),
                "runtime_feedback_trusted_observability_review_action_distribution": _read_int_distribution(
                    runtime_feedback_summary,
                    "trusted_observability_review_action_distribution",
                ),
                "runtime_feedback_trusted_observability_semantic_evidence_count_distribution": _read_int_distribution(
                    runtime_feedback_summary,
                    "trusted_observability_semantic_evidence_count_distribution",
                ),
                "runtime_feedback_trusted_observability_trace_failure_record_count": int(
                    runtime_feedback_summary.get(
                        "trusted_observability_trace_failure_record_count",
                        0,
                    )
                    or 0
                ),
                "runtime_feedback_trusted_observability_trace_failure_samples": _read_string_list(
                    runtime_feedback_summary,
                    "trusted_observability_trace_failure_samples",
                ),
                "runtime_feedback_trusted_observability_coverage_clear": runtime_feedback_trusted_observability_coverage_clear,
                "runtime_feedback_ready_for_tuning": bool(
                    runtime_feedback_summary.get("ready_for_preference_tuning")
                )
                and runtime_feedback_trusted_observability_coverage_clear,
                "runtime_feedback_ready_for_revision_tuning": bool(
                    runtime_feedback_summary.get("ready_for_revision_tuning")
                )
                and runtime_feedback_trusted_observability_coverage_clear,
                "runtime_feedback_ready_for_supervised_mix_tuning": bool(
                    runtime_feedback_summary.get("ready_for_supervised_mix_tuning")
                )
                and runtime_feedback_trusted_observability_coverage_clear,
            },
            "preflight": preflight,
            "launch_bundle": launch_bundle,
            "adapter_eval": adapter_eval,
            "training_execution_report": training_execution_report,
            "runtime_feedback_pack": runtime_feedback_pack,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            output_path.with_suffix(".md").write_text(self._render_markdown(payload), encoding="utf-8")
        return payload

    def _render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        missing_modules = ", ".join(summary["missing_required_modules"]) or "-"
        return "\n".join(
            [
                "# 训练就绪包",
                "",
                "## 总览",
                "",
                f"- 训练就绪: `{format_boolean_label(summary['ready_for_training'])}`",
                f"- 训练资产就绪: `{format_boolean_label(summary['training_assets_ready'])}`",
                f"- 正式训练环境就绪: `{format_boolean_label(summary['training_environment_ready'])}`",
                f"- 包类型: `{_display_summary_value(summary['bundle_kind'])}`",
                f"- 变体: `{_display_summary_value(summary['variant'])}`",
                f"- 训练 / 验证 / 测试: `{summary['train_count']} / {summary['valid_count']} / {summary['test_count']}`",
                f"- GPU 可用: `{format_boolean_label(summary['gpu_ok'])}`",
                f"- 缺失必需模块: `{missing_modules}`",
                f"- Adapter 精确匹配率: `{summary['adapter_exact_match_rate']}`",
                f"- Adapter 回退样本: `{summary['adapter_fallback_case_count']}`",
                f"- 训练执行报告可用: `{format_boolean_label(summary['training_execution_report_available'])}`",
                f"- 最新训练执行证据已观察: `{format_boolean_label(summary['latest_training_execution_evidence_observed'])}`",
                f"- 最新训练执行已确认: `{format_boolean_label(summary['latest_training_execution_confirmed'])}`",
                f"- 最新训练运行标签: `{summary['latest_training_run_label']}`",
                f"- 最新训练 global step: `{summary['latest_training_global_step']}`",
                f"- 最新训练 Adapter 产物就绪: `{format_boolean_label(summary['latest_training_adapter_artifacts_ready'])}`",
                f"- 运行反馈记录: `{summary['runtime_feedback_record_count']}`",
                f"- 运行反馈偏好记录: `{summary['runtime_feedback_preference_count']}`",
                f"- 运行反馈修订记录: `{summary['runtime_feedback_revision_count']}`",
                f"- 运行反馈监督混合记录: `{summary['runtime_feedback_supervised_mix_count']}`",
                f"- 运行反馈 instruction 混合记录: `{summary['runtime_feedback_instruction_mix_count']}`",
                f"- 运行反馈 chat 混合记录: `{summary['runtime_feedback_chat_mix_count']}`",
                f"- 偏好样本隔离待复核: `{summary['runtime_feedback_preference_skipped_result_quality_needs_review_count']}`",
                f"- 修订样本隔离待复核: `{summary['runtime_feedback_revision_skipped_result_quality_needs_review_count']}`",
                f"- 运行反馈隔离样本待复核: `{summary['runtime_feedback_skipped_result_quality_needs_review_count']}`",
                f"- 运行反馈隔离复核代码: `{format_plain_distribution(summary['runtime_feedback_skipped_result_quality_warning_code_distribution'])}`",
                f"- 运行反馈隔离复核信号: `{format_plain_distribution(summary['runtime_feedback_skipped_result_quality_warning_label_distribution'])}`",
                f"- 运行反馈隔离失败轨迹阶段: `{format_failure_stage_distribution(summary['runtime_feedback_skipped_result_quality_failed_trace_stage_distribution'])}`",
                f"- 运行反馈隔离失败轨迹记录: `{summary['runtime_feedback_skipped_result_quality_trace_failure_record_count']}`",
                f"- 运行反馈可信观测证据类型: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_trusted_observability_evidence_type_distribution'])}`",
                f"- 运行反馈可信观测缺失证据: `{format_trusted_observability_evidence_distribution(summary['runtime_feedback_trusted_observability_missing_evidence_distribution'])}`",
                f"- 运行反馈可信观测复核行动: `{format_trusted_observability_review_action_distribution(summary['runtime_feedback_trusted_observability_review_action_distribution'])}`",
                f"- 运行反馈可信观测语义证据: `{format_trusted_observability_semantic_evidence_distribution(summary['runtime_feedback_trusted_observability_semantic_evidence_count_distribution'])}`",
                f"- 运行反馈可信观测失败轨迹记录: `{summary['runtime_feedback_trusted_observability_trace_failure_record_count']}`",
                f"- 运行反馈可信观测准入: `{format_boolean_label(summary['runtime_feedback_trusted_observability_coverage_clear'])}`",
                f"- 运行反馈调优准入: `{format_boolean_label(summary['runtime_feedback_ready_for_tuning'])}`",
                f"- 运行反馈修订调优准入: `{format_boolean_label(summary['runtime_feedback_ready_for_revision_tuning'])}`",
                f"- 运行反馈监督混合调优准入: `{format_boolean_label(summary['runtime_feedback_ready_for_supervised_mix_tuning'])}`",
                "",
                "## 启动资产",
                "",
                f"- PowerShell: `{payload['launch_bundle'].get('launch_assets', {}).get('powershell', '-')}`",
                f"- Bash: `{payload['launch_bundle'].get('launch_assets', {}).get('bash', '-')}`",
                f"- Env: `{payload['launch_bundle'].get('launch_assets', {}).get('env', '-')}`",
                "",
            ]
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a single training readiness bundle summary for InsightSQL.")
    parser.add_argument("--preflight-report", required=True)
    parser.add_argument("--launch-bundle", required=True)
    parser.add_argument("--adapter-eval", required=True)
    parser.add_argument("--training-execution-report")
    parser.add_argument("--runtime-feedback-pack")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    payload = TrainingReadinessBundleBuilder().build(
        preflight_report_path=Path(args.preflight_report),
        launch_bundle_path=Path(args.launch_bundle),
        adapter_eval_path=Path(args.adapter_eval),
        training_execution_report_path=Path(args.training_execution_report) if args.training_execution_report else None,
        runtime_feedback_pack_path=Path(args.runtime_feedback_pack) if args.runtime_feedback_pack else None,
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
