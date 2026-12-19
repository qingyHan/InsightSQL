"""运营归档包构建器脱敏测试。

职责边界：覆盖运营归档各类 JSON、Markdown 与二进制入口的统一密钥脱敏。
不覆盖：具体运营域路由、对象存储上传和下载鉴权。
"""

from __future__ import annotations

import json
import zipfile
from io import BytesIO
from types import SimpleNamespace
from typing import Any

from app.application.operations.archive_package_builder import (
    OperationalArchivePackageBuilder,
)


class FakeExportService:
    def __init__(self, raw_secret: str) -> None:
        self.raw_secret = raw_secret

    def build_archive_manifest(self, domain: str, briefing: Any, handoff: Any) -> dict[str, Any]:
        return {
            "domain": domain,
            "summary_items": [
                {"label": "provider_token", "value": self.raw_secret},
            ],
            "handoff": handoff,
        }

    def render_archive_readme(self, manifest: dict[str, Any]) -> str:
        return f"Archive README provider_token: {self.raw_secret}"

    def render_share_markdown(self, domain: str, briefing: Any, handoff: Any) -> str:
        return f"{domain} share Authorization=Bearer {self.raw_secret}"

    def render_briefing_markdown(self, domain: str, briefing: Any) -> str:
        return f"{domain} briefing token={self.raw_secret}"

    def render_handoff_markdown(self, domain: str, handoff: Any) -> str:
        return f"{domain} handoff retry token {self.raw_secret}"


def _archive_text_by_name(archive_bytes: bytes) -> dict[str, str]:
    with zipfile.ZipFile(BytesIO(archive_bytes)) as archive:
        return {
            name: archive.read(name).decode("utf-8")
            for name in archive.namelist()
        }


def test_operational_archive_package_builder_redacts_raw_secrets() -> None:
    raw_secret = "sk-operationalarchive123456"
    builder = OperationalArchivePackageBuilder(FakeExportService(raw_secret))

    archive_bytes = builder.build_operational_archive(
        domain="task_center",
        filename_prefix="task-center",
        briefing=SimpleNamespace(
            model_dump_json=lambda indent=2: json.dumps(
                {"provider_token": raw_secret},
                indent=indent,
            )
        ),
        handoff={
            "export_targets": [],
            "provider_token": raw_secret,
        },
        extra_json_entries={
            "extra.json": {"provider_token": raw_secret},
        },
        extra_bytes_entries={
            "extra.md": f"Authorization=Bearer {raw_secret}".encode(),
        },
    )

    text_by_name = _archive_text_by_name(archive_bytes)
    serialized_archive = "\n".join(text_by_name.values())

    assert raw_secret not in serialized_archive
    assert f"Bearer {raw_secret}" not in serialized_archive
    assert "[redacted:operational_archive_secret]" in serialized_archive
