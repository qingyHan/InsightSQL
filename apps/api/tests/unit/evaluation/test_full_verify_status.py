"""full_verify 状态判定测试，覆盖系统验证成功口径与发布门禁口径的边界。"""

from __future__ import annotations

from evaluation.reporting.full_verify_status import full_verify_system_ok


def test_full_verify_system_ok_accepts_legacy_top_level_ok() -> None:
    assert full_verify_system_ok({"ok": True}) is True


def test_full_verify_system_ok_accepts_release_gate_only_failure() -> None:
    assert (
        full_verify_system_ok(
            {
                "ok": False,
                "incomplete": False,
                "failed_steps": [],
                "steps": [
                    {"name": "backend_unit_tests", "ok": True},
                    {"name": "frontend_build", "ok": True},
                ],
                "release_scorecard": {
                    "ok": True,
                    "ready": False,
                    "status": "attention",
                },
            }
        )
        is True
    )


def test_full_verify_system_ok_rejects_incomplete_report_even_when_legacy_ok_is_true() -> None:
    assert (
        full_verify_system_ok(
            {
                "ok": True,
                "incomplete": True,
                "steps": [
                    {"name": "backend_unit_tests", "ok": True},
                ],
            }
        )
        is False
    )


def test_full_verify_system_ok_accepts_incomplete_report_after_system_steps_complete() -> None:
    assert (
        full_verify_system_ok(
            {
                "ok": True,
                "incomplete": True,
                "system_steps_complete": True,
                "failed_steps": [],
                "steps": [
                    {"name": "backend_unit_tests", "ok": True},
                    {"name": "frontend_build", "ok": True},
                    {"name": "runtime_feedback_export_refresh", "ok": True},
                ],
            }
        )
        is True
    )


def test_full_verify_system_ok_rejects_failed_step_even_when_summary_ok_is_true() -> None:
    assert (
        full_verify_system_ok(
            {
                "summary": {"ok": True},
                "failed_steps": ["frontend_build"],
                "steps": [
                    {"name": "backend_unit_tests", "ok": True},
                    {"name": "frontend_build", "ok": False},
                ],
            }
        )
        is False
    )
