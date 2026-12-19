from __future__ import annotations

API_PROJECT_PYTHON = (
    "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. "
    "uv run --project apps/api python"
)
LEGACY_API_VENV_PYTHON = "PYTHONPATH=apps/api:. apps/api/.venv/bin/python"
LEGACY_UV_PYTHON = "PYTHONDONTWRITEBYTECODE=1 uv run python"


def _join_command_parts(parts: list[str]) -> str:
    return " ".join(part.strip() for part in parts if part and part.strip())


def api_python_module_command(
    module: str,
    *args: str,
    env_prefix: str = "",
) -> str:
    return _join_command_parts([env_prefix, API_PROJECT_PYTHON, "-m", module, *args])


def api_python_script_command(
    script: str,
    *args: str,
    env_prefix: str = "",
) -> str:
    return _join_command_parts([env_prefix, API_PROJECT_PYTHON, script, *args])


def normalize_api_python_command_hint(command: str) -> str:
    normalized = command.strip()
    if LEGACY_API_VENV_PYTHON in normalized:
        return normalized.replace(LEGACY_API_VENV_PYTHON, API_PROJECT_PYTHON, 1)
    if normalized.startswith(LEGACY_UV_PYTHON):
        return normalized.replace(LEGACY_UV_PYTHON, API_PROJECT_PYTHON, 1)
    return normalized
