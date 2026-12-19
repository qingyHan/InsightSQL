"""审批守卫策略测试。

覆盖高风险 guard flag 阻断执行、可复核型 compiler drift 放行等核心策略。
不覆盖查询执行、审批 API 或审计落库流程。
"""

from __future__ import annotations

import pytest

from app.core.errors import DomainError
from app.domain.query.approval_policy import ApprovalGuardPolicy


def test_approval_guard_policy_blocks_high_severity_hard_guards() -> None:
    policy = ApprovalGuardPolicy()

    with pytest.raises(DomainError) as exc_info:
        policy.ensure_allows_execution(
            {
                "logical_plan": {
                    "guard_flags": [
                        {
                            "code": "high_scan_without_time_range",
                            "severity": "high",
                            "message": "缺少时间范围",
                        }
                    ]
                }
            }
        )

    assert "high_scan_without_time_range" in exc_info.value.message
    assert "缺少时间范围" in exc_info.value.message


def test_approval_guard_policy_allows_review_only_compiler_drift() -> None:
    policy = ApprovalGuardPolicy()

    policy.ensure_allows_execution(
        {
            "logical_plan": {
                "guard_flags": [
                    {
                        "code": "compiled_dependency_contract_drift",
                        "severity": "high",
                        "message": "需要复核，但不是安全硬阻断",
                    }
                ]
            }
        }
    )
