"""验证训练 smoke 前置 Python/DLCV 运行环境与训练入口 import 契约。"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[2]
API_DIR = ROOT_DIR / "apps" / "api"
DEFAULT_PYTHON_COMMAND = "uv run --project apps/api python"
DEFAULT_IMPORT_MODULES = [
    "modeling.training.run_nl_ir_pipeline",
    "torch",
    "datasets",
    "transformers",
    "peft",
    "accelerate",
]
SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{10,}\b"),
    re.compile(
        r"(?i)\b(?:api[_-]?key|secret|token)\b[\"']?\s*[:=]\s*[\"']?"
        r"(?!redacted\b|placeholder\b|dummy\b|test\b|changeme\b|null\b|none\b)"
        r"[A-Za-z0-9._~+/=-]{12,}"
    ),
]
MISSING_MODULE_PATTERN = re.compile(r"No module named ['\"]([^'\"]+)['\"]")


def redact_text(value: Any) -> str:
    text = str(value or "")
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[redacted:secret]", text)
    return text


def _missing_module_name(*values: str) -> str | None:
    for value in values:
        match = MISSING_MODULE_PATTERN.search(value)
        if match:
            return match.group(1)
    return None


def _build_probe_code(import_modules: list[str]) -> str:
    modules_json = json.dumps(import_modules, ensure_ascii=True)
    return (
        "import importlib, json\n"
        f"modules = {modules_json}\n"
        "for module in modules:\n"
        "    importlib.import_module(module)\n"
        "print(json.dumps({'ok': True, 'import_modules': modules}, ensure_ascii=False))\n"
    )


def _display_path(path: Path, root_dir: Path) -> str:
    try:
        return path.relative_to(root_dir).as_posix()
    except ValueError:
        return path.as_posix()


def _executable_available(executable: str) -> bool:
    path = Path(executable)
    if path.is_absolute() or path.parent != Path("."):
        return path.exists() and os.access(path, os.X_OK)
    return shutil.which(executable) is not None


def _probe_environment(root_dir: Path) -> dict[str, str]:
    existing_pythonpath = os.environ.get("PYTHONPATH")
    pythonpath_parts = [str(root_dir / "apps" / "api"), str(root_dir)]
    if existing_pythonpath:
        pythonpath_parts.append(existing_pythonpath)
    return {
        **dict(os.environ),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": os.pathsep.join(pythonpath_parts),
    }


def build_training_runtime_preflight(
    *,
    python_command: str,
    import_modules: list[str] | None = None,
    root_dir: Path = ROOT_DIR,
    timeout_seconds: float = 30.0,
) -> dict[str, Any]:
    started_at = time.time()
    modules = import_modules or list(DEFAULT_IMPORT_MODULES)
    try:
        command = shlex.split(python_command)
    except ValueError as exc:
        duration_seconds = round(time.time() - started_at, 2)
        return {
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "invalid_python_command",
            "python_command": redact_text(python_command),
            "executable": None,
            "executable_available": False,
            "import_modules": modules,
            "command": [],
            "returncode": 2,
            "duration_seconds": duration_seconds,
            "stdout": "",
            "stderr": redact_text(str(exc)),
            "message": f"训练 Python 命令无法解析：{exc}",
        }
    executable = command[0] if command else ""
    executable_available = bool(executable and _executable_available(executable))
    if not executable_available:
        duration_seconds = round(time.time() - started_at, 2)
        return {
            "stage": "training_runtime_preflight",
            "ok": False,
            "reason": "missing_executable",
            "python_command": redact_text(python_command),
            "executable": executable or None,
            "executable_available": False,
            "import_modules": modules,
            "command": [redact_text(item) for item in command],
            "returncode": 127,
            "duration_seconds": duration_seconds,
            "stdout": "",
            "stderr": "",
            "message": f"训练 Python 命令的可执行文件 `{executable or '<empty>'}` 不存在或不可执行。",
        }

    probe_command = [*command, "-c", _build_probe_code(modules)]
    try:
        result = subprocess.run(
            probe_command,
            cwd=str(root_dir),
            env=_probe_environment(root_dir),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        returncode = result.returncode
        stdout = redact_text(result.stdout.strip())
        stderr = redact_text(result.stderr.strip())
        reason = "probe_passed" if returncode == 0 else "probe_failed"
        missing_module = _missing_module_name(stderr, stdout)
        if returncode == 0:
            message = "训练 Python 命令和训练入口 import 预检通过。"
        elif missing_module:
            message = (
                f"训练 Python 命令可执行，但训练依赖模块 `{missing_module}` 缺失。"
            )
        else:
            message = "训练 Python 命令可执行，但训练入口 import 预检失败。"
    except subprocess.TimeoutExpired as exc:
        returncode = 124
        stdout = redact_text(exc.stdout)
        stderr = redact_text(exc.stderr)
        reason = "probe_timeout"
        message = f"训练 Python 命令预检超时：{timeout_seconds:.0f}s。"

    duration_seconds = round(time.time() - started_at, 2)
    payload = {
        "stage": "training_runtime_preflight",
        "ok": returncode == 0,
        "reason": reason,
        "python_command": redact_text(python_command),
        "executable": executable,
        "executable_available": True,
        "import_modules": modules,
        "command": [redact_text(item) for item in probe_command[:-1]] + ["<probe-code>"],
        "cwd": _display_path(root_dir, root_dir),
        "returncode": returncode,
        "duration_seconds": duration_seconds,
        "stdout": stdout,
        "stderr": stderr,
        "message": message,
    }
    if reason == "probe_failed":
        missing_module = _missing_module_name(stderr, stdout)
        if missing_module:
            payload["missing_module"] = missing_module
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Check the Python runtime used by InsightSQL training smoke commands."
    )
    parser.add_argument(
        "--python-command",
        default=os.environ.get("DLCV_PYTHON", DEFAULT_PYTHON_COMMAND),
        help=(
            "Python command used to run the training pipeline, "
            "e.g. 'uv run --project apps/api python'."
        ),
    )
    parser.add_argument(
        "--import-module",
        action="append",
        dest="import_modules",
        default=None,
        help="Module that must import successfully inside the training runtime.",
    )
    parser.add_argument(
        "--timeout-seconds",
        type=float,
        default=30.0,
        help="Maximum seconds for the runtime import probe.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = build_training_runtime_preflight(
        python_command=args.python_command,
        import_modules=args.import_modules,
        timeout_seconds=args.timeout_seconds,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
