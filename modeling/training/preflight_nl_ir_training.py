# ruff: noqa: E402,I001

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modeling.training.training_env import build_training_env_guidance
from modeling.training.training_env import run_command
from evaluation.reporting.display_labels import format_boolean_label

REQUIRED_MODULES = [
    "torch",
    "transformers",
    "datasets",
    "peft",
    "accelerate",
]

OPTIONAL_MODULES = [
    "bitsandbytes",
]


def _module_available(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def build_preflight_report(bundle_manifest: Path, variant: str, output_dir: Path) -> dict[str, Any]:
    bundle = json.loads(bundle_manifest.read_text(encoding="utf-8"))
    variant_config = bundle["variants"][variant]
    split_manifest_raw = variant_config["split_manifest"]
    split_manifest = (
        json.loads(Path(split_manifest_raw).read_text(encoding="utf-8"))
        if isinstance(split_manifest_raw, str)
        else split_manifest_raw
    )

    required_modules = {name: _module_available(name) for name in REQUIRED_MODULES}
    optional_modules = {name: _module_available(name) for name in OPTIONAL_MODULES}

    env_guidance = build_training_env_guidance()
    nvidia_ok = bool(env_guidance["gpu_probe"]["ok"])
    nvidia_output = str(env_guidance["gpu_probe"]["details"])
    uv_ok, uv_output = run_command(["uv", "--version"])

    if "splits" in split_manifest:
        train_count = int(split_manifest["splits"]["train"]["record_count"])
        valid_count = int(split_manifest["splits"]["valid"]["record_count"])
        test_count = int(split_manifest["splits"]["test"]["record_count"])
    else:
        train_count = int(split_manifest["counts"]["train"])
        valid_count = int(split_manifest["counts"]["valid"])
        test_count = int(split_manifest["counts"]["test"])

    warnings: list[str] = []
    if train_count < 20:
        warnings.append("训练样本仍然偏少，当前更适合作为链路验证而不是正式收敛实验。")
    if not all(required_modules.values()):
        warnings.append("训练依赖未安装完整，需先单独安装 torch，再安装 `backend[train-core]`。")
    if not nvidia_ok:
        warnings.append("未检测到可用 GPU 信息，正式训练可能只能 CPU 运行或环境未配置完成。")

    bundle_name = bundle_manifest.as_posix().lower()
    is_combined = "combined" in bundle_name

    recommended_commands = {
        "prepare": "make prepare-combined-nl-ir-training" if is_combined else "make prepare-nl-ir-training",
        "dry_run_pipeline": "make train-combined-nl-ir-pipeline-dry-run" if is_combined else "make train-nl-ir-pipeline-dry-run",
        "install_torch": env_guidance["install_commands"]["torch"],
        "install_backend_train_core": env_guidance["install_commands"]["backend_train_core"],
    }
    optional_install_commands = env_guidance["install_commands"].get("optional", [])
    if optional_install_commands:
        recommended_commands["install_optional_acceleration"] = optional_install_commands[0]
    run_hf_lora_command = [
        "python modeling/training/run_nl_ir_pipeline.py",
        f"--variant {variant}",
        f"--pipeline-output-dir {output_dir.as_posix()}",
    ]
    if is_combined:
        run_hf_lora_command.insert(1, "--bundle-manifest modeling/configs/generated/combined/bundle_manifest.json")
    recommended_commands["run_hf_lora"] = " ".join(run_hf_lora_command)
    if is_combined:
        recommended_commands["dry_run_training"] = "make train-combined-nl-ir-dry-run"
        recommended_commands["dry_run_hf"] = "make train-combined-nl-ir-hf-dry-run"
    else:
        recommended_commands["dry_run_training"] = "make train-nl-ir-dry-run"
        recommended_commands["dry_run_hf"] = "make train-nl-ir-hf-dry-run"

    return {
        "bundle_manifest_path": str(bundle_manifest),
        "variant": variant,
        "base_model": variant_config.get("base_model") or bundle.get("base_model"),
        "bundle_description": bundle.get("description", ""),
        "bundle_kind": "combined" if is_combined else "standard",
        "record_counts": {
            "train": train_count,
            "valid": valid_count,
            "test": test_count,
        },
        "required_modules": required_modules,
        "optional_modules": optional_modules,
        "gpu_probe": {
            "ok": nvidia_ok,
            "details": nvidia_output[:2000],
        },
        "uv_available": {
            "ok": uv_ok,
            "details": uv_output[:500],
        },
        "training_env_guidance": env_guidance,
        "disk_free_gb": round(shutil.disk_usage(ROOT).free / (1024**3), 2),
        "recommended_output_dir": str(output_dir),
        "recommended_commands": recommended_commands,
        "warnings": warnings,
        "ready_for_training": all(required_modules.values()) and nvidia_ok and train_count > 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run preflight checks for the first NL->IR LoRA/QLoRA experiment.")
    parser.add_argument(
        "--bundle-manifest",
        default=str(ROOT / "modeling" / "configs" / "generated" / "bundle_manifest.json"),
        help="Path to generated NL->IR bundle manifest.",
    )
    parser.add_argument(
        "--variant",
        default="chat",
        choices=["base", "instruction", "chat"],
        help="Training variant to inspect.",
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "nl-ir-training-preflight-latest.json"),
        help="Where to write the preflight JSON report.",
    )
    parser.add_argument(
        "--recommended-output-dir",
        default=str(ROOT / "modeling" / "training" / "runs" / "nl_ir_pipeline_real"),
        help="Recommended training output directory shown in the report.",
    )
    args = parser.parse_args()

    report = build_preflight_report(
        Path(args.bundle_manifest),
        args.variant,
        Path(args.recommended_output_dir),
    )

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    output_path.with_suffix(".md").write_text(
        "\n".join(
            [
                "# NL->IR Training Preflight",
                "",
                f"- Variant: `{report['variant']}`",
                f"- Base model: `{report['base_model']}`",
                f"- Ready for training: `{format_boolean_label(report['ready_for_training'])}`",
                f"- Train / Valid / Test: `{report['record_counts']['train']} / {report['record_counts']['valid']} / {report['record_counts']['test']}`",
                f"- Free disk: `{report['disk_free_gb']} GB`",
                "",
                "## Training Environment",
                f"- Platform: `{report['training_env_guidance']['platform']}`",
                f"- Torch install: `{report['training_env_guidance']['install_commands']['torch']}`",
                f"- Backend train-core install: `{report['training_env_guidance']['install_commands']['backend_train_core']}`",
                *[
                    f"- Optional acceleration: `{item}`"
                    for item in report["training_env_guidance"]["install_commands"].get("optional", [])
                ],
                *[f"- Note: {item}" for item in report["training_env_guidance"]["notes"]],
                "",
                "## Warnings",
                *([f"- {item}" for item in report["warnings"]] or ["- None"]),
                "",
                "## Recommended Commands",
                *[f"- `{label}`: `{command}`" for label, command in report["recommended_commands"].items()],
                "",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
