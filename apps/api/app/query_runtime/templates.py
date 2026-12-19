from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.query_runtime.contracts import PipelineStage, PipelineStepResult


@dataclass
class PipelineStepContext:
    """Minimal context object for future explicit query pipeline steps."""

    session_id: str
    actor_user_id: str
    actor_role: str
    tenant_id: str
    values: dict[str, Any] = field(default_factory=dict)


class PipelineStep(Protocol):
    """Template every extracted runtime step should implement."""

    stage: PipelineStage
    module: str

    async def run(self, context: PipelineStepContext) -> PipelineStepResult:
        """Run the step and return a normalized result."""
