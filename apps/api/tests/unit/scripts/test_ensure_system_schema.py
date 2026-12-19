"""系统库 schema 初始化脚本测试。

覆盖 ensure_system_schema 命令入口必须先创建基础表，再执行运行时 schema 完整性检查。
"""

from __future__ import annotations

import importlib
import json


def test_ensure_system_schema_script_bootstraps_base_schema_before_integrity(
    monkeypatch,
    capsys,
) -> None:
    module = importlib.import_module("scripts.ensure_system_schema")
    calls: list[tuple[str, object]] = []
    fake_engine = object()

    def fake_create_all(*, bind):
        calls.append(("create_all", bind))

    def fake_ensure_system_schema_integrity(*, db_engine, force_create):
        calls.append(("integrity", db_engine))
        assert force_create is True
        return {
            "created": ["query_session_feedback"],
            "mode": "forced",
        }

    monkeypatch.setattr(module, "engine", fake_engine)
    monkeypatch.setattr(module.Base.metadata, "create_all", fake_create_all)
    monkeypatch.setattr(
        module,
        "ensure_system_schema_integrity",
        fake_ensure_system_schema_integrity,
    )

    module.main()

    assert calls == [
        ("create_all", fake_engine),
        ("integrity", fake_engine),
    ]
    assert json.loads(capsys.readouterr().out) == {
        "created": ["query_session_feedback"],
        "mode": "forced",
    }
