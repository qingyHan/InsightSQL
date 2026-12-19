"""本地 LLM 开发脚本测试。

职责边界：覆盖本地 vLLM 启动脚本是否暴露与应用默认配置一致的
OpenAI-compatible served model name，避免本地模型预检通过后查询阶段才因模型名不匹配失败。
不覆盖：真实 vLLM 服务启动、模型下载和 GPU 运行环境。
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]


def test_run_local_llm_vllm_uses_project_default_served_model_name(tmp_path: Path) -> None:
    launcher = ROOT / "tools" / "dev" / "run_local_llm_vllm.sh"
    if os.name == "nt":
        # Windows cannot execute the Unix vLLM launcher natively. Keep the
        # cross-platform contract covered without relying on WSL path/PATH rules.
        script = launcher.read_text(encoding="utf-8")
        assert 'SERVED_MODEL_NAME="${SERVED_MODEL_NAME:-xiyan_sql_qwencoder_7b}"' in script
        assert '--served-model-name "${SERVED_MODEL_NAME}"' in script
        return

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_vllm = fake_bin / "vllm"
    fake_vllm.write_text(
        "#!/usr/bin/env bash\nprintf 'vllm args:'\nprintf ' [%s]' \"$@\"\nprintf '\\n'\n",
        encoding="utf-8",
    )
    fake_vllm.chmod(0o755)

    env = {
        **os.environ,
        "PATH": f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    env.pop("SERVED_MODEL_NAME", None)
    result = subprocess.run(
        ["bash", str(launcher), "Qwen/test-model"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "--served-model-name" in result.stdout
    assert "xiyan_sql_qwencoder_7b" in result.stdout
