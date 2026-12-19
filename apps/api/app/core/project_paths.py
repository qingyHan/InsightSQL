from __future__ import annotations

from pathlib import Path


def _has_required_marker(candidate: Path, marker: str) -> bool:
    if (candidate / marker).exists():
        return True
    return marker == "docs" and (candidate / "doc").exists()


def resolve_project_root(
    current_file: Path,
    *,
    required_markers: tuple[str, ...] = ("configs", "modeling", "docs"),
) -> Path:
    """Locate the repository root from either host or container layouts.

    Supported layouts:
    - Host checkout: <repo>/apps/api/app/...
    - Docker backend image: /app/app/...
    """

    candidates = (current_file.parent, *current_file.parents)
    for candidate in candidates:
        has_app_layout = (
            (candidate / "apps" / "api" / "app").exists()
            or (candidate / "app").exists()
            or (candidate / "backend" / "app").exists()
        )
        if not has_app_layout:
            continue
        if all(_has_required_marker(candidate, marker) for marker in required_markers):
            return candidate

    fallback_index = min(3, len(current_file.parents) - 1)
    return current_file.parents[fallback_index]
