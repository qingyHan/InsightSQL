"""容器开发入口治理测试。

覆盖 Makefile 与跨平台启动脚本的 Podman 优先选择和 Docker 兼容入口。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]


def test_makefile_exposes_runtime_neutral_and_compatibility_targets() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

    assert "CONTAINER_RUNTIME ?=" in makefile
    assert "container-up:" in makefile
    assert "container-down:" in makefile
    assert "podman-up:" in makefile
    assert "podman-down:" in makefile
    assert "docker-up:" in makefile
    assert "docker-down:" in makefile
    assert "$(CONTAINER_RUNTIME) compose -f infra/docker/docker-compose.yml" in makefile


def test_unix_stack_launcher_prefers_podman_and_allows_explicit_runtime() -> None:
    script = (ROOT / "tools" / "dev" / "start_local_stack.sh").read_text(encoding="utf-8")

    assert "INSIGHTSQL_CONTAINER_RUNTIME" in script
    assert "command -v podman" in script
    assert '"$CONTAINER_RUNTIME" compose' in script
    assert "check_local_llm.py" not in script


def test_powershell_stack_launcher_prefers_podman_and_allows_explicit_runtime() -> None:
    script = (ROOT / "tools" / "dev" / "start_local_stack.ps1").read_text(encoding="utf-8")

    assert "INSIGHTSQL_CONTAINER_RUNTIME" in script
    assert "Get-Command podman" in script
    assert "compose" in script
    assert "if ($LASTEXITCODE -eq 0)" in script
    assert "check_local_llm.py" not in script


def test_backend_container_declares_workspace_project_root() -> None:
    dockerfile = (ROOT / "infra" / "docker" / "Dockerfile.api").read_text(
        encoding="utf-8"
    )

    assert "INSIGHTSQL_PROJECT_ROOT=/workspace" in dockerfile
