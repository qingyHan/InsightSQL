"""验证本地 InsightSQL 运行栈，覆盖 health、前端、LLM、runtime 和 session 端点。"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

REQUEST_TIMEOUT_SECONDS = 10


def fetch_json(url: str, headers: dict[str, str] | None = None) -> tuple[bool, dict]:
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = response.read().decode("utf-8")
            return True, json.loads(payload) if payload else {}
    except (TimeoutError, urllib.error.URLError, json.JSONDecodeError) as exc:
        return False, {"message": str(exc)}


def fetch_text(url: str) -> tuple[bool, str]:
    request = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return True, response.read().decode("utf-8", errors="ignore")
    except (TimeoutError, urllib.error.URLError) as exc:
        return False, str(exc)


def build_runtime_stack_payload(
    *,
    backend_ok: bool,
    backend_payload: dict,
    frontend_ok: bool,
    frontend_payload: str,
    llm_ok: bool,
    llm_payload: dict,
    runtime_ok: bool,
    runtime_payload: dict,
    session_ok: bool,
    session_payload,
) -> dict:
    session_summary: dict[str, object]
    if session_ok and isinstance(session_payload, list):
        latest = session_payload[0] if session_payload else None
        session_summary = {
            "session_count": len(session_payload),
            "latest_session": {
                "id": latest.get("id"),
                "status": latest.get("status"),
                "approval_status": latest.get("approval_status"),
                "datasource_id": latest.get("datasource_id"),
                "provider": (latest.get("understanding_trace") or {}).get("provider"),
                "model": (latest.get("understanding_trace") or {}).get("model"),
            }
            if isinstance(latest, dict)
            else None,
        }
    else:
        session_summary = session_payload

    event_broker_metrics = runtime_payload.get("metrics", {}) if runtime_ok and isinstance(runtime_payload, dict) else {}
    event_broker_summary = {
        "configured_backend": event_broker_metrics.get("event_broker_configured_backend"),
        "active_backend": event_broker_metrics.get("event_broker_active_backend"),
        "supports_multi_instance": event_broker_metrics.get("event_broker_supports_multi_instance"),
        "failure_count": event_broker_metrics.get("event_broker_failure_count"),
        "last_error": event_broker_metrics.get("event_broker_last_error"),
    }
    scheduler_summary = {
        "enabled": event_broker_metrics.get("scheduler_enabled"),
        "configured_backend": event_broker_metrics.get("scheduler_configured_backend"),
        "active_backend": event_broker_metrics.get("scheduler_active_backend"),
        "running": event_broker_metrics.get("scheduler_running"),
        "total_failure_count": event_broker_metrics.get("scheduler_total_failure_count"),
        "last_error": event_broker_metrics.get("scheduler_last_error"),
    }

    llm_backend_mode = str(llm_payload.get("backend_mode") or "") if llm_ok and isinstance(llm_payload, dict) else ""
    local_llm_runtime_required = llm_backend_mode in {"local", "local_api", "local_hybrid_api"}
    local_llm_reachable = bool(llm_payload.get("reachable")) if llm_ok and isinstance(llm_payload, dict) else False
    local_llm_status_ok = llm_ok and (not local_llm_runtime_required or local_llm_reachable)
    event_broker_multi_instance_ok = (
        event_broker_summary["configured_backend"] in {"auto", "redis"}
        and event_broker_summary["active_backend"] == "redis"
        and event_broker_summary["supports_multi_instance"] is True
        and not event_broker_summary["last_error"]
    )

    summary = {
        "backend_health_ok": backend_ok,
        "frontend_ok": frontend_ok and "InsightSQL" in frontend_payload,
        "local_llm_status_ok": local_llm_status_ok,
        "system_runtime_ok": runtime_ok,
        "session_api_ok": session_ok,
        "event_broker_multi_instance_ok": event_broker_multi_instance_ok,
        "scheduler_ok": scheduler_summary["running"] is True,
    }
    return {
        "summary": summary,
        "backend": backend_payload,
        "frontend": {"title_detected": "InsightSQL" in frontend_payload, "sample": frontend_payload[:120]},
        "local_llm": {
            **(llm_payload if isinstance(llm_payload, dict) else {}),
            "runtime_required": local_llm_runtime_required,
        },
        "system_runtime": {
            "current_stage": runtime_payload.get("current_stage") if runtime_ok and isinstance(runtime_payload, dict) else None,
            "event_broker": event_broker_summary,
            "scheduler": scheduler_summary,
        },
        "session_api": session_summary,
    }


def main() -> None:
    backend_ok, backend_payload = fetch_json("http://127.0.0.1:8000/health")
    frontend_ok, frontend_payload = fetch_text("http://127.0.0.1:5173")
    llm_ok, llm_payload = fetch_json(
        "http://127.0.0.1:8000/api/local-llm/status",
        headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
    )
    runtime_ok, runtime_payload = fetch_json(
        "http://127.0.0.1:8000/api/system-runtime/briefing",
        headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
    )
    session_ok, session_payload = fetch_json(
        "http://127.0.0.1:8000/api/query-sessions",
        headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
    )
    payload = build_runtime_stack_payload(
        backend_ok=backend_ok,
        backend_payload=backend_payload,
        frontend_ok=frontend_ok,
        frontend_payload=frontend_payload,
        llm_ok=llm_ok,
        llm_payload=llm_payload,
        runtime_ok=runtime_ok,
        runtime_payload=runtime_payload,
        session_ok=session_ok,
        session_payload=session_payload,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
