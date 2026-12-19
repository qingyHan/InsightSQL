from __future__ import annotations

import platform
import subprocess
import tomllib
from pathlib import Path
from typing import Any, MutableMapping

ROOT = Path(__file__).resolve().parents[2]
BACKEND_PYPROJECT = ROOT / "apps" / "api" / "pyproject.toml"
TORCH_CPU_INDEX_URL = "https://download.pytorch.org/whl/cpu"
TORCH_CUDA_INDEX_URL = "https://download.pytorch.org/whl/cu121"


def sanitize_no_proxy_for_httpx(env: MutableMapping[str, str]) -> None:
    for key in ("NO_PROXY", "no_proxy"):
        raw_value = env.get(key)
        if not raw_value:
            continue
        entries = [
            entry.strip()
            for entry in raw_value.split(",")
            if entry.strip() and entry.strip() not in {"::1", "::1/128"}
        ]
        if entries:
            env[key] = ",".join(entries)
        else:
            env.pop(key, None)


def run_command(command: list[str], *, timeout: int = 15) -> tuple[bool, str]:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)
    output = (result.stdout or "") + (result.stderr or "")
    return result.returncode == 0, output.strip()


def load_optional_dependencies(pyproject_path: Path = BACKEND_PYPROJECT) -> dict[str, list[str]]:
    config = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    optional = config.get("project", {}).get("optional-dependencies", {})
    return {str(key): [str(item) for item in value] for key, value in optional.items() if isinstance(value, list)}


def build_training_env_guidance(pyproject_path: Path = BACKEND_PYPROJECT) -> dict[str, Any]:
    optional = load_optional_dependencies(pyproject_path)
    base_dependencies = optional.get("train-core") or optional.get("train") or []
    full_dependencies = optional.get("train") or base_dependencies
    optional_extra_dependencies = [item for item in full_dependencies if item not in base_dependencies]

    gpu_ok, gpu_output = run_command(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"])
    system_name = platform.system().lower()
    torch_index_url = TORCH_CUDA_INDEX_URL if gpu_ok else TORCH_CPU_INDEX_URL
    torch_install_command = f"python -m pip install torch --index-url {torch_index_url}"
    base_install_command = 'python -m pip install -e "apps/api[train-core]"'

    optional_install_commands: list[str] = []
    notes = [
        "PyTorch 需要按平台和 CUDA 版本单独安装，因此不直接写入 apps/api 的 train extra。",
    ]
    if optional_extra_dependencies:
        if system_name == "windows":
            notes.append("Windows 环境默认不推荐直接安装 bitsandbytes；如需 4bit/8bit 量化训练，优先改到 Linux + CUDA 环境执行。")
        else:
            optional_install_commands.append("python -m pip install " + " ".join(optional_extra_dependencies))
            notes.append("如需量化训练或更省显存的 LoRA/QLoRA，可以继续安装 train extra 里的可选依赖。")

    return {
        "platform": system_name,
        "gpu_probe": {
            "ok": gpu_ok,
            "details": gpu_output[:2000],
        },
        "base_extra_name": "train-core",
        "base_dependencies": base_dependencies,
        "optional_extra_dependencies": optional_extra_dependencies,
        "torch_index_url": torch_index_url,
        "install_commands": {
            "torch": torch_install_command,
            "backend_train_core": base_install_command,
            "optional": optional_install_commands,
        },
        "notes": notes,
    }
