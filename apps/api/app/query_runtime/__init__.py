"""Runtime pipeline primitives for query orchestration.

This package is intentionally small and dependency-light.  It defines the
stable contracts that future pipeline steps should follow while existing
services are gradually split behind those contracts.
"""

from app.query_runtime.contracts import (
    PipelineStage,
    PipelineStageEvent,
    PipelineStageStatus,
    PipelineStepResult,
)
from app.query_runtime.events import build_pipeline_stage_event
from app.query_runtime.kernel import QueryRuntimeKernel, QueryRuntimeStepError
from app.query_runtime.publisher import publish_pipeline_stage_event
from app.query_runtime.templates import PipelineStep, PipelineStepContext

__all__ = [
    "PipelineStage",
    "PipelineStageEvent",
    "PipelineStageStatus",
    "PipelineStep",
    "PipelineStepContext",
    "PipelineStepResult",
    "QueryRuntimeKernel",
    "QueryRuntimeStepError",
    "build_pipeline_stage_event",
    "publish_pipeline_stage_event",
]
