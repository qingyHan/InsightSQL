"""Adapters from training-ops application ports to offline workflows."""

from __future__ import annotations

from typing import Any, cast

from evaluation.workflows.refresh_training_ops_assets import refresh_training_ops_assets


class EvaluationTrainingOpsRefreshRunner:
    def __call__(self) -> dict[str, Any]:
        return cast(dict[str, Any], refresh_training_ops_assets())
