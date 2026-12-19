"""访问控制归档脱敏测试。

职责边界：覆盖访问控制归档内结构化与文本证据的密钥脱敏。
不覆盖：访问控制 API、真实文件持久化和权限判定。
"""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

from app.application.access_control.builder import build_access_control_archive
from app.models.operation_schemas import (
    AccessControlBriefingRead,
    AccessControlHandoffEvidenceSummaryRead,
    AccessControlHandoffRead,
    AccessControlSummaryRead,
)


class FakeExportService:
    def __init__(self, raw_secret: str) -> None:
        self.raw_secret = raw_secret

    def render_share_markdown(self, domain: str, briefing: Any, handoff: Any) -> str:
        return f"{domain} share Authorization=Bearer {self.raw_secret}"

    def build_archive_manifest(self, domain: str, briefing: Any, handoff: Any) -> dict[str, Any]:
        return {
            "domain": domain,
            "provider_token": self.raw_secret,
        }

    def render_archive_readme(self, manifest: dict[str, Any]) -> str:
        return f"README provider_token: {self.raw_secret}"

    def render_briefing_markdown(self, domain: str, briefing: Any) -> str:
        return f"{domain} briefing token={self.raw_secret}"

    def render_handoff_markdown(self, domain: str, handoff: Any) -> str:
        return f"{domain} handoff token={self.raw_secret}"


def _archive_text(archive_bytes: bytes) -> str:
    with zipfile.ZipFile(BytesIO(archive_bytes)) as archive:
        return "\n".join(
            archive.read(name).decode("utf-8", errors="ignore")
            for name in archive.namelist()
        )


def test_access_control_archive_redacts_raw_secrets() -> None:
    raw_secret = "sk-accesscontrolarchive123456"
    now = datetime.now(UTC)
    briefing = AccessControlBriefingRead(
        exported_at=now,
        current_stage="attention",
        metrics={"provider_token": raw_secret},
    )
    handoff = AccessControlHandoffRead(
        exported_at=now,
        briefing=briefing,
        evidence_summary=AccessControlHandoffEvidenceSummaryRead(
            provider_token=raw_secret,
        ),
    )
    summary = AccessControlSummaryRead(
        exported_at=now,
        overview={"provider_token": raw_secret},
    )

    archive_bytes = build_access_control_archive(
        dependencies=type(
            "Dependencies",
            (),
            {"operational_export_service": FakeExportService(raw_secret)},
        )(),
        summary=summary,
        briefing=briefing,
        handoff=handoff,
    )

    serialized_archive = _archive_text(archive_bytes)

    assert raw_secret not in serialized_archive
    assert f"Bearer {raw_secret}" not in serialized_archive
    assert "[redacted:access_control_archive_secret]" in serialized_archive
