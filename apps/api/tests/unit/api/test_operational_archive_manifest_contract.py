"""运营归档清单 OpenAPI 契约测试。

覆盖 system/runtime/task/training/delivery/access 六类运营归档清单的 JSON schema。
不覆盖实际归档文件生成、查询会话归档和前端下载交互。
"""

from app.main import app

OPERATIONAL_ARCHIVE_MANIFEST_PATHS = (
    "/api/access-control/export/archive-manifest",
    "/api/delivery-center/export/archive-manifest",
    "/api/runtime-feedback/export/archive-manifest",
    "/api/system-runtime/export/archive-manifest",
    "/api/tasks/export/archive-manifest",
    "/api/training-ops/export/archive-manifest",
)

OPERATIONAL_HANDOFF_EXPORT_SCHEMAS = {
    "/api/access-control/export/handoff": "AccessControlHandoffRead",
    "/api/delivery-center/export/handoff": "DeliveryCenterHandoffRead",
    "/api/runtime-feedback/export/handoff": "RuntimeFeedbackHandoffRead",
    "/api/system-runtime/export/handoff": "SystemRuntimeHandoffRead",
    "/api/tasks/export/handoff": "TaskCenterHandoffRead",
    "/api/training-ops/export/handoff": "TrainingOpsHandoffRead",
}

OPERATIONAL_MARKDOWN_EXPORT_PATHS = (
    "/api/access-control/export/briefing.md",
    "/api/access-control/export/handoff.md",
    "/api/access-control/export/share.md",
    "/api/delivery-center/export/briefing.md",
    "/api/delivery-center/export/handoff.md",
    "/api/delivery-center/export/share.md",
    "/api/runtime-feedback/export/briefing.md",
    "/api/runtime-feedback/export/handoff.md",
    "/api/runtime-feedback/export/share.md",
    "/api/system-runtime/export/briefing.md",
    "/api/system-runtime/export/handoff.md",
    "/api/system-runtime/export/share.md",
    "/api/tasks/export/briefing.md",
    "/api/tasks/export/handoff.md",
    "/api/tasks/export/share.md",
    "/api/training-ops/export/briefing.md",
    "/api/training-ops/export/handoff.md",
    "/api/training-ops/export/share.md",
    "/api/training-ops/export/{report_key}.md",
    "/api/system-runtime/export/startup-guide.md",
)

OPERATIONAL_ARCHIVE_ZIP_PATHS = (
    "/api/access-control/export/archive.zip",
    "/api/delivery-center/export/archive.zip",
    "/api/runtime-feedback/export/archive.zip",
    "/api/system-runtime/export/archive.zip",
    "/api/tasks/export/archive.zip",
    "/api/training-ops/export/archive.zip",
)

OPERATIONAL_DYNAMIC_ARTIFACT_EXPORT_PATHS = (
    "/api/runtime-feedback/export/{artifact_key}",
    "/api/training-ops/export/{report_key}",
)

OPERATIONAL_DYNAMIC_ARTIFACT_CONTENT_SCHEMAS = {
    "application/json": {"type": "object", "additionalProperties": True},
    "application/octet-stream": {"type": "string", "format": "binary"},
    "text/csv": {"type": "string"},
    "text/markdown": {"type": "string"},
}


def test_operational_archive_manifest_exports_have_json_schema_contract() -> None:
    openapi = app.openapi()
    schemas = openapi["components"]["schemas"]
    manifest_schema = schemas["OperationalArchiveManifestRead"]

    assert "recommended_commands" in manifest_schema["properties"]
    assert (
        manifest_schema["properties"]["recommended_commands"]["items"]["$ref"]
        == "#/components/schemas/OperationalRecommendedCommandRead"
    )

    for path in OPERATIONAL_ARCHIVE_MANIFEST_PATHS:
        response = openapi["paths"][path]["get"]["responses"]["200"]
        json_content = response["content"]["application/json"]
        assert json_content["schema"]["$ref"] == (
            "#/components/schemas/OperationalArchiveManifestRead"
        )


def test_operational_handoff_exports_have_json_schema_contract() -> None:
    openapi = app.openapi()

    for path, schema_name in OPERATIONAL_HANDOFF_EXPORT_SCHEMAS.items():
        response = openapi["paths"][path]["get"]["responses"]["200"]
        json_content = response["content"]["application/json"]
        assert json_content["schema"]["$ref"] == f"#/components/schemas/{schema_name}"


def test_operational_markdown_exports_have_text_contract() -> None:
    openapi = app.openapi()

    for path in OPERATIONAL_MARKDOWN_EXPORT_PATHS:
        response = openapi["paths"][path]["get"]["responses"]["200"]
        markdown_content = response["content"]["text/markdown"]
        assert markdown_content["schema"] == {"type": "string"}


def test_operational_archive_exports_have_zip_contract() -> None:
    openapi = app.openapi()

    for path in OPERATIONAL_ARCHIVE_ZIP_PATHS:
        response = openapi["paths"][path]["get"]["responses"]["200"]
        zip_content = response["content"]["application/zip"]
        assert zip_content["schema"] == {"type": "string", "format": "binary"}


def test_operational_dynamic_artifact_exports_have_download_contract() -> None:
    openapi = app.openapi()

    for path in OPERATIONAL_DYNAMIC_ARTIFACT_EXPORT_PATHS:
        response = openapi["paths"][path]["get"]["responses"]["200"]
        content = response["content"]
        for content_type, schema in OPERATIONAL_DYNAMIC_ARTIFACT_CONTENT_SCHEMAS.items():
            assert content[content_type]["schema"] == schema
