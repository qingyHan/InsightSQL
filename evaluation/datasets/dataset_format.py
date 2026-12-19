from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_evaluation_cases(dataset_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """与 EvaluationRunner 一致：支持 JSON 数组，或带 `cases` 的对象（可含 `environment` 等元数据）。"""
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return {}, payload
    if isinstance(payload, dict) and isinstance(payload.get("cases"), list):
        meta = {key: value for key, value in payload.items() if key != "cases"}
        return meta, payload["cases"]
    raise ValueError("评测数据集必须是 JSON 数组，或包含 cases 列表的对象")
