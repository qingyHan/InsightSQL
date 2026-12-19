from __future__ import annotations

from typing import Any

NON_MODEL_BACKED_PROVIDERS = frozenset(
    {"heuristic", "heuristic_fast_path", "fallback", "unknown", ""}
)


def normalize_provider(provider: Any) -> str:
    return str(provider or "").strip()


def is_model_backed_provider(provider: Any) -> bool:
    return normalize_provider(provider) not in NON_MODEL_BACKED_PROVIDERS
