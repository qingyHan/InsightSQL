"""query application 运行时执行编排测试。

覆盖 precheck failure repair、empty result repair 和 HTTPException 到失败状态的收敛。
不覆盖底层 SQL executor 的所有数据库异常。
"""

from fastapi import HTTPException

from app.application.query.runtime_execution import RuntimeExecutionService
from app.models.enums import ExecutionErrorType
from app.models.schemas import (
    ExecutionResult,
    QueryPlan,
    SemanticConfig,
    SqlDraft,
    StructuredQueryRequest,
)


def _context() -> tuple[SemanticConfig, StructuredQueryRequest, QueryPlan, SqlDraft]:
    return SemanticConfig(), StructuredQueryRequest(), QueryPlan(), SqlDraft()


def test_runtime_execution_service_repairs_precheck_failure_before_execution() -> None:
    semantic, request, plan, draft = _context()
    repaired = ExecutionResult(status="success")
    executed = False

    result = RuntimeExecutionService().execute_with_repair(
        session_id="session_1",
        datasource={},
        semantic=semantic,
        request=request,
        plan=plan,
        draft=draft,
        execute_draft=lambda *_args: _raise_if_called("execute_draft"),
        attempt_repair=lambda *_args: repaired,
        build_precheck_failure=lambda *_args: ExecutionResult(
            status="failed",
            error_type=ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT,
        ),
        coerce_execution_result=lambda payload: ExecutionResult.model_validate(payload),
    )

    assert result is repaired
    assert executed is False


def test_runtime_execution_service_attempts_repair_for_empty_result() -> None:
    semantic, request, plan, draft = _context()
    repaired = ExecutionResult(status="success")
    triggers: list[str] = []

    def attempt_repair(*args):  # type: ignore[no-untyped-def]
        triggers.append(args[-1])
        return repaired

    result = RuntimeExecutionService().execute_with_repair(
        session_id="session_1",
        datasource={},
        semantic=semantic,
        request=request,
        plan=plan,
        draft=draft,
        execute_draft=lambda *_args: ExecutionResult(
            status="failed",
            error_type=ExecutionErrorType.EMPTY_RESULT,
        ),
        attempt_repair=attempt_repair,
        build_precheck_failure=lambda *_args: None,
        coerce_execution_result=lambda payload: ExecutionResult.model_validate(payload),
    )

    assert result is repaired
    assert triggers == ["empty_result"]


def test_runtime_execution_service_coerces_http_exception_to_failure() -> None:
    semantic, request, plan, draft = _context()

    def execute_draft(*_args):  # type: ignore[no-untyped-def]
        raise HTTPException(
            status_code=400,
            detail={"status": "failed", "error_type": "SYNTAX_ERROR"},
        )

    result = RuntimeExecutionService().execute_with_repair(
        session_id="session_1",
        datasource={},
        semantic=semantic,
        request=request,
        plan=plan,
        draft=draft,
        execute_draft=execute_draft,
        attempt_repair=lambda *_args: None,
        build_precheck_failure=lambda *_args: None,
        coerce_execution_result=lambda payload: ExecutionResult.model_validate(payload),
    )

    assert result.status == "failed"
    assert result.error_type == ExecutionErrorType.SYNTAX_ERROR


def _raise_if_called(name: str):  # type: ignore[no-untyped-def]
    raise AssertionError(f"{name} should not have been called")
