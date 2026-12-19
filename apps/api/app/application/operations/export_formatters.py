from __future__ import annotations

from typing import Any


def format_elapsed_metric(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return "待记录"
    elapsed_ms = int(value)
    if elapsed_ms < 1_000:
        return f"{elapsed_ms}ms"
    seconds = elapsed_ms / 1_000
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes = int(seconds // 60)
    remaining_seconds = seconds % 60
    return f"{minutes}m {remaining_seconds:.1f}s"


def format_rate_metric(value: Any) -> str:
    if not isinstance(value, (int, float)):
        return "待记录"
    return f"{float(value):.1f}%"


def format_boolean_metric(value: Any) -> str:
    if value is True:
        return "是"
    if value is False:
        return "否"
    return "待记录"


def format_named_metric(value: Any, labels: dict[str, str]) -> str:
    if not isinstance(value, str) or not value:
        return "待记录"
    return labels.get(value, value)


def format_named_count_summary(value: Any, labels: dict[str, str]) -> str:
    if not isinstance(value, dict):
        return "待记录"
    pairs = [
        (labels.get(str(key), str(key)), int(count))
        for key, count in value.items()
        if isinstance(count, (int, float)) and int(count) > 0
    ]
    if not pairs:
        return "待记录"
    pairs.sort(key=lambda item: (-item[1], item[0]))
    return "；".join(f"{label} {count}" for label, count in pairs[:3])
