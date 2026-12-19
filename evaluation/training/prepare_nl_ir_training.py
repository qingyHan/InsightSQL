from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.training.split_training_data import TrainingDataSplitter


class NLIRTrainingBundlePreparer:
    def __init__(self) -> None:
        self.splitter = TrainingDataSplitter()

    def prepare(
        self,
        *,
        export_dir: Path,
        split_root: Path,
        config_output_dir: Path,
        base_model: str = "Qwen/Qwen2.5-Coder-7B-Instruct",
        train_ratio: float = 0.8,
        valid_ratio: float = 0.1,
        seed: int = 42,
    ) -> dict[str, Any]:
        dataset_specs = {
            "base": {
                "filename": "nl_ir.jsonl",
                "task": "nl_to_ir",
                "format": "json",
                "fields": {
                    "input_field": "question",
                    "target_field": "target_ir",
                },
            },
            "instruction": {
                "filename": "nl_ir_instruction.jsonl",
                "task": "nl_to_ir_instruction",
                "format": "instruction",
                "fields": {
                    "instruction_field": "instruction",
                    "input_field": "input",
                    "target_field": "output",
                },
            },
            "chat": {
                "filename": "nl_ir_chat.jsonl",
                "task": "nl_to_ir_chat",
                "format": "chat",
                "fields": {
                    "messages_field": "messages",
                },
            },
        }

        split_root.mkdir(parents=True, exist_ok=True)
        config_output_dir.mkdir(parents=True, exist_ok=True)

        split_manifests: dict[str, Any] = {}
        generated_configs: dict[str, str] = {}
        for variant, spec in dataset_specs.items():
            dataset_path = export_dir / spec["filename"]
            variant_split_dir = split_root / variant
            split_manifests[variant] = self.splitter.split_jsonl(
                dataset_path,
                output_dir=variant_split_dir,
                train_ratio=train_ratio,
                valid_ratio=valid_ratio,
                seed=seed,
            )
            config_path = config_output_dir / f"nl_ir_{variant}_lora.yaml"
            config_path.write_text(
                self._build_config_yaml(
                    task=spec["task"],
                    dataset_format=spec["format"],
                    split_manifest=split_manifests[variant],
                    base_model=base_model,
                    fields=spec["fields"],
                ),
                encoding="utf-8",
            )
            generated_configs[variant] = str(config_path)

        manifest = {
            "export_dir": str(export_dir),
            "split_root": str(split_root),
            "config_output_dir": str(config_output_dir),
            "base_model": base_model,
            "seed": seed,
            "variants": {
                variant: {
                    "split_manifest": split_manifests[variant],
                    "config_path": generated_configs[variant],
                }
                for variant in dataset_specs
            },
        }
        (config_output_dir / "bundle_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return manifest

    def _build_config_yaml(
        self,
        *,
        task: str,
        dataset_format: str,
        split_manifest: dict[str, Any],
        base_model: str,
        fields: dict[str, str],
    ) -> str:
        dataset_lines = [
            f"  train_file: {split_manifest['files']['train']}",
            f"  valid_file: {split_manifest['files']['valid']}",
            f"  test_file: {split_manifest['files']['test']}",
            f"  format: {dataset_format}",
        ]
        for key, value in fields.items():
            dataset_lines.append(f"  {key}: {value}")

        return "\n".join(
            [
                f"task: {task}",
                f"base_model: {base_model}",
                "adapter_type: qlora",
                "dataset:",
                *dataset_lines,
                "training:",
                "  epochs: 3",
                "  micro_batch_size: 1",
                "  gradient_accumulation_steps: 16",
                "  learning_rate: 2.0e-4",
                "  max_seq_length: 4096",
                "  lora_r: 16",
                "  lora_alpha: 32",
                "  lora_dropout: 0.05",
                "evaluation:",
                "  offline_eval_report: modeling/reports/nl-ir-eval-latest.json",
                "  compare_report: modeling/reports/nl-ir-compare-latest.json",
                "",
            ]
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare train/valid/test splits and training configs for NL->IR datasets."
    )
    parser.add_argument(
        "--export-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports"),
        help="Directory containing nl_ir*.jsonl exports.",
    )
    parser.add_argument(
        "--split-root",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "splits" / "nl_ir_bundle"),
        help="Root directory for train/valid/test splits.",
    )
    parser.add_argument(
        "--config-output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "configs" / "generated"),
        help="Directory for generated training configs.",
    )
    parser.add_argument("--base-model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    parser.add_argument("--train-ratio", type=float, default=0.8)
    parser.add_argument("--valid-ratio", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest = NLIRTrainingBundlePreparer().prepare(
        export_dir=Path(args.export_dir),
        split_root=Path(args.split_root),
        config_output_dir=Path(args.config_output_dir),
        base_model=args.base_model,
        train_ratio=args.train_ratio,
        valid_ratio=args.valid_ratio,
        seed=args.seed,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
