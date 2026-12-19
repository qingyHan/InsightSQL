"""训练执行报告构建测试。

覆盖 adapter 产物、checkpoint 状态、pipeline manifest 和交付摘要的执行确认契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from modeling.training.build_training_execution_report import TrainingExecutionReportBuilder


def test_training_execution_report_builds_summary(tmp_path: Path) -> None:
    adapter_dir = tmp_path / "adapter"
    checkpoint_dir = adapter_dir / "checkpoint-1"
    checkpoint_dir.mkdir(parents=True)
    for filename in [
        "adapter_config.json",
        "adapter_model.safetensors",
        "tokenizer_config.json",
        "tokenizer.json",
    ]:
        (adapter_dir / filename).write_text("{}", encoding="utf-8")
    (checkpoint_dir / "trainer_state.json").write_text(
        json.dumps(
            {
                "global_step": 1,
                "epoch": 0.5,
                "train_batch_size": 1,
                "total_flos": 12.0,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    hf_run_manifest = tmp_path / "hf_run_manifest.json"
    hf_run_manifest.write_text(
        json.dumps(
            {
                "adapter_output_dir": str(adapter_dir),
                "training_args": {"max_steps": 1},
                "training_environment": {"force_cpu": False, "quantization_mode": "none"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    adapter_handoff = tmp_path / "adapter_handoff.json"
    adapter_handoff.write_text(
        json.dumps({"served_model_id": "nl-ir-smoke-test"}, ensure_ascii=False),
        encoding="utf-8",
    )
    pipeline_manifest = tmp_path / "pipeline_manifest.json"
    pipeline_manifest.write_text(
        json.dumps(
            {
                "variant": "chat",
                "base_model": "test-model",
                "served_model_id": "nl-ir-smoke-test",
                "backend": "heuristic",
                "dry_run": False,
                "hf_status": "finished",
                "record_counts": {"train": 30, "valid": 3, "test": 5},
                "hf_run_manifest_path": str(hf_run_manifest),
                "adapter_handoff_path": str(adapter_handoff),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "training_execution_report.json"

    payload = TrainingExecutionReportBuilder().build(
        pipeline_manifest_path=pipeline_manifest,
        output_path=output,
        run_label="combined_smoke_dlcv",
    )

    assert payload["summary"]["execution_confirmed"] is True
    assert payload["summary"]["observed_global_step"] == 1
    assert payload["summary"]["adapter_artifacts_ready"] is True
    assert payload["summary"]["adapter_handoff_ready"] is True
    assert payload["summary"]["experiment_classification"] == "smoke_or_artifact_check"
    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert str(tmp_path) not in serialized_payload
    assert not Path(payload["paths"]["hf_run_manifest_path"]).is_absolute()
    assert not Path(payload["paths"]["adapter_handoff_path"]).is_absolute()
    assert not Path(payload["paths"]["adapter_output_dir"]).is_absolute()
    assert not Path(payload["paths"]["trainer_state_path"]).is_absolute()
    assert output.exists()
    assert output.with_suffix(".md").exists()
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 训练执行报告" in markdown
    assert "## 摘要" in markdown
    assert "- 运行标签: `combined_smoke_dlcv`" in markdown
    assert "- 执行已确认: `是`" in markdown
    assert "- 试运行: `否`" in markdown
    assert "- 训练运行状态: `已完成`" in markdown
    assert "- 训练变体: `chat`" in markdown
    assert "- 基座模型: `test-model`" in markdown
    assert "- 服务模型 ID: `nl-ir-smoke-test`" in markdown
    assert "- 训练后端: `heuristic`" in markdown
    assert "- 训练 / 验证 / 测试样本: `30 / 3 / 5`" in markdown
    assert "- 请求最大步数: `1`" in markdown
    assert "- 观测全局步数: `1`" in markdown
    assert "- 适配器产物齐全: `是`" in markdown
    assert "- 适配器交接就绪: `是`" in markdown
    assert "- 真实训练实验就绪: `否`" in markdown
    assert "- 实验分类: `冒烟/产物检查`" in markdown
    assert "## 说明" in markdown
    assert "已确认这是一轮非试运行的真实训练执行，且适配器与交接产物齐全。" in markdown
    assert "# Training Execution Report" not in markdown
    assert "## Summary" not in markdown
    assert "Run label" not in markdown
    assert "Execution confirmed" not in markdown
    assert "Dry run" not in markdown
    assert "HF status" not in markdown
    assert "Variant" not in markdown
    assert "Base model" not in markdown
    assert "Served model id" not in markdown
    assert "Backend" not in markdown
    assert "Train / Valid / Test" not in markdown
    assert "Requested max steps" not in markdown
    assert "Observed global step" not in markdown
    assert "Adapter artifacts ready" not in markdown
    assert "Adapter handoff ready" not in markdown
    assert "Real training experiment ready" not in markdown
    assert "Experiment classification" not in markdown
    assert "## Notes" not in markdown
    assert "smoke_or_artifact_check" not in markdown
    assert "dry-run" not in markdown
    assert "adapter" not in markdown
    assert "handoff" not in markdown


def test_training_execution_report_humanizes_missing_evidence_notes(tmp_path: Path) -> None:
    output = tmp_path / "missing_training_execution_report.json"

    payload = TrainingExecutionReportBuilder().build(
        pipeline_manifest_path=tmp_path / "missing_pipeline_manifest.json",
        output_path=output,
        run_label="missing_run",
    )

    assert payload["summary"]["execution_confirmed"] is False
    assert output.with_suffix(".md").exists()
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "未找到流水线清单，当前还没有可汇总的训练执行证据。" in markdown
    assert "训练运行状态当前为 未记录，尚未确认训练已完整结束。" in markdown
    assert "未找到 trainer_state.json，无法确认实际步数/轮次执行情况。" in markdown
    assert "适配器产物不完整，仍需确认配置、权重和分词器是否全部落盘。" in markdown
    assert "当前尚未达到真实训练实验门槛：需要非试运行、达到最小步数阈值，并产出适配器评测报告。" in markdown
    assert "pipeline manifest" not in markdown
    assert "HF 运行状态" not in markdown
    assert "step/epoch" not in markdown
    assert "adapter" not in markdown
    assert "tokenizer" not in markdown
    assert "dry-run" not in markdown


def test_training_execution_report_includes_failed_pipeline_reason(tmp_path: Path) -> None:
    hf_run_manifest = tmp_path / "hf_run_manifest.json"
    hf_run_manifest.write_text(
        json.dumps(
            {
                "adapter_output_dir": str(tmp_path / "adapter"),
                "training_args": {"max_steps": 20},
                "training_environment": {
                    "force_cpu": False,
                    "quantization_mode": "pending_runtime_probe",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    pipeline_manifest = tmp_path / "pipeline_manifest.json"
    pipeline_manifest.write_text(
        json.dumps(
            {
                "variant": "chat",
                "base_model": "test-model",
                "served_model_id": "nl-ir-smoke-test",
                "backend": "local_hybrid_api",
                "dry_run": False,
                "hf_status": "failed",
                "record_counts": {"train": 30, "valid": 3, "test": 5},
                "hf_run_manifest_path": str(hf_run_manifest),
                "failure": {
                    "stage": "hf_training",
                    "error_type": "RuntimeError",
                    "message": "缺少训练依赖。请先安装 train-core。",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "training_execution_report.json"

    payload = TrainingExecutionReportBuilder().build(
        pipeline_manifest_path=pipeline_manifest,
        output_path=output,
        run_label="combined_smoke_dlcv",
    )

    notes = payload["summary"]["notes"]
    assert "训练失败摘要：缺少训练依赖。请先安装 train-core。" in notes
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "训练失败摘要：缺少训练依赖。请先安装 train-core。" in markdown
