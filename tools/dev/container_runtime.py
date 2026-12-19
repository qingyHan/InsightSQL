"""解析并验证 InsightSQL 开发与交付检查使用的容器运行时。"""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass

SUPPORTED_CONTAINER_RUNTIMES = ("podman", "docker")


class ContainerRuntimeUnavailableError(RuntimeError):
    """Raised when no supported container runtime can be resolved."""


@dataclass(frozen=True)
class ContainerRuntime:
    name: str
    executable: str

    def command(self, *arguments: str) -> list[str]:
        return [self.executable, *arguments]

    def compose_command(self, *arguments: str) -> list[str]:
        return [self.executable, "compose", *arguments]


def resolve_container_runtime(
    *,
    environ: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> ContainerRuntime:
    effective_environ = os.environ if environ is None else environ
    configured = str(effective_environ.get("INSIGHTSQL_CONTAINER_RUNTIME", "")).strip().lower()
    if configured and configured not in SUPPORTED_CONTAINER_RUNTIMES:
        supported = ", ".join(SUPPORTED_CONTAINER_RUNTIMES)
        raise ContainerRuntimeUnavailableError(
            "INSIGHTSQL_CONTAINER_RUNTIME must select a supported runtime "
            f"({supported}); received {configured!r}."
        )

    candidates = (configured,) if configured else SUPPORTED_CONTAINER_RUNTIMES
    for candidate in candidates:
        executable = which(candidate)
        if executable:
            return ContainerRuntime(name=candidate, executable=executable)

    supported = ", ".join(SUPPORTED_CONTAINER_RUNTIMES)
    selection = f"configured runtime {configured!r}" if configured else "an installed runtime"
    raise ContainerRuntimeUnavailableError(
        f"Could not resolve {selection}. Install one of: {supported}; or set "
        "INSIGHTSQL_CONTAINER_RUNTIME to an available command."
    )
