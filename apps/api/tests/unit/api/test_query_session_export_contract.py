"""查询会话导出 OpenAPI 契约测试。

覆盖 query session 固定导出端点的响应 content 类型。
不覆盖实际导出内容生成、文件下载交互和运营域导出端点。
"""

from app.main import app

QUERY_SESSION_MARKDOWN_EXPORT_PATHS = (
    "/api/query-sessions/{session_id}/export/briefing.md",
    "/api/query-sessions/{session_id}/export/handoff.md",
    "/api/query-sessions/{session_id}/export/share.md",
)


def test_query_session_markdown_exports_have_text_contract() -> None:
    openapi = app.openapi()

    for path in QUERY_SESSION_MARKDOWN_EXPORT_PATHS:
        response = openapi["paths"][path]["get"]["responses"]["200"]
        markdown_content = response["content"]["text/markdown"]
        assert markdown_content["schema"] == {"type": "string"}


def test_query_session_binary_exports_have_binary_contract() -> None:
    openapi = app.openapi()

    expected_content_types = {
        "/api/query-sessions/{session_id}/export/pdf": "application/pdf",
        "/api/query-sessions/{session_id}/export/archive.zip": "application/zip",
    }
    for path, content_type in expected_content_types.items():
        response = openapi["paths"][path]["get"]["responses"]["200"]
        binary_content = response["content"][content_type]
        assert binary_content["schema"] == {"type": "string", "format": "binary"}


def test_query_session_archive_manifest_export_has_json_contract() -> None:
    openapi = app.openapi()
    response = openapi["paths"][
        "/api/query-sessions/{session_id}/export/archive-manifest"
    ]["get"]["responses"]["200"]

    json_content = response["content"]["application/json"]
    assert json_content["schema"] == {"type": "object"}
