from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.reporting.display_labels import format_boolean_label


class TrainingLaunchBundlePackager:
    def package(
        self,
        *,
        preflight_report_path: Path,
        hf_run_manifest_path: Path,
        adapter_handoff_path: Path,
        output_dir: Path,
    ) -> dict[str, Any]:
        preflight = json.loads(preflight_report_path.read_text(encoding="utf-8"))
        hf_manifest = json.loads(hf_run_manifest_path.read_text(encoding="utf-8"))
        handoff = json.loads(adapter_handoff_path.read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)

        bundle = {
            "bundle_kind": preflight.get("bundle_kind", "standard"),
            "variant": preflight.get("variant"),
            "base_model": preflight.get("base_model"),
            "ready_for_training": bool(preflight.get("ready_for_training")),
            "record_counts": dict(preflight.get("record_counts", {})),
            "preflight_report_path": str(preflight_report_path),
            "hf_run_manifest_path": str(hf_run_manifest_path),
            "adapter_handoff_path": str(adapter_handoff_path),
            "launch_assets": dict(hf_manifest.get("launch_assets", {})),
            "served_model_id": handoff.get("served_model_id"),
            "dataset_path": handoff.get("dataset_path"),
            "recommended_commands": {
                "powershell_launch": hf_manifest.get("launch_assets", {}).get("powershell"),
                "bash_launch": hf_manifest.get("launch_assets", {}).get("bash"),
                "local_verify": "powershell -ExecutionPolicy Bypass -File scripts/verify_local_llm.ps1",
                "adapter_eval": handoff.get("recommended_validation_commands", [None, None, None])[-1],
            },
            "warnings": list(preflight.get("warnings", [])),
        }
        (output_dir / "launch_bundle.json").write_text(
            json.dumps(bundle, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "README.md").write_text(self._build_readme(bundle), encoding="utf-8")
        return bundle

    def _build_readme(self, bundle: dict[str, Any]) -> str:
        warnings = "\n".join(f"- {item}" for item in bundle["warnings"]) or "- None"
        commands = bundle["recommended_commands"]
        return (
            "# Training Launch Bundle\n\n"
            "这个目录用于把训练前预检、HF dry-run 运行清单和 adapter handoff 收束成一个统一交付包。\n\n"
            f"- Bundle kind: `{bundle['bundle_kind']}`\n"
            f"- Variant: `{bundle['variant']}`\n"
            f"- Base model: `{bundle['base_model']}`\n"
            f"- Ready for training: `{format_boolean_label(bundle['ready_for_training'])}`\n"
            f"- Served model id: `{bundle['served_model_id']}`\n"
            f"- Dataset path: `{bundle.get('dataset_path') or '-'}`\n\n"
            "## Record Counts\n\n"
            f"- Train: `{bundle['record_counts'].get('train', 0)}`\n"
            f"- Valid: `{bundle['record_counts'].get('valid', 0)}`\n"
            f"- Test: `{bundle['record_counts'].get('test', 0)}`\n\n"
            "## Launch Assets\n\n"
            f"- PowerShell: `{bundle['launch_assets'].get('powershell', '-')}`\n"
            f"- Bash: `{bundle['launch_assets'].get('bash', '-')}`\n"
            f"- Env: `{bundle['launch_assets'].get('env', '-')}`\n\n"
            "## Recommended Commands\n\n"
            f"- `{commands.get('powershell_launch')}`\n"
            f"- `{commands.get('bash_launch')}`\n"
            f"- `{commands.get('local_verify')}`\n"
            f"- `{commands.get('adapter_eval')}`\n\n"
            "## Warnings\n\n"
            f"{warnings}\n"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Package a unified training launch bundle for InsightSQL.")
    parser.add_argument("--preflight-report", required=True, help="Path to preflight JSON report.")
    parser.add_argument("--hf-run-manifest", required=True, help="Path to hf_run_manifest.json.")
    parser.add_argument("--adapter-handoff", required=True, help="Path to adapter_handoff.json.")
    parser.add_argument("--output-dir", required=True, help="Output directory for bundled launch assets.")
    args = parser.parse_args()

    payload = TrainingLaunchBundlePackager().package(
        preflight_report_path=Path(args.preflight_report),
        hf_run_manifest_path=Path(args.hf_run_manifest),
        adapter_handoff_path=Path(args.adapter_handoff),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
