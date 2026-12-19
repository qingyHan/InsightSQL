from __future__ import annotations

from app.models.enums import ExecutionErrorType


class ExecutionErrorClassifier:
    """Classify database execution errors into repairable runtime categories."""

    def classify(self, message: str) -> ExecutionErrorType:
        lowered = message.lower()
        if "运行时依赖合同漂移" in message or "compiled_dependency_contract" in lowered:
            return ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        if self._has_any(
            lowered,
            [
                "syntax error",
                "you have an error in your sql syntax",
                "parse error",
                "sqlstate[42601]",
            ],
        ):
            return ExecutionErrorType.SYNTAX_ERROR
        if self._has_any(
            lowered,
            [
                "no such table",
                "doesn't exist",
                "unknown column",
                "no such column",
                "undefined table",
                "undefined column",
                "undefined relation",
                'relation "',
                'column "',
            ],
        ):
            if "permission" in lowered or "privilege" in lowered:
                return ExecutionErrorType.PERMISSION_DENIED
            return ExecutionErrorType.OBJECT_NOT_FOUND
        if self._has_any(
            lowered,
            [
                "permission denied",
                "access denied",
                "not authorized",
                "insufficient privilege",
                "not enough privileges",
                "command denied",
            ],
        ):
            return ExecutionErrorType.PERMISSION_DENIED
        if self._has_any(
            lowered,
            [
                "timeout",
                "timed out",
                "statement timeout",
                "max_execution_time exceeded",
                "query execution was interrupted",
                "timeout expired",
                "lock wait timeout exceeded",
            ],
        ):
            return ExecutionErrorType.TIMEOUT
        return ExecutionErrorType.UNKNOWN

    def _has_any(self, message: str, tokens: list[str]) -> bool:
        return any(token in message for token in tokens)
