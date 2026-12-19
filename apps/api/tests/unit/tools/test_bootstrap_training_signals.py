"""bootstrap training signals 工具入口测试，覆盖环境配置中的数据库 URL 脱敏。"""

from __future__ import annotations

import json

from tools.dev import bootstrap_training_signals


def test_configure_environment_redacts_env_database_url(monkeypatch) -> None:
    monkeypatch.setenv(
        "INSIGHTSQL_SYSTEM_DATABASE_URL",
        "postgresql+psycopg://insightsql:raw-password@127.0.0.1:5432/insightsql",
    )

    configured = bootstrap_training_signals._configure_environment(
        system_db_mode="env",
        llm_backend="api",
    )

    serialized = json.dumps(configured, ensure_ascii=False)
    assert configured["system_database_url"] is None
    assert (
        configured["system_database_url_redacted"]
        == "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql"
    )
    assert "raw-password" not in serialized
