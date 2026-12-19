from __future__ import annotations

from app.models.db import BackgroundTaskModel
from app.models.enums import BackgroundTaskStatus


def normalize_background_task_error_message(task: BackgroundTaskModel) -> str | None:
    error_message = str(task.error_message or "").strip()
    if error_message:
        return error_message
    if task.status != BackgroundTaskStatus.FAILED.value:
        return None
    result_payload = task.result_json or {}
    submit_payload = task.payload_json or {}
    for container in (result_payload, submit_payload):
        for key in ("error_message", "message", "error"):
            value = container.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return "已归档失败任务未记录错误详情，请结合会话与审计日志复盘。"
