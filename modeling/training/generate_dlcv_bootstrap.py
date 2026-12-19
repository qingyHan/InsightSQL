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

from modeling.training.training_env import build_training_env_guidance, load_optional_dependencies
from modeling.training.portable_paths import discover_portable_root, portable_path

BACKEND_PYPROJECT = ROOT / "apps" / "api" / "pyproject.toml"


class DLCVBootstrapGenerator:
    def generate(self, *, pyproject_path: Path, output_dir: Path, conda_env_name: str = "dlcv") -> dict[str, Any]:
        optional = load_optional_dependencies(pyproject_path)
        train_dependencies = list(optional.get("train", []))
        env_guidance = build_training_env_guidance(pyproject_path)

        output_dir.mkdir(parents=True, exist_ok=True)
        ps1_path = output_dir / "bootstrap_dlcv_train.ps1"
        sh_path = output_dir / "bootstrap_dlcv_train.sh"
        req_path = output_dir / "train_requirements_snapshot.json"
        portable_root = discover_portable_root(pyproject_path, output_dir) or output_dir.parent

        pip_install_line = env_guidance["install_commands"]["backend_train_core"]
        torch_install_line = env_guidance["install_commands"]["torch"]
        optional_install_commands = [str(item) for item in env_guidance["install_commands"].get("optional", [])]

        ps1_path.write_text(
            "\n".join(
                [
                    "$ErrorActionPreference = 'Stop'",
                    f"conda activate {conda_env_name}",
                    torch_install_line,
                    pip_install_line,
                    *optional_install_commands,
                    "python modeling/training/preflight_nl_ir_training.py --bundle-manifest modeling/configs/generated/combined/bundle_manifest.json --recommended-output-dir modeling/training/runs/nl_ir_pipeline_combined_real --output modeling/reports/nl-ir-training-preflight-combined.json",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        sh_path.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    "source \"$(conda info --base)/etc/profile.d/conda.sh\"",
                    f"conda activate {conda_env_name}",
                    torch_install_line,
                    pip_install_line,
                    *optional_install_commands,
                    "python modeling/training/preflight_nl_ir_training.py --bundle-manifest modeling/configs/generated/combined/bundle_manifest.json --recommended-output-dir modeling/training/runs/nl_ir_pipeline_combined_real --output modeling/reports/nl-ir-training-preflight-combined.json",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        payload = {
            "conda_env_name": conda_env_name,
            "pyproject_path": portable_path(pyproject_path, root=portable_root),
            "train_dependencies": train_dependencies,
            "recommended_commands": {
                "powershell": portable_path(ps1_path, root=portable_root),
                "bash": portable_path(sh_path, root=portable_root),
                "torch_install": torch_install_line,
                "pip_install": pip_install_line,
                "optional_install": optional_install_commands,
            },
        }
        req_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate dlcv bootstrap assets for InsightSQL training.")
    parser.add_argument("--pyproject", default=str(BACKEND_PYPROJECT))
    parser.add_argument("--output-dir", default=str(ROOT / "modeling" / "training" / "bootstrap"))
    parser.add_argument("--conda-env", default="dlcv")
    args = parser.parse_args()

    payload = DLCVBootstrapGenerator().generate(
        pyproject_path=Path(args.pyproject),
        output_dir=Path(args.output_dir),
        conda_env_name=args.conda_env,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
