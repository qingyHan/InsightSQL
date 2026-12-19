from __future__ import annotations

from collections.abc import Mapping
from typing import Any


def full_verify_system_ok(full_verify: Mapping[str, Any]) -> bool:
    if full_verify.get("incomplete") and not full_verify.get("system_steps_complete"):
        return False

    failed_steps = full_verify.get("failed_steps")
    if isinstance(failed_steps, list) and failed_steps:
        return False

    steps = full_verify.get("steps")
    if isinstance(steps, list) and any(
        not isinstance(step, Mapping) or not step.get("ok") for step in steps
    ):
        return False

    summary = full_verify.get("summary")
    if isinstance(summary, Mapping) and summary.get("ok"):
        return True
    if full_verify.get("ok"):
        return True

    if not isinstance(steps, list) or not steps:
        return False

    release_scorecard = full_verify.get("release_scorecard")
    if not isinstance(release_scorecard, Mapping):
        return False
    return bool(release_scorecard.get("ok")) and release_scorecard.get("ready") is False
