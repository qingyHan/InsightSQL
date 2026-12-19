from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from app.query_runtime.contracts import PipelineStageStatus, PipelineStepResult
from app.query_runtime.publisher import publish_pipeline_stage_event
from app.query_runtime.templates import PipelineStep, PipelineStepContext

PipelineStagePublisher = Callable[..., None]


class QueryRuntimeStepError(RuntimeError):
    """Wraps an exception raised by an explicit runtime step."""

    def __init__(
        self,
        message: str,
        *,
        result: PipelineStepResult,
        original_error: Exception,
    ) -> None:
        super().__init__(message)
        self.result = result
        self.original_error = original_error


class QueryRuntimeKernel:
    """Executes explicit pipeline steps and emits normalized stage events.

    The kernel is deliberately small: it owns stage-level lifecycle reporting,
    while business logic stays inside the step implementation. Existing
    orchestrators can adopt it one step at a time without changing their public
    behavior.
    """

    def __init__(
        self,
        *,
        publisher: PipelineStagePublisher | None = None,
    ) -> None:
        self.publisher = publisher or publish_pipeline_stage_event

    async def run_step(
        self,
        step: PipelineStep,
        context: PipelineStepContext,
        *,
        raise_on_error: bool = False,
    ) -> PipelineStepResult:
        stage = step.stage
        module = step.module
        started_at = time.perf_counter()
        self.publisher(
            context.session_id,
            stage=stage,
            status=PipelineStageStatus.STARTED,
            module=module,
            message="阶段开始",
            summary=self._base_summary(step),
        )
        try:
            result = await step.run(context)
        except Exception as exc:  # noqa: BLE001 - kernel converts arbitrary step failures.
            result = self._build_failure_result(exc, started_at)
            self.publisher(
                context.session_id,
                stage=stage,
                status=PipelineStageStatus.FAILED,
                module=module,
                message=result.message or "阶段执行失败",
                summary={**self._base_summary(step), **result.summary},
                metrics=result.metrics,
                warnings=result.warnings,
                guard_flags=result.guard_flags,
                repair_hints=result.repair_hints,
            )
            if raise_on_error:
                raise QueryRuntimeStepError(
                    f"{module}.{stage.value} failed: {exc}",
                    result=result,
                    original_error=exc,
                ) from exc
            return result

        elapsed_ms = self._elapsed_ms(started_at)
        metrics = {**result.metrics, "elapsed_ms": elapsed_ms}
        normalized_result = PipelineStepResult(
            status=result.status,
            output=result.output,
            message=result.message,
            summary=result.summary,
            metrics=metrics,
            warnings=result.warnings,
            guard_flags=result.guard_flags,
            repair_hints=result.repair_hints,
        )
        self.publisher(
            context.session_id,
            stage=stage,
            status=normalized_result.status,
            module=module,
            message=normalized_result.message or self._default_message(normalized_result.status),
            summary={**self._base_summary(step), **normalized_result.summary},
            metrics=normalized_result.metrics,
            warnings=normalized_result.warnings,
            guard_flags=normalized_result.guard_flags,
            repair_hints=normalized_result.repair_hints,
        )
        return normalized_result

    def _build_failure_result(
        self,
        exc: Exception,
        started_at: float,
    ) -> PipelineStepResult:
        return PipelineStepResult(
            status=PipelineStageStatus.FAILED,
            message="阶段执行失败",
            summary={
                "error_type": type(exc).__name__,
                "error_message": str(exc),
            },
            metrics={"elapsed_ms": self._elapsed_ms(started_at)},
            warnings=[str(exc)],
        )

    @staticmethod
    def _base_summary(step: PipelineStep) -> dict[str, Any]:
        return {"step_class": step.__class__.__name__}

    @staticmethod
    def _elapsed_ms(started_at: float) -> int:
        return int((time.perf_counter() - started_at) * 1000)

    @staticmethod
    def _default_message(status: PipelineStageStatus) -> str:
        if status == PipelineStageStatus.SUCCEEDED:
            return "阶段执行完成"
        if status == PipelineStageStatus.SKIPPED:
            return "阶段已跳过"
        if status == PipelineStageStatus.PENDING:
            return "阶段等待中"
        if status == PipelineStageStatus.FAILED:
            return "阶段执行失败"
        return "阶段状态已更新"
