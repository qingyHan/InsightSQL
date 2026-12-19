"""query application 审批守卫测试。

覆盖 scan range 和 compiler contract drift guard 在审批前的硬阻断/复核分级。
不覆盖完整查询会话 API 流程。
"""

from __future__ import annotations

import pytest

from app.application.query.service import QueryService
from app.models.db import QuerySessionModel


def _session_with_guard_codes(codes: list[str]) -> QuerySessionModel:
    return QuerySessionModel(
        user_id="tester",
        user_role="admin",
        datasource_id="ds",
        raw_question="测试问题",
        query_plan_json={
            "logical_plan": {
                "guard_flags": [
                    {"code": code, "message": f"{code} message"}
                    for code in codes
                ]
            }
        },
    )


def test_scan_range_guard_flags_are_hard_blockers() -> None:
    service = object.__new__(QueryService)
    session = _session_with_guard_codes(
        ["high_scan_without_time_range", "multi_table_scan_without_focus"]
    )

    blockers = service._approval_guard_blockers(session)

    assert [item["code"] for item in blockers] == [
        "high_scan_without_time_range",
        "multi_table_scan_without_focus",
    ]


@pytest.mark.parametrize(
    "guard_code",
    [
        "compiled_dependency_contract_drift",
        "compiled_cross_step_input_drift",
        "compiled_source_step_graph_drift",
        "compiled_wrapper_chain_drift",
        "compiled_post_node_chain_drift",
        "compiled_step_graph_drift",
        "compiled_plan_segment_drift",
    ],
)
def test_contract_drift_guard_flags_are_review_required_not_hard_blockers(
    guard_code: str,
) -> None:
    """验证编译契约漂移只进入复核队列，不再作为硬阻断。"""
    service = object.__new__(QueryService)
    session = _session_with_guard_codes([guard_code])

    blockers = service._approval_guard_blockers(session)

    assert blockers == []  # no hard blockers
    assert guard_code in QueryService.APPROVAL_REVIEW_REQUIRED_GUARD_CODES
