# ruff: noqa: E402,I001

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
API_DIR = ROOT / "apps" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from evaluation.adapters.evaluate_understanding_adapter import UnderstandingAdapterEvaluationRunner
from evaluation.training.nl_ir_training_prep import NLIRTrainingPreparer
from evaluation.training.prepare_nl_ir_training import NLIRTrainingBundlePreparer
from modeling.training.package_understanding_adapter import UnderstandingAdapterPackager
from modeling.training.portable_paths import discover_portable_root, portable_path
from modeling.training.run_hf_lora import HFLoraRunner


class NLIRTrainingPipeline:
    def __init__(self) -> None:
        self.bundle_preparer = NLIRTrainingBundlePreparer()
        self.plan_builder = NLIRTrainingPreparer()
        self.hf_runner = HFLoraRunner()
        self.packager = UnderstandingAdapterPackager()
        self.adapter_evaluator = UnderstandingAdapterEvaluationRunner()

    def run(
        self,
        *,
        export_dir: Path,
        split_root: Path,
        config_output_dir: Path,
        pipeline_output_dir: Path,
        variant: str,
        base_model: str,
        served_model_id: str,
        backend: str,
        dry_run: bool,
        max_steps: int | None,
        max_seq_length: int | None = None,
        micro_batch_size: int | None = None,
        gradient_accumulation_steps: int | None = None,
        force_cpu: bool = False,
        eval_limit: int | None = None,
        skip_eval: bool = False,
        bundle_manifest_path: Path | None = None,
    ) -> dict[str, Any]:
        pipeline_output_dir.mkdir(parents=True, exist_ok=True)

        if bundle_manifest_path is None:
            bundle_manifest = self.bundle_preparer.prepare(
                export_dir=export_dir,
                split_root=split_root,
                config_output_dir=config_output_dir,
                base_model=base_model,
            )
            bundle_manifest_path = config_output_dir / "bundle_manifest.json"
        else:
            bundle_manifest_path = self._resolve_input_path(bundle_manifest_path)
            bundle_manifest = json.loads(bundle_manifest_path.read_text(encoding="utf-8"))
        evaluation_dataset_path = self._resolve_evaluation_dataset_path(
            export_dir=export_dir,
            bundle_manifest_path=bundle_manifest_path,
            bundle_manifest=bundle_manifest,
        )
        portable_root = discover_portable_root(
            bundle_manifest_path,
            export_dir,
            split_root,
            config_output_dir,
            pipeline_output_dir,
            evaluation_dataset_path,
        )
        variant_manifest = bundle_manifest["variants"][variant]
        training_plan = self.plan_builder.prepare_from_bundle_manifest(
            bundle_manifest_path=bundle_manifest_path,
            variant=variant,
            output_dir=pipeline_output_dir / "training-plan",
            served_model_id=served_model_id,
            base_model_override=base_model,
        )
        try:
            hf_result = self.hf_runner.run(
                pipeline_output_dir / "training-plan" / "training_plan.json",
                output_dir=pipeline_output_dir / "hf-run",
                max_steps=max_steps,
                max_seq_length=max_seq_length,
                micro_batch_size=micro_batch_size,
                gradient_accumulation_steps=gradient_accumulation_steps,
                force_cpu=force_cpu,
                dry_run=dry_run,
            )
        except Exception as exc:
            self._write_pipeline_manifest(
                pipeline_output_dir=pipeline_output_dir,
                payload={
                    "variant": variant,
                    "base_model": base_model,
                    "served_model_id": served_model_id,
                    "backend": backend,
                    "dry_run": dry_run,
                    "bundle_manifest_path": portable_path(bundle_manifest_path, root=portable_root),
                    "variant_config_path": portable_path(variant_manifest["config_path"], root=portable_root),
                    "training_plan_path": portable_path(pipeline_output_dir / "training-plan" / "training_plan.json", root=portable_root),
                    "hf_run_manifest_path": portable_path(pipeline_output_dir / "hf-run" / "hf_run_manifest.json", root=portable_root),
                    "adapter_handoff_path": portable_path(pipeline_output_dir / "adapter-handoff" / "adapter_handoff.json", root=portable_root),
                    "evaluation_report_path": None,
                    "record_counts": training_plan["record_counts"],
                    "hf_status": "failed",
                    "evaluation_summary": None,
                    "failure": {
                        "stage": "hf_training",
                        "error_type": type(exc).__name__,
                        "message": str(exc),
                    },
                },
            )
            raise
        self.packager.package(
            training_plan_path=pipeline_output_dir / "training-plan" / "training_plan.json",
            hf_run_manifest_path=pipeline_output_dir / "hf-run" / "hf_run_manifest.json",
            served_model_id=served_model_id,
            output_dir=pipeline_output_dir / "adapter-handoff",
            dataset_path=evaluation_dataset_path,
        )

        evaluation_report = None
        if not skip_eval:
            evaluation_output = pipeline_output_dir / "reports" / "understanding-adapter-eval.json"
            evaluation_report = self.adapter_evaluator.run(
                handoff_path=pipeline_output_dir / "adapter-handoff" / "adapter_handoff.json",
                dataset_path=evaluation_dataset_path,
                backend=backend,
                output_path=evaluation_output,
                limit=eval_limit,
            )

        payload = {
            "variant": variant,
            "base_model": base_model,
            "served_model_id": served_model_id,
            "backend": backend,
            "dry_run": dry_run,
            "bundle_manifest_path": portable_path(bundle_manifest_path, root=portable_root),
            "variant_config_path": portable_path(variant_manifest["config_path"], root=portable_root),
            "training_plan_path": portable_path(pipeline_output_dir / "training-plan" / "training_plan.json", root=portable_root),
            "hf_run_manifest_path": portable_path(pipeline_output_dir / "hf-run" / "hf_run_manifest.json", root=portable_root),
            "adapter_handoff_path": portable_path(pipeline_output_dir / "adapter-handoff" / "adapter_handoff.json", root=portable_root),
            "evaluation_report_path": (
                portable_path(pipeline_output_dir / "reports" / "understanding-adapter-eval.json", root=portable_root)
                if evaluation_report is not None
                else None
            ),
            "record_counts": training_plan["record_counts"],
            "hf_status": hf_result["status"],
            "evaluation_summary": evaluation_report["summary"] if evaluation_report is not None else None,
        }
        self._write_pipeline_manifest(
            pipeline_output_dir=pipeline_output_dir,
            payload=payload,
        )
        return payload

    def _write_pipeline_manifest(
        self,
        *,
        pipeline_output_dir: Path,
        payload: dict[str, Any],
    ) -> None:
        (pipeline_output_dir / "pipeline_manifest.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _resolve_evaluation_dataset_path(
        self,
        *,
        export_dir: Path,
        bundle_manifest_path: Path,
        bundle_manifest: dict[str, Any],
    ) -> Path:
        bundle_export_dir = bundle_manifest.get("export_dir")
        if not bundle_export_dir:
            return export_dir / "nl_ir.jsonl"
        resolved_export_dir = self._resolve_bundle_path(bundle_manifest_path.parent, str(bundle_export_dir))
        return resolved_export_dir / "nl_ir.jsonl"

    def _resolve_bundle_path(self, manifest_dir: Path, raw_path: str) -> Path:
        candidate = Path(raw_path)
        if candidate.is_absolute():
            return candidate
        repo_relative = (ROOT / candidate).resolve()
        if repo_relative.exists():
            return repo_relative
        manifest_relative = (manifest_dir / candidate).resolve()
        if manifest_relative.exists():
            return manifest_relative
        return repo_relative

    def _resolve_input_path(self, raw_path: Path) -> Path:
        if raw_path.is_absolute():
            return raw_path
        cwd_relative = raw_path.resolve()
        if cwd_relative.exists():
            return cwd_relative
        repo_relative = (ROOT / raw_path).resolve()
        if repo_relative.exists():
            return repo_relative
        return cwd_relative


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the end-to-end NL->IR training pipeline.")
    parser.add_argument(
        "--export-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports"),
    )
    parser.add_argument(
        "--split-root",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "splits" / "nl_ir_bundle"),
    )
    parser.add_argument(
        "--config-output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "configs" / "generated"),
    )
    parser.add_argument(
        "--pipeline-output-dir",
        default=str(Path(__file__).resolve().parent / "runs" / "nl_ir_pipeline"),
    )
    parser.add_argument("--variant", default="chat", choices=["base", "instruction", "chat"])
    parser.add_argument("--base-model", default="XGenerationLab/XiYanSQL-QwenCoder-7B-2504")
    parser.add_argument("--served-model-id", default="nl-ir-qwen-7b-lora-current")
    parser.add_argument("--backend", default="local_hybrid_api")
    parser.add_argument("--max-steps", type=int, default=20)
    parser.add_argument("--max-seq-length", type=int, default=None)
    parser.add_argument("--micro-batch-size", type=int, default=None)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=None)
    parser.add_argument("--force-cpu", action="store_true")
    parser.add_argument("--eval-limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-eval", action="store_true")
    parser.add_argument("--bundle-manifest", default=None)
    args = parser.parse_args()

    payload = NLIRTrainingPipeline().run(
        export_dir=Path(args.export_dir),
        split_root=Path(args.split_root),
        config_output_dir=Path(args.config_output_dir),
        pipeline_output_dir=Path(args.pipeline_output_dir),
        variant=args.variant,
        base_model=args.base_model,
        served_model_id=args.served_model_id,
        backend=args.backend,
        dry_run=args.dry_run,
        max_steps=args.max_steps,
        max_seq_length=args.max_seq_length,
        micro_batch_size=args.micro_batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        force_cpu=args.force_cpu,
        eval_limit=args.eval_limit,
        skip_eval=args.skip_eval,
        bundle_manifest_path=Path(args.bundle_manifest) if args.bundle_manifest else None,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
