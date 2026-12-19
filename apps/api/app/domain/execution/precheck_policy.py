from __future__ import annotations

from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
)
from app.models.result_schemas import (
    ExecutionResult,
)


class ExecutionPrecheckPolicy:
    """Build execution precheck failures from logical-plan guard flags."""

    DRIFT_GUARD_CODES = {
        "compiled_dependency_contract_drift",
        "compiled_cross_step_input_drift",
        "compiled_wrapper_chain_drift",
        "compiled_post_node_chain_drift",
        "compiled_step_graph_drift",
    }

    def build_drift_failure(self, plan: QueryPlan, draft: SqlDraft) -> ExecutionResult | None:
        logical_plan = plan.logical_plan
        if logical_plan is None:
            return None
        relevant_guard_flags = [
            item
            for item in logical_plan.guard_flags
            if isinstance(item, dict)
            and str(item.get("code") or "") in self.DRIFT_GUARD_CODES
        ]
        if not relevant_guard_flags:
            return None

        messages = [
            str(item.get("message") or "").strip()
            for item in relevant_guard_flags
            if str(item.get("message") or "").strip()
        ]
        summary = (
            "；".join(messages[:2])
            if messages
            else "最终 SQL 草案已偏离 logical_plan 的 operator/dependency 合同。"
        )
        return ExecutionResult(
            status="failed",
            datasets=[],
            warnings=[],
            error_type=ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT,
            message=f"执行前检测到当前 SQL 草案与 logical_plan 的 operator/dependency 合同已漂移：{summary}",
            failed_step_id=draft.steps[0].step_id if draft.steps else None,
            failed_sql=draft.steps[0].sql if draft.steps else None,
        )
