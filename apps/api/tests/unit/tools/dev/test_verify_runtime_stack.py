"""运行栈验证工具测试。

覆盖 runtime stack 汇总 payload 对 backend/frontend/local LLM/runtime/session 状态的判定。
不覆盖真实 HTTP 探测、进程启动或本地 LLM 服务可达性。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[6] / "tools" / "dev" / "verify_runtime_stack.py"
SPEC = importlib.util.spec_from_file_location("verify_runtime_stack", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("无法加载 verify_runtime_stack.py")
VERIFY_RUNTIME_STACK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(VERIFY_RUNTIME_STACK)
build_runtime_stack_payload = VERIFY_RUNTIME_STACK.build_runtime_stack_payload


def test_verify_runtime_stack_marks_local_llm_unhealthy_when_runtime_requires_it() -> None:
    payload = build_runtime_stack_payload(
        backend_ok=True,
        backend_payload={"app": "InsightSQL"},
        frontend_ok=True,
        frontend_payload="<title>InsightSQL</title>",
        llm_ok=True,
        llm_payload={
            "backend_mode": "local_hybrid_api",
            "reachable": False,
        },
        runtime_ok=True,
        runtime_payload={"metrics": {}},
        session_ok=True,
        session_payload=[],
    )

    assert payload["summary"]["local_llm_status_ok"] is False
    assert payload["local_llm"]["runtime_required"] is True


def test_verify_runtime_stack_allows_local_llm_to_be_optional_in_heuristic_mode() -> None:
    payload = build_runtime_stack_payload(
        backend_ok=True,
        backend_payload={"app": "InsightSQL"},
        frontend_ok=True,
        frontend_payload="<title>InsightSQL</title>",
        llm_ok=True,
        llm_payload={
            "backend_mode": "heuristic",
            "reachable": False,
        },
        runtime_ok=True,
        runtime_payload={"metrics": {}},
        session_ok=True,
        session_payload=[],
    )

    assert payload["summary"]["local_llm_status_ok"] is True
    assert payload["local_llm"]["runtime_required"] is False


def test_verify_runtime_stack_requires_redis_multi_instance_without_last_error() -> None:
    payload = build_runtime_stack_payload(
        backend_ok=True,
        backend_payload={"app": "InsightSQL"},
        frontend_ok=True,
        frontend_payload="<title>InsightSQL</title>",
        llm_ok=True,
        llm_payload={
            "backend_mode": "heuristic",
            "reachable": False,
        },
        runtime_ok=True,
        runtime_payload={
            "metrics": {
                "event_broker_configured_backend": "auto",
                "event_broker_active_backend": "redis",
                "event_broker_supports_multi_instance": True,
                "event_broker_failure_count": 1,
                "event_broker_last_error": "temporary failure",
                "scheduler_running": True,
            }
        },
        session_ok=True,
        session_payload=[],
    )

    assert payload["summary"]["event_broker_multi_instance_ok"] is False
