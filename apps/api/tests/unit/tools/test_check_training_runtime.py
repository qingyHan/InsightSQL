"""训练运行环境预检脚本测试。

覆盖训练 smoke 前置 Python/DLCV 命令的可解析性、可执行性和探针输出契约。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from tools.dev import check_training_runtime


def test_training_runtime_default_uses_project_uv_python() -> None:
    assert (
        check_training_runtime.DEFAULT_PYTHON_COMMAND
        == "uv run --project apps/api python"
    )


def test_training_runtime_default_imports_training_stack() -> None:
    assert check_training_runtime.DEFAULT_IMPORT_MODULES == [
        "modeling.training.run_nl_ir_pipeline",
        "torch",
        "datasets",
        "transformers",
        "peft",
        "accelerate",
    ]


def test_training_runtime_preflight_rejects_missing_executable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(check_training_runtime.shutil, "which", lambda _name: None)

    result = check_training_runtime.build_training_runtime_preflight(
        python_command="missing-conda run -n dlcv python",
        import_modules=["modeling.training.run_nl_ir_pipeline"],
        root_dir=tmp_path,
    )

    assert result["ok"] is False
    assert result["reason"] == "missing_executable"
    assert result["executable"] == "missing-conda"
    assert result["executable_available"] is False
    assert result["import_modules"] == ["modeling.training.run_nl_ir_pipeline"]
    assert "missing-conda" in result["message"]


def test_training_runtime_preflight_runs_exact_python_command(monkeypatch, tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake_run(command, **kwargs):
        captured["command"] = command
        captured["env"] = kwargs["env"]
        captured["cwd"] = kwargs["cwd"]
        return SimpleNamespace(returncode=0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr(check_training_runtime.shutil, "which", lambda _name: "/usr/bin/python3")
    monkeypatch.setattr(check_training_runtime.subprocess, "run", fake_run)

    result = check_training_runtime.build_training_runtime_preflight(
        python_command="python3",
        import_modules=["modeling.training.run_nl_ir_pipeline"],
        root_dir=tmp_path,
        timeout_seconds=3,
    )

    assert result["ok"] is True
    assert result["reason"] == "probe_passed"
    assert captured["command"][0] == "python3"
    assert "-c" in captured["command"]
    assert captured["cwd"] == str(tmp_path)
    env = captured["env"]
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"
    assert str(tmp_path / "apps" / "api") in env["PYTHONPATH"]
    assert str(tmp_path) in env["PYTHONPATH"]


def test_training_runtime_preflight_reports_probe_failure_without_raw_secret(
    monkeypatch,
    tmp_path: Path,
) -> None:
    def fake_run(_command, **_kwargs):
        return SimpleNamespace(
            returncode=1,
            stdout="",
            stderr="ModuleNotFoundError: No module named 'peft'; token=sk-secret123456789",
        )

    monkeypatch.setattr(check_training_runtime.shutil, "which", lambda _name: "/usr/bin/python3")
    monkeypatch.setattr(check_training_runtime.subprocess, "run", fake_run)

    result = check_training_runtime.build_training_runtime_preflight(
        python_command="python3",
        import_modules=["modeling.training.run_nl_ir_pipeline"],
        root_dir=tmp_path,
    )
    serialized = json.dumps(result, ensure_ascii=False)

    assert result["ok"] is False
    assert result["reason"] == "probe_failed"
    assert result["returncode"] == 1
    assert result["missing_module"] == "peft"
    assert "ModuleNotFoundError" in result["stderr"]
    assert "`peft`" in result["message"]
    assert "sk-secret" not in serialized
