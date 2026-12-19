from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any


def _detect_project_root(current_file: Path) -> Path:
    for candidate in (current_file.parent, *current_file.parents):
        if (candidate / "apps" / "api" / "app").exists() and (
            candidate / "configs" / "prompts"
        ).exists():
            return candidate
    for candidate in (current_file.parent, *current_file.parents):
        if (candidate / "backend" / "app").exists() and (
            candidate / "configs" / "prompts"
        ).exists():
            return candidate
    for candidate in (current_file.parent, *current_file.parents):
        if (candidate / "app").exists() and (candidate / "configs" / "prompts").exists():
            return candidate
    return current_file.parents[3]


class PromptService:
    def __init__(self) -> None:
        project_root = _detect_project_root(Path(__file__).resolve())
        self.base_dir = project_root / "configs" / "prompts"

    def render(self, stage: str, kind: str, variables: dict[str, Any]) -> str:
        template = self._load_template(stage, kind)
        safe_variables = {key: self._stringify(value) for key, value in variables.items()}
        return template.format_map(defaultdict(str, safe_variables))

    @lru_cache(maxsize=32)
    def _load_template(self, stage: str, kind: str) -> str:
        path = self.base_dir / f"{stage}.{kind}.txt"
        if not path.exists():
            raise FileNotFoundError(f"Prompt 模板不存在: {path}")
        return path.read_text(encoding="utf-8")

    def _stringify(self, value: Any) -> str:
        if isinstance(value, str):
            return value
        if value is None:
            return ""
        return json.dumps(value, ensure_ascii=False, indent=2)
