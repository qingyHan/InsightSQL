from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.reporting.command_hints import api_python_module_command
from modeling.training.portable_paths import discover_portable_root, portable_path


class UnderstandingAdapterPackager:
    def package(
        self,
        *,
        training_plan_path: Path,
        hf_run_manifest_path: Path,
        served_model_id: str,
        output_dir: Path,
        dataset_path: Path | None = None,
    ) -> dict[str, Any]:
        training_plan = json.loads(training_plan_path.read_text(encoding="utf-8"))
        hf_manifest = json.loads(hf_run_manifest_path.read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)
        portable_root = discover_portable_root(training_plan_path, hf_run_manifest_path, output_dir, *( [dataset_path] if dataset_path is not None else [] ))

        adapter_dir = Path(hf_manifest["adapter_output_dir"])
        portable_dataset_path = portable_path(dataset_path, root=portable_root) if dataset_path is not None else None
        handoff = {
            "variant": training_plan["variant"],
            "base_model": training_plan["base_model"],
            "served_model_id": served_model_id,
            "adapter_output_dir": portable_path(adapter_dir, root=portable_root),
            "prepared_files": training_plan["prepared_files"],
            "record_counts": training_plan["record_counts"],
            "dataset_path": portable_dataset_path,
            "env_overrides": {
                "INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL": served_model_id,
            },
            "recommended_validation_commands": [
                "cd apps/api && uv run python scripts/check_local_llm.py --backend local_hybrid_api",
                "cd apps/api && uv run python scripts/probe_local_understanding.py --backend local_hybrid_api",
                api_python_module_command(
                    "evaluation.adapters.nl_ir_eval",
                    f"--dataset {portable_dataset_path if portable_dataset_path is not None else 'modeling/exports/nl_ir.jsonl'} "
                    "--backend local_hybrid_api --output modeling/reports/nl-ir-eval-posttrain.json",
                ),
            ],
        }
        (output_dir / "adapter_handoff.json").write_text(json.dumps(handoff, ensure_ascii=False, indent=2), encoding="utf-8")
        (output_dir / "insightsql_understanding.env").write_text(
            f"INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL={served_model_id}\n",
            encoding="utf-8",
        )
        (output_dir / "README.md").write_text(self._build_readme(handoff), encoding="utf-8")
        return handoff

    def _build_readme(self, handoff: dict[str, Any]) -> str:
        commands = "\n".join(f"- `{command}`" for command in handoff["recommended_validation_commands"])
        return (
            "# Understanding Adapter Handoff\n\n"
            "这个目录用于把第一版 NL -> IR 微调模型接回 InsightSQL 主链。\n\n"
            f"- Served model id: `{handoff['served_model_id']}`\n"
            f"- Base model: `{handoff['base_model']}`\n"
            f"- Variant: `{handoff['variant']}`\n"
            f"- Adapter output dir: `{handoff['adapter_output_dir']}`\n\n"
            f"- Dataset path: `{handoff.get('dataset_path') or 'modeling/exports/nl_ir.jsonl'}`\n\n"
            "接回主链时，至少要设置：\n\n"
            "```env\n"
            f"INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL={handoff['served_model_id']}\n"
            "```\n\n"
            "建议验证顺序：\n\n"
            f"{commands}\n"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Package a trained understanding adapter for InsightSQL handoff.")
    parser.add_argument(
        "--training-plan",
        default=str(Path(__file__).resolve().parent / "runs" / "nl_ir_chat_dry_run" / "training_plan.json"),
        help="Path to training_plan.json",
    )
    parser.add_argument(
        "--hf-run-manifest",
        default=str(Path(__file__).resolve().parent / "runs" / "nl_ir_chat_hf_run" / "hf_run_manifest.json"),
        help="Path to hf_run_manifest.json",
    )
    parser.add_argument("--served-model-id", required=True, help="Model id that your local serving layer exposes after loading the adapter.")
    parser.add_argument("--dataset", default=None, help="Optional dataset path used for post-train validation recommendations.")
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parent / "runs" / "nl_ir_adapter_handoff"),
        help="Output directory for handoff bundle.",
    )
    args = parser.parse_args()
    payload = UnderstandingAdapterPackager().package(
        training_plan_path=Path(args.training_plan),
        hf_run_manifest_path=Path(args.hf_run_manifest),
        served_model_id=args.served_model_id,
        output_dir=Path(args.output_dir),
        dataset_path=Path(args.dataset) if args.dataset else None,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
