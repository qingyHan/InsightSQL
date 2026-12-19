from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import (
    format_boolean_label,
    format_training_experiment_classification_label,
)
from modeling.training.portable_paths import discover_portable_root, portable_path

ROOT = Path(__file__).resolve().parents[2]

HF_STATUS_LABELS: dict[str, str] = {
    "finished": "已完成",
    "failed": "失败",
    "missing": "未记录",
    "not_started": "未开始",
    "running": "运行中",
    "unknown": "未知",
}


def _format_hf_status(status: Any) -> str:
    text = str(status or "").strip()
    if not text:
        return "未记录"
    return HF_STATUS_LABELS.get(text, text)


def _display_optional(value: Any) -> str:
    text = str(value or "").strip()
    return text if text and text != "None" else "未记录"


def _read_json(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _resolve_path(raw_path: str | None) -> Path | None:
    if not raw_path:
        return None
    path = Path(raw_path)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def _portable_value(value: Any, *, root: Path | None) -> Any:
    if isinstance(value, dict):
        return {key: _portable_value(item, root=root) for key, item in value.items()}
    if isinstance(value, list):
        return [_portable_value(item, root=root) for item in value]
    if isinstance(value, str):
        if not value:
            return value
        text = value
        for base in (root, ROOT):
            if base is None:
                continue
            base_text = base.resolve().as_posix()
            text = text.replace(f"{base_text}/", "")
        return text
    return value


def _checkpoint_step(path: Path) -> int:
    try:
        return int(path.parent.name.split("-", 1)[1])
    except (IndexError, ValueError):
        return -1


def _find_trainer_state(adapter_output_dir: Path | None, expected_step: int | None = None) -> Path | None:
    if adapter_output_dir is None:
        return None
    if expected_step and expected_step > 0:
        candidate = adapter_output_dir / f"checkpoint-{expected_step}" / "trainer_state.json"
        if candidate.exists():
            return candidate
    direct_candidate = adapter_output_dir / "trainer_state.json"
    if direct_candidate.exists():
        return direct_candidate
    checkpoint_candidates = sorted(
        adapter_output_dir.glob("checkpoint-*/trainer_state.json"),
        key=_checkpoint_step,
        reverse=True,
    )
    return checkpoint_candidates[0] if checkpoint_candidates else None


class TrainingExecutionReportBuilder:
    def build(
        self,
        *,
        pipeline_manifest_path: Path,
        output_path: Path | None = None,
        run_label: str | None = None,
        min_real_experiment_steps: int = 10,
    ) -> dict[str, Any]:
        pipeline_manifest = _read_json(pipeline_manifest_path)
        portable_root = discover_portable_root(
            pipeline_manifest_path,
            *( [output_path] if output_path is not None else [] ),
        )
        hf_run_manifest_path = _resolve_path(pipeline_manifest.get("hf_run_manifest_path"))
        adapter_handoff_path = _resolve_path(pipeline_manifest.get("adapter_handoff_path"))
        evaluation_report_path = _resolve_path(pipeline_manifest.get("evaluation_report_path"))

        hf_run_manifest = _read_json(hf_run_manifest_path)
        adapter_handoff = _read_json(adapter_handoff_path)
        evaluation_report = _read_json(evaluation_report_path)

        adapter_output_dir = _resolve_path(hf_run_manifest.get("adapter_output_dir"))
        trainer_state_path = _find_trainer_state(
            adapter_output_dir,
            expected_step=int(hf_run_manifest.get("training_args", {}).get("max_steps", 0) or 0),
        )
        trainer_state = _read_json(trainer_state_path)

        adapter_required_files = {
            "adapter_config": bool(adapter_output_dir and (adapter_output_dir / "adapter_config.json").exists()),
            "adapter_weights": bool(adapter_output_dir and (adapter_output_dir / "adapter_model.safetensors").exists()),
            "tokenizer_config": bool(adapter_output_dir and (adapter_output_dir / "tokenizer_config.json").exists()),
            "tokenizer": bool(adapter_output_dir and (adapter_output_dir / "tokenizer.json").exists()),
        }
        adapter_artifacts_ready = all(adapter_required_files.values())
        checkpoint_count = len(list(adapter_output_dir.glob("checkpoint-*"))) if adapter_output_dir else 0
        observed_global_step = int(trainer_state.get("global_step", 0) or 0)
        observed_epoch = float(trainer_state.get("epoch", 0.0) or 0.0)
        requested_max_steps = int(hf_run_manifest.get("training_args", {}).get("max_steps", 0) or 0)
        hf_status = str(pipeline_manifest.get("hf_status", "missing"))
        failure = pipeline_manifest.get("failure", {})
        if not isinstance(failure, dict):
            failure = {}
        failure_message = str(failure.get("message") or "").strip()
        dry_run = bool(pipeline_manifest.get("dry_run"))
        execution_confirmed = bool(
            pipeline_manifest
            and hf_run_manifest
            and hf_status == "finished"
            and not dry_run
            and observed_global_step > 0
            and adapter_artifacts_ready
            and adapter_handoff
        )
        real_training_experiment_ready = bool(
            execution_confirmed
            and observed_global_step >= min_real_experiment_steps
            and evaluation_report
        )
        experiment_classification = "real_training_experiment" if real_training_experiment_ready else "smoke_or_artifact_check"

        notes: list[str] = []
        if not pipeline_manifest:
            notes.append("未找到流水线清单，当前还没有可汇总的训练执行证据。")
        if dry_run:
            notes.append("当前训练运行仍是试运行，尚未形成真实训练执行证据。")
        if hf_status != "finished":
            notes.append(f"训练运行状态当前为 {_format_hf_status(hf_status)}，尚未确认训练已完整结束。")
        if failure_message:
            notes.append(f"训练失败摘要：{failure_message}")
        if not trainer_state:
            notes.append("未找到 trainer_state.json，无法确认实际步数/轮次执行情况。")
        if not adapter_artifacts_ready:
            notes.append("适配器产物不完整，仍需确认配置、权重和分词器是否全部落盘。")
        if adapter_handoff_path is not None and not adapter_handoff:
            notes.append("适配器交接产物缺失或为空，训练结果尚未形成主链回接交付。")
        if execution_confirmed:
            notes.append("已确认这是一轮非试运行的真实训练执行，且适配器与交接产物齐全。")
        if not real_training_experiment_ready:
            notes.append(
                "当前尚未达到真实训练实验门槛：需要非试运行、达到最小步数阈值，并产出适配器评测报告。"
            )

        summary = {
            "run_label": run_label or pipeline_manifest_path.parent.name,
            "execution_confirmed": execution_confirmed,
            "pipeline_manifest_available": bool(pipeline_manifest),
            "dry_run": dry_run,
            "hf_status": hf_status,
            "failure_stage": failure.get("stage"),
            "failure_error_type": failure.get("error_type"),
            "failure_message": failure_message,
            "variant": pipeline_manifest.get("variant", hf_run_manifest.get("variant", "unknown")),
            "base_model": pipeline_manifest.get("base_model", hf_run_manifest.get("base_model", "unknown")),
            "served_model_id": pipeline_manifest.get("served_model_id", adapter_handoff.get("served_model_id")),
            "backend": pipeline_manifest.get("backend", "unknown"),
            "train_count": int(pipeline_manifest.get("record_counts", {}).get("train", 0) or 0),
            "valid_count": int(pipeline_manifest.get("record_counts", {}).get("valid", 0) or 0),
            "test_count": int(pipeline_manifest.get("record_counts", {}).get("test", 0) or 0),
            "requested_max_steps": requested_max_steps,
            "observed_global_step": observed_global_step,
            "observed_epoch": observed_epoch,
            "train_batch_size": int(trainer_state.get("train_batch_size", 0) or 0),
            "total_flos": float(trainer_state.get("total_flos", 0.0) or 0.0),
            "adapter_artifacts_ready": adapter_artifacts_ready,
            "adapter_checkpoint_count": checkpoint_count,
            "adapter_handoff_ready": bool(adapter_handoff),
            "evaluation_report_available": bool(evaluation_report),
            "min_real_experiment_steps": min_real_experiment_steps,
            "real_training_experiment_ready": real_training_experiment_ready,
            "experiment_classification": experiment_classification,
            "force_cpu": bool(hf_run_manifest.get("training_environment", {}).get("force_cpu")),
            "quantization_mode": hf_run_manifest.get("training_environment", {}).get("quantization_mode", "unknown"),
            "notes": notes,
        }

        payload = {
            "summary": summary,
            "paths": {
                "pipeline_manifest_path": portable_path(pipeline_manifest_path, root=portable_root),
                "hf_run_manifest_path": portable_path(hf_run_manifest_path, root=portable_root),
                "adapter_handoff_path": portable_path(adapter_handoff_path, root=portable_root),
                "evaluation_report_path": portable_path(evaluation_report_path, root=portable_root),
                "adapter_output_dir": portable_path(adapter_output_dir, root=portable_root),
                "trainer_state_path": portable_path(trainer_state_path, root=portable_root),
            },
            "adapter_artifacts": adapter_required_files,
            "pipeline_manifest": _portable_value(pipeline_manifest, root=portable_root),
            "hf_run_manifest": _portable_value(hf_run_manifest, root=portable_root),
            "adapter_handoff": _portable_value(adapter_handoff, root=portable_root),
            "trainer_state": trainer_state,
            "evaluation_report": _portable_value(evaluation_report, root=portable_root),
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            output_path.with_suffix(".md").write_text(self._render_markdown(payload), encoding="utf-8")
        return payload

    def _render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        notes = summary.get("notes", [])
        return "\n".join(
            [
                "# 训练执行报告",
                "",
                "## 摘要",
                "",
                f"- 运行标签: `{summary['run_label']}`",
                f"- 执行已确认: `{format_boolean_label(summary['execution_confirmed'])}`",
                f"- 试运行: `{format_boolean_label(summary['dry_run'])}`",
                f"- 训练运行状态: `{_format_hf_status(summary['hf_status'])}`",
                f"- 训练变体: `{_display_optional(summary['variant'])}`",
                f"- 基座模型: `{_display_optional(summary['base_model'])}`",
                f"- 服务模型 ID: `{_display_optional(summary['served_model_id'])}`",
                f"- 训练后端: `{_display_optional(summary['backend'])}`",
                f"- 训练 / 验证 / 测试样本: `{summary['train_count']} / {summary['valid_count']} / {summary['test_count']}`",
                f"- 请求最大步数: `{summary['requested_max_steps']}`",
                f"- 观测全局步数: `{summary['observed_global_step']}`",
                f"- 观测轮次: `{summary['observed_epoch']}`",
                f"- 适配器产物齐全: `{format_boolean_label(summary['adapter_artifacts_ready'])}`",
                f"- 适配器交接就绪: `{format_boolean_label(summary['adapter_handoff_ready'])}`",
                f"- 评测报告可用: `{format_boolean_label(summary['evaluation_report_available'])}`",
                f"- 真实训练实验就绪: `{format_boolean_label(summary['real_training_experiment_ready'])}`",
                f"- 实验分类: `{format_training_experiment_classification_label(summary['experiment_classification'])}`",
                f"- 真实实验最小步数: `{summary['min_real_experiment_steps']}`",
                f"- 强制 CPU: `{format_boolean_label(summary['force_cpu'])}`",
                f"- 量化模式: `{_display_optional(summary['quantization_mode'])}`",
                "",
                "## 说明",
                "",
                *[f"- {note}" for note in notes],
                "",
            ]
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a concise training execution report from a pipeline run.")
    parser.add_argument("--pipeline-manifest", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--run-label", default=None)
    parser.add_argument("--min-real-experiment-steps", type=int, default=10)
    args = parser.parse_args()

    payload = TrainingExecutionReportBuilder().build(
        pipeline_manifest_path=Path(args.pipeline_manifest),
        output_path=Path(args.output),
        run_label=args.run_label,
        min_real_experiment_steps=args.min_real_experiment_steps,
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
