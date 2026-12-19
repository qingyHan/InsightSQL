"""NL-IR 训练预检报告测试。

覆盖 split manifest、bundle 类型识别、依赖建议、GPU/环境提示和训练准入报告契约。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modeling.training.preflight_nl_ir_training import (  # noqa: E402
    build_preflight_report,
)


def test_training_preflight_builds_report(tmp_path: Path) -> None:
    split_manifest = {
        "splits": {
            "train": {"record_count": 7},
            "valid": {"record_count": 1},
            "test": {"record_count": 1},
        }
    }
    split_manifest_path = tmp_path / "split_manifest.json"
    split_manifest_path.write_text(json.dumps(split_manifest), encoding="utf-8")

    bundle_manifest = {
        "variants": {
            "chat": {
                "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "split_manifest": str(split_manifest_path),
            }
        }
    }
    bundle_manifest_path = tmp_path / "bundle_manifest.json"
    bundle_manifest_path.write_text(json.dumps(bundle_manifest), encoding="utf-8")

    report = build_preflight_report(
        bundle_manifest_path,
        "chat",
        tmp_path / "training-run",
    )

    assert report["variant"] == "chat"
    assert report["record_counts"]["train"] == 7
    assert report["bundle_description"] == ""
    assert report["bundle_kind"] == "standard"
    assert "run_hf_lora" in report["recommended_commands"]
    assert "install_torch" in report["recommended_commands"]
    assert "install_backend_train_core" in report["recommended_commands"]
    assert "training_env_guidance" in report
    assert isinstance(report["warnings"], list)


def test_training_preflight_detects_combined_bundle(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "modeling" / "configs" / "generated" / "combined"
    split_manifest_path = tmp_path / "split_manifest.json"
    split_manifest_path.write_text(
        json.dumps(
            {
                "counts": {
                    "train": 12,
                    "valid": 2,
                    "test": 2,
                }
            }
        ),
        encoding="utf-8",
    )
    bundle_dir.mkdir(parents=True)
    bundle_manifest_path = bundle_dir / "bundle_manifest.json"
    bundle_manifest_path.write_text(
        json.dumps(
            {
                "description": "combined training bundle",
                "variants": {
                    "chat": {
                        "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                        "split_manifest": str(split_manifest_path),
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    report = build_preflight_report(bundle_manifest_path, "chat", tmp_path / "training-run")
    assert report["bundle_kind"] == "combined"
    assert report["recommended_commands"]["prepare"] == "make prepare-combined-nl-ir-training"
    assert report["recommended_commands"]["dry_run_training"] == "make train-combined-nl-ir-dry-run"
