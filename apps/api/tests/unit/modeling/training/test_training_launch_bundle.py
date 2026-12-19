"""训练启动交付包测试。

覆盖 preflight、HF 启动资产、adapter handoff 和 README/manifest 打包契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from modeling.training.package_training_launch_bundle import TrainingLaunchBundlePackager


def test_package_training_launch_bundle_creates_bundle(tmp_path: Path) -> None:
    preflight_path = tmp_path / "preflight.json"
    preflight_path.write_text(
        json.dumps(
            {
                "bundle_kind": "combined",
                "variant": "chat",
                "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "ready_for_training": False,
                "record_counts": {"train": 14, "valid": 1, "test": 3},
                "warnings": ["deps missing"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    hf_manifest_path = tmp_path / "hf_run_manifest.json"
    hf_manifest_path.write_text(
        json.dumps(
            {
                "launch_assets": {
                    "powershell": "runs/launch_train.ps1",
                    "bash": "runs/launch_train.sh",
                    "env": "runs/training.env",
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    adapter_handoff_path = tmp_path / "adapter_handoff.json"
    adapter_handoff_path.write_text(
        json.dumps(
            {
                "served_model_id": "nl-ir-qwen-7b-lora-combined-current",
                "dataset_path": "modeling/exports/combined/nl_ir.jsonl",
                "recommended_validation_commands": ["a", "b", "c"],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "bundle"
    payload = TrainingLaunchBundlePackager().package(
        preflight_report_path=preflight_path,
        hf_run_manifest_path=hf_manifest_path,
        adapter_handoff_path=adapter_handoff_path,
        output_dir=output_dir,
    )

    assert payload["bundle_kind"] == "combined"
    assert payload["served_model_id"] == "nl-ir-qwen-7b-lora-combined-current"
    assert (output_dir / "launch_bundle.json").exists()
    assert (output_dir / "README.md").exists()
