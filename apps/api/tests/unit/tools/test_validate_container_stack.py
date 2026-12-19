"""容器栈验证入口测试。

覆盖运行时探测和 compose 命令构造，确保验证入口可由 Podman 执行。
"""

from __future__ import annotations

from tools.dev import validate_docker_stack
from tools.dev.container_runtime import ContainerRuntime


def test_ensure_container_runtime_available_probes_podman(monkeypatch) -> None:
    runtime = ContainerRuntime("podman", "/opt/podman/bin/podman")
    commands: list[list[str]] = []
    monkeypatch.setattr(validate_docker_stack, "resolve_container_runtime", lambda: runtime)
    monkeypatch.setattr(
        validate_docker_stack,
        "run_command",
        lambda command, **_kwargs: commands.append(command),
    )

    selected = validate_docker_stack.ensure_container_runtime_available()

    assert selected == runtime
    assert commands == [
        ["/opt/podman/bin/podman", "version"],
        ["/opt/podman/bin/podman", "compose", "version"],
    ]


def test_compose_command_uses_selected_runtime() -> None:
    runtime = ContainerRuntime("podman", "/opt/podman/bin/podman")

    command = validate_docker_stack.compose_command(runtime, "up", "-d")

    assert command == [
        "/opt/podman/bin/podman",
        "compose",
        "-f",
        str(validate_docker_stack.COMPOSE_FILE),
        "up",
        "-d",
    ]
