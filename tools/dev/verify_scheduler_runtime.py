"""验证 scheduler runtime 状态，覆盖 system-runtime briefing 端点。"""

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


def main() -> int:
    ok, payload = fetch_json(
        "http://127.0.0.1:8000/api/system-runtime/briefing",
        headers={"X-User-Id": "demo-admin", "X-User-Role": "admin"},
    )
    if not ok:
        print(
            json.dumps(
                {
                    "ok": False,
                    "summary": "无法获取 system runtime briefing，调度器运行态校验失败。",
                    "error": payload,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    metrics = payload.get("metrics", {}) if isinstance(payload, dict) else {}
    scheduler_enabled = metrics.get("scheduler_enabled") is True
    scheduler_running = metrics.get("scheduler_running") is True
    configured_backend = metrics.get("scheduler_configured_backend")
    active_backend = metrics.get("scheduler_active_backend")
    total_failure_count = metrics.get("scheduler_total_failure_count")
    last_error = metrics.get("scheduler_last_error")

    if scheduler_running:
        summary = (
            f"调度器运行态验证通过，当前配置 {configured_backend}，实际生效 {active_backend}，"
            f"累计失败 {total_failure_count or 0} 次。"
        )
    elif scheduler_enabled:
        summary = (
            f"调度器已启用但当前未处于运行态，当前配置 {configured_backend}，实际生效 {active_backend}。"
        )
    else:
        summary = "调度器当前未启用，无法通过运行态校验。"

    report = {
        "ok": scheduler_running,
        "summary": summary,
        "scheduler": {
            "enabled": scheduler_enabled,
            "configured_backend": configured_backend,
            "active_backend": active_backend,
            "running": scheduler_running,
            "poll_seconds": metrics.get("scheduler_poll_seconds"),
            "total_tick_count": metrics.get("scheduler_total_tick_count"),
            "total_dispatch_count": metrics.get("scheduler_total_dispatch_count"),
            "total_failure_count": total_failure_count,
            "last_tick_duration_ms": metrics.get("scheduler_last_tick_duration_ms"),
            "last_rule_scan_count": metrics.get("scheduler_last_rule_scan_count"),
            "last_dispatch_rule_count": metrics.get("scheduler_last_dispatch_rule_count"),
            "last_failure_count": metrics.get("scheduler_last_failure_count"),
            "last_failed_rule_id": metrics.get("scheduler_last_failed_rule_id"),
            "last_error": last_error,
            "last_error_at": metrics.get("scheduler_last_error_at"),
        },
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if scheduler_running else 1


if __name__ == "__main__":
    raise SystemExit(main())
