"""``scripts.export_openapi`` 单元测试。

该脚本是 schema-sync 链路的关键工具：CI 用 ``--check`` 模式校验
``packages/contracts/openapi/openapi.json`` 与即时构建一致；本测试覆盖：

- 即时构建 → 序列化稳定（sort_keys + indent + ensure_ascii=False + 末尾换行）
- 写入文件 → 路径不存在自动创建父目录
- ``--check`` 与磁盘内容一致 exit 0
- ``--check`` drift 时 exit 1 并打印 diff 到 stderr
- ``--check`` 文件不存在 exit 2
- ``main()`` 默认导出 + 自定义 ``--output`` 路径
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from scripts import export_openapi


@pytest.fixture
def fake_schema() -> dict[str, Any]:
    """模拟 FastAPI ``app.openapi()`` 返回值，足够稳定且覆盖中文 description。"""
    return {
        "openapi": "3.1.0",
        "info": {"title": "InsightSQL", "version": "0.2.0"},
        "paths": {
            "/health": {
                "get": {
                    "summary": "健康检查",
                    "responses": {"200": {"description": "OK"}},
                }
            }
        },
        "components": {
            "schemas": {
                "HealthRead": {
                    "type": "object",
                    "properties": {"status": {"type": "string"}},
                }
            }
        },
    }


def test_serialize_is_deterministic_and_chinese_safe(fake_schema: dict[str, Any]) -> None:
    """同输入两次序列化结果完全一致，且中文不被 escape。"""
    rendered = export_openapi._serialize(fake_schema)
    again = export_openapi._serialize(fake_schema)
    assert rendered == again
    assert "健康检查" in rendered
    assert rendered.endswith("\n")
    # sort_keys 应该让 keys 字典序排列；info 在 components / openapi / paths 之后
    parsed = json.loads(rendered)
    assert list(parsed.keys()) == sorted(parsed.keys())


def test_export_writes_file_and_creates_missing_parents(
    tmp_path: Path, fake_schema: dict[str, Any]
) -> None:
    """``export()`` 应当 mkdir parents=True 自动创建父目录。"""
    target = tmp_path / "deeply" / "nested" / "openapi.json"
    with patch.object(export_openapi, "_build_schema", return_value=fake_schema):
        payload = export_openapi.export(target)

    assert target.exists()
    assert target.read_text(encoding="utf-8") == payload
    assert "健康检查" in payload


def test_check_returns_zero_when_disk_in_sync(
    tmp_path: Path, fake_schema: dict[str, Any]
) -> None:
    """tracked 文件与即时构建一致 → exit 0。"""
    target = tmp_path / "openapi.json"
    target.write_text(export_openapi._serialize(fake_schema), encoding="utf-8")

    with patch.object(export_openapi, "_build_schema", return_value=fake_schema):
        rc = export_openapi.check(target)
    assert rc == 0


def test_check_returns_one_with_diff_when_drift(
    tmp_path: Path, fake_schema: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    """tracked 文件与即时构建 drift → exit 1 + diff 写到 stderr。"""
    target = tmp_path / "openapi.json"
    stale_schema = {**fake_schema, "info": {"title": "InsightSQL", "version": "0.1.0"}}
    target.write_text(export_openapi._serialize(stale_schema), encoding="utf-8")

    with patch.object(export_openapi, "_build_schema", return_value=fake_schema):
        rc = export_openapi.check(target)
    assert rc == 1
    captured = capsys.readouterr()
    assert "drift" in captured.err
    # diff 至少应该提到 version 改变
    assert "0.1.0" in captured.err
    assert "0.2.0" in captured.err


def test_check_returns_two_when_tracked_file_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "openapi.json"
    rc = export_openapi.check(target)
    assert rc == 2
    captured = capsys.readouterr()
    assert "不存在" in captured.err


def test_main_export_writes_to_default_output(
    tmp_path: Path, fake_schema: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    target = tmp_path / "openapi.json"
    with patch.object(export_openapi, "_build_schema", return_value=fake_schema):
        rc = export_openapi.main(["--output", str(target)])
    assert rc == 0
    assert target.exists()
    out = capsys.readouterr().out
    assert str(target) in out
    assert "lines" in out and "bytes" in out


def test_main_check_routes_to_check_function(
    tmp_path: Path, fake_schema: dict[str, Any]
) -> None:
    target = tmp_path / "openapi.json"
    target.write_text(export_openapi._serialize(fake_schema), encoding="utf-8")
    with patch.object(export_openapi, "_build_schema", return_value=fake_schema):
        rc = export_openapi.main(["--check", "--output", str(target)])
    assert rc == 0


def test_build_schema_raises_when_app_returns_non_dict() -> None:
    """app.openapi() 返回非 dict 应当 fail-fast，不允许写出垃圾文件。"""
    from app.main import app

    with patch.object(app, "openapi", return_value="not a dict"):
        with pytest.raises(RuntimeError, match="non-dict"):
            export_openapi._build_schema()
