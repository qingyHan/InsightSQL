"""Hugging Face LoRA 训练运行器测试。

覆盖 dry-run 训练参数、prepared split 引用、环境探测占位和启动资产 manifest 契约。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]

import sys  # noqa: E402  needs ROOT path setup above

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modeling.training.run_hf_lora import HFLoraRunner  # noqa: E402


def test_hf_lora_runner_generates_run_manifest_in_dry_run(tmp_path: Path) -> None:
    training_plan = {
        "variant": "chat",
        "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "prepared_files": {
            "train": str(tmp_path / "train.prepared.jsonl"),
            "valid": str(tmp_path / "valid.prepared.jsonl"),
            "test": str(tmp_path / "test.prepared.jsonl"),
        },
        "record_counts": {
            "train": 7,
            "valid": 1,
            "test": 1,
        },
    }
    for split_name in ("train", "valid", "test"):
        Path(training_plan["prepared_files"][split_name]).write_text(
            json.dumps({"id": f"{split_name}-1", "format": "chat", "messages": []}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    training_plan_path = tmp_path / "training_plan.json"
    training_plan_path.write_text(json.dumps(training_plan, ensure_ascii=False, indent=2), encoding="utf-8")
    output_dir = tmp_path / "hf-run"

    payload = HFLoraRunner().run(
        training_plan_path,
        output_dir=output_dir,
        max_steps=5,
        max_seq_length=512,
        micro_batch_size=2,
        gradient_accumulation_steps=4,
        force_cpu=True,
        dry_run=True,
    )

    assert payload["status"] == "dry_run_ready"
    manifest_path = output_dir / "hf_run_manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["training_args"]["max_steps"] == 5
    assert manifest["training_args"]["max_seq_length"] == 512
    assert manifest["training_args"]["micro_batch_size"] == 2
    assert manifest["training_args"]["gradient_accumulation_steps"] == 4
    assert manifest["prepared_files"]["train"].endswith("train.prepared.jsonl")
    assert manifest["training_environment"]["quantization_mode"] == "pending_runtime_probe"
    assert manifest["training_environment"]["force_cpu"] is True
    assert Path(manifest["launch_assets"]["powershell"]).exists()
    assert Path(manifest["launch_assets"]["bash"]).exists()
    assert Path(manifest["launch_assets"]["env"]).exists()
