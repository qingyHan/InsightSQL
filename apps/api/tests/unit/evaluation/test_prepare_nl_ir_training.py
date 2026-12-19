"""NL-IR 训练配置生成测试。

覆盖 variant splits、训练配置和 generated config 产物契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.prepare_nl_ir_training import NLIRTrainingBundlePreparer
from evaluation.training.training_export import TrainingDatasetExporter


def test_prepare_nl_ir_training_generates_variant_splits_and_configs(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    export_dir = tmp_path / "exports"
    TrainingDatasetExporter().export(dataset_path, output_dir=export_dir)

    split_root = tmp_path / "splits"
    config_output_dir = tmp_path / "generated-configs"
    manifest = NLIRTrainingBundlePreparer().prepare(
        export_dir=export_dir,
        split_root=split_root,
        config_output_dir=config_output_dir,
    )

    assert set(manifest["variants"].keys()) == {"base", "instruction", "chat"}

    base_manifest_path = split_root / "base" / "manifest.json"
    instruction_manifest_path = split_root / "instruction" / "manifest.json"
    chat_manifest_path = split_root / "chat" / "manifest.json"
    assert base_manifest_path.exists()
    assert instruction_manifest_path.exists()
    assert chat_manifest_path.exists()

    generated_base_config = config_output_dir / "nl_ir_base_lora.yaml"
    generated_instruction_config = config_output_dir / "nl_ir_instruction_lora.yaml"
    generated_chat_config = config_output_dir / "nl_ir_chat_lora.yaml"
    assert generated_base_config.exists()
    assert generated_instruction_config.exists()
    assert generated_chat_config.exists()

    base_manifest = json.loads(base_manifest_path.read_text(encoding="utf-8"))
    assert base_manifest["counts"]["total"] > 0
    assert "format: json" in generated_base_config.read_text(encoding="utf-8")
    assert "format: instruction" in generated_instruction_config.read_text(encoding="utf-8")
    assert "format: chat" in generated_chat_config.read_text(encoding="utf-8")
    assert "messages_field: messages" in generated_chat_config.read_text(encoding="utf-8")
