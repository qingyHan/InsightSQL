"""交付中心归档构建测试。

职责边界：覆盖交付中心归档 JSON/manifest payload 与文本报告成员的人读化、敏感诊断脱敏。
不覆盖：真实文件系统归档打包、API 下载路由、前端展示和二进制报告内容。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from app.application.delivery_center.builder import _archive_json_bytes, _archive_report_bytes


def test_archive_json_bytes_redacts_raw_model_provider_secrets() -> None:
    raw_secret = "sk-deliverysecret123456"
    archive_bytes = _archive_json_bytes(
        {
            "provider_token": raw_secret,
            "message": (
                "remote API preflight failed with Authorization="
                f"Bearer {raw_secret}; retry token {raw_secret}"
            ),
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_message": (
                "provider said balance low"
            ),
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured": True,
            "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable": False,
        }
    )

    payload = json.loads(archive_bytes.decode("utf-8"))
    serialized_payload = json.dumps(payload, ensure_ascii=False)

    assert payload[
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured"
    ] is True
    assert payload[
        "release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable"
    ] is False
    assert raw_secret not in serialized_payload
    assert "Bearer sk-deliverysecret" not in serialized_payload
    assert "remote_api_error_message" not in serialized_payload
    assert "[redacted:delivery_center_secret]" in serialized_payload


def test_archive_report_bytes_redacts_text_report_secrets() -> None:
    raw_secret = "sk-deliveryreportsecret123456"

    class FakeArtifactStore:
        def read_bytes(self, _path: Path) -> bytes:
            return (
                "# Release Scorecard\n"
                "远程 API chat completions 预检失败：HTTP 403，"
                f"Authorization=Bearer {raw_secret}; retry token {raw_secret}。"
            ).encode()

    archive_bytes = _archive_report_bytes(
        SimpleNamespace(training_artifact_store=FakeArtifactStore()),
        Path("release-scorecard-latest.md"),
    )
    text = archive_bytes.decode("utf-8")

    assert raw_secret not in text
    assert "Bearer sk-deliveryreportsecret" not in text
    assert "chat completions" not in text
    assert "远程 API 对话补全预检失败：HTTP 403" in text
    assert "[redacted:delivery_center_secret]" in text
