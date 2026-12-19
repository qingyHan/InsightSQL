"""查询命令数据源用途边界测试。

覆盖会话创建后数据源用途发生变化时，最终执行入口仍会重新检查并阻止原始输入源执行。
不覆盖问题理解、SQL 生成和真实数据库执行。
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.application.query.session_commands import QuerySessionCommandService
from app.core.errors import DomainError
from app.core.request_context import RequestContext
from app.models.enums import UserRole


def test_execute_prepared_session_rechecks_datasource_role() -> None:
    session = SimpleNamespace(id="session-1", datasource_id="datasource-1")
    datasource_service = SimpleNamespace(
        get=Mock(return_value=SimpleNamespace(options_json={"data_role": "source"}))
    )
    lifecycle_service = SimpleNamespace(get_session=Mock(return_value=session))
    semantic_service = SimpleNamespace(get_config=Mock())
    execution_orchestrator = SimpleNamespace(execute_prepared_session=AsyncMock())
    service = QuerySessionCommandService(
        datasource_service=datasource_service,
        semantic_service=semantic_service,
        lifecycle_service=lifecycle_service,
        projection_service=Mock(),
        audit_service=Mock(),
        analysis_orchestrator=Mock(),
        execution_orchestrator=execution_orchestrator,
        session_result_dataset_service=Mock(),
    )

    with pytest.raises(DomainError, match="已调整为原始输入源"):
        asyncio.run(
            service.execute_prepared_session(
                Mock(),
                session.id,
                RequestContext(user_id="admin", user_role=UserRole.ADMIN),
            )
        )

    semantic_service.get_config.assert_not_called()
    execution_orchestrator.execute_prepared_session.assert_not_awaited()
