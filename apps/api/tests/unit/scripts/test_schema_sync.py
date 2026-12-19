"""前后端 schema 同步脚本测试。

覆盖 `check_schema_sync()` 对前端生成类型和后端模型契约是否同步的空差异判断。
不覆盖 OpenAPI 导出脚本本身或前端类型生成 CLI。
"""

from scripts.check_schema_sync import check_schema_sync


def test_frontend_api_types_are_in_sync_with_backend_models() -> None:
    assert check_schema_sync() == []
