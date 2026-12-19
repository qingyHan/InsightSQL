"""DLCV 训练环境启动脚本生成测试。

覆盖 pyproject 训练依赖读取、跨平台启动脚本输出和依赖快照 manifest 契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from modeling.training.generate_dlcv_bootstrap import DLCVBootstrapGenerator


def test_generate_dlcv_bootstrap_outputs_scripts(tmp_path: Path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        """
[project]
name = "demo"

[project.optional-dependencies]
train-core = ["transformers>=4.52", "datasets>=3.0", "peft>=0.16"]
train = ["torch>=2.0", "datasets>=3.0", "peft>=0.16"]
""".strip(),
        encoding="utf-8",
    )
    output_dir = tmp_path / "bootstrap"
    payload = DLCVBootstrapGenerator().generate(
        pyproject_path=pyproject,
        output_dir=output_dir,
        conda_env_name="dlcv",
    )

    assert payload["conda_env_name"] == "dlcv"
    assert (output_dir / "bootstrap_dlcv_train.ps1").exists()
    assert (output_dir / "bootstrap_dlcv_train.sh").exists()
    manifest = json.loads((output_dir / "train_requirements_snapshot.json").read_text(encoding="utf-8"))
    assert "torch>=2.0" in manifest["train_dependencies"]
    assert "torch_install" in manifest["recommended_commands"]
    serialized_manifest = json.dumps(manifest, ensure_ascii=False)
    assert str(tmp_path) not in serialized_manifest
    assert not Path(manifest["pyproject_path"]).is_absolute()
    assert not Path(manifest["recommended_commands"]["powershell"]).is_absolute()
    assert not Path(manifest["recommended_commands"]["bash"]).is_absolute()
    assert manifest["pyproject_path"].endswith("pyproject.toml")
    assert manifest["recommended_commands"]["powershell"].endswith("bootstrap_dlcv_train.ps1")
    assert manifest["recommended_commands"]["bash"].endswith("bootstrap_dlcv_train.sh")
