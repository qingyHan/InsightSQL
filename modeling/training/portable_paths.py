from __future__ import annotations

import os
from pathlib import Path


def discover_portable_root(*paths: Path) -> Path | None:
    """Find the nearest repo-like root so generated manifests avoid host paths."""

    candidates: list[Path] = []
    for path in paths:
        resolved = path.resolve()
        candidates.extend([resolved, *resolved.parents])
    for candidate in candidates:
        if (candidate / "apps" / "api").exists() and (candidate / "modeling").exists():
            return candidate
        if (candidate / "modeling").exists():
            return candidate
    return None


def portable_path(path: Path | str | None, *, root: Path | None = None) -> str | None:
    if path is None:
        return None
    candidate = Path(path)
    if not candidate.is_absolute():
        return candidate.as_posix()

    bases = [base for base in (root, Path.cwd()) if base is not None]
    for base in bases:
        try:
            return candidate.resolve().relative_to(base.resolve()).as_posix()
        except ValueError:
            continue

    return os.path.relpath(candidate.resolve(), start=Path.cwd().resolve()).replace(os.sep, "/")
