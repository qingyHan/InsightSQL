"""容器运行时解析测试。

覆盖 Podman 优先、显式选择、Docker 兼容回退与 compose 命令构造，确保交付验证
不依赖单一容器产品。
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from tools.dev.container_runtime import (
    ContainerRuntimeUnavailableError,
    resolve_container_runtime,
)


def fake_which(available: dict[str, str]) -> Callable[[str], str | None]:
    return lambda command: available.get(command)


def test_resolve_container_runtime_prefers_podman() -> None:
    runtime = resolve_container_runtime(
        environ={},
        which=fake_which({"podman": "/opt/podman/bin/podman", "docker": "/usr/bin/docker"}),
    )

    assert runtime.name == "podman"
    assert runtime.executable == "/opt/podman/bin/podman"
    assert runtime.compose_command("version") == [
        "/opt/podman/bin/podman",
        "compose",
        "version",
    ]


def test_resolve_container_runtime_honors_explicit_docker_selection() -> None:
    runtime = resolve_container_runtime(
        environ={"INSIGHTSQL_CONTAINER_RUNTIME": "docker"},
        which=fake_which({"podman": "/opt/podman/bin/podman", "docker": "/usr/bin/docker"}),
    )

    assert runtime.name == "docker"
    assert runtime.executable == "/usr/bin/docker"


def test_resolve_container_runtime_falls_back_to_docker() -> None:
    runtime = resolve_container_runtime(
        environ={},
        which=fake_which({"docker": "/usr/local/bin/docker"}),
    )

    assert runtime.name == "docker"


@pytest.mark.parametrize("configured", ["nerdctl", " PODMAN "])
def test_resolve_container_runtime_validates_explicit_selection(configured: str) -> None:
    environ = {"INSIGHTSQL_CONTAINER_RUNTIME": configured}
    available = {"podman": "/opt/podman/bin/podman"}
    if configured.strip().lower() == "podman":
        runtime = resolve_container_runtime(environ=environ, which=fake_which(available))
        assert runtime.name == "podman"
        return

    with pytest.raises(ContainerRuntimeUnavailableError):
        resolve_container_runtime(environ=environ, which=fake_which(available))


def test_resolve_container_runtime_reports_all_supported_options_when_unavailable() -> None:
    with pytest.raises(ContainerRuntimeUnavailableError) as exc_info:
        resolve_container_runtime(environ={}, which=fake_which({}))

    message = str(exc_info.value)
    assert "podman" in message.lower()
    assert "docker" in message.lower()
    assert "INSIGHTSQL_CONTAINER_RUNTIME" in message
