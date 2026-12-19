"""execution application 执行服务测试。

覆盖 statement timeout、结果截断、跨步骤依赖 contract drift 和 graph signature drift 识别。
不覆盖真实外部数据库驱动的全量集成行为。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from app.application.execution.service import ExecutionService
from app.core.errors import DomainError
from app.models.enums import ExecutionErrorType
from app.models.observability_schemas import SafetyDecisionRead
from app.models.schemas import SemanticConfig, SqlDraft, SqlDraftStep


class FakeRow:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._mapping = payload


class FakeResult:
    def __init__(self, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
        self._rows = [FakeRow(row) for row in rows]
        self._columns = columns or (list(rows[0].keys()) if rows else [])
        self._cursor = 0

    def keys(self) -> list[str]:
        return self._columns

    def fetchall(self) -> list[FakeRow]:
        return self._rows

    def fetchmany(self, size: int) -> list[FakeRow]:
        start = self._cursor
        end = min(start + size, len(self._rows))
        self._cursor = end
        return self._rows[start:end]


class FakeConnection:
    def __init__(self, rows: list[dict[str, Any]] | None = None) -> None:
        self.executed: list[tuple[str, dict[str, Any]]] = []
        self.rows = rows or [{"门店": "朝阳店", "营收": 100.0}]

    def __enter__(self) -> FakeConnection:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:  # type: ignore[no-untyped-def]
        return False

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> FakeResult:
        sql = getattr(statement, "text", str(statement))
        payload = params or {}
        self.executed.append((sql, payload))
        normalized = sql.strip().lower()
        if normalized.startswith("select"):
            return FakeResult(self.rows)
        return FakeResult([], columns=[])


class FakeEngine:
    def __init__(self, connection: FakeConnection) -> None:
        self.connection = connection
        self.dispose_count = 0

    def connect(self) -> FakeConnection:
        return self.connection

    def dispose(self) -> None:
        self.dispose_count += 1


def build_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT store_name AS 门店, 100 AS 营收",
                rationale="返回门店营收",
            )
        ],
    )


def build_share_of_total_dependency_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="返回门店营收",
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="",
                rationale="按贡献占比汇总",
                execution_mode="derived",
                derived_spec={
                    "operation": "share_of_total",
                    "source_step_id": "main",
                    "dimension_field": "品类",
                    "metric_field": "营收",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "drilldown_1",
                            "role": "source",
                            "binding_dimension": "品类",
                        }
                    ],
                },
            ),
        ],
    )


def build_compare_dependency_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT '朝阳店' AS 门店, 80 AS 营收",
                rationale="对比结果",
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="",
                rationale="变化拆解",
                execution_mode="derived",
                derived_spec={
                    "operation": "compare_datasets",
                    "current_step_id": "main",
                    "baseline_step_id": "comparison",
                    "dimension_field": "门店",
                    "metric_field": "营收",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "current",
                            "binding_dimension": "门店",
                        },
                        {
                            "source_step_id": "comparison",
                            "role": "baseline",
                            "binding_dimension": "渠道",
                        },
                    ],
                },
            ),
        ],
    )


def build_share_of_total_cross_step_input_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="返回门店营收",
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="",
                rationale="按贡献占比汇总",
                execution_mode="derived",
                derived_spec={
                    "operation": "share_of_total",
                    "source_step_id": "main",
                    "dimension_field": "门店",
                    "metric_field": "营收",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "source",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "aggregate_missing",
                            "node_type": "step_output",
                            "source_step_id": "aggregate_missing",
                            "role": "source",
                            "binding_dimension": "门店",
                        }
                    ],
                },
            ),
        ],
    )


def build_sql_step_cross_step_input_missing_source_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT '朝阳店' AS 门店, 80 AS 营收",
                rationale="对比结果",
                derived_spec={
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "baseline",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "aggregate_missing",
                            "node_type": "group_by",
                            "source_step_id": "aggregate_1",
                        }
                    ],
                },
            ),
        ],
    )


def build_sql_step_cross_step_input_contract_mismatch_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT '朝阳店' AS 门店, 80 AS 营收",
                rationale="对比结果",
            ),
            SqlDraftStep(
                step_id="comparison_rollup_1",
                sql="SELECT '朝阳店' AS 门店, 20 AS 变化值",
                rationale="环比聚合",
                derived_spec={
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "baseline",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "comparison_limit",
                            "node_type": "limit",
                            "source_step_id": "comparison",
                        }
                    ],
                },
            ),
        ],
    )


def build_sql_step_graph_signature_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
                derived_spec={
                    "compiled_terminal_node_type": "aggregate",
                    "compiled_post_node_chain": [
                        {"node_type": "sort"},
                        {"node_type": "limit"},
                    ],
                    "compiled_step_graph_signature": "terminal=aggregate | post=limit",
                },
            )
        ],
    )


def build_derived_source_step_graph_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
                execution_mode="sql",
                derived_spec={
                    "compiled_terminal_node_type": "limit",
                    "compiled_post_node_chain": [
                        {"node_type": "sort"},
                        {"node_type": "limit"},
                    ],
                    "compiled_step_graph_signature": "terminal=limit | post=sort -> limit",
                },
            ),
            SqlDraftStep(
                step_id="aggregate_1",
                sql="",
                rationale="按贡献占比汇总",
                execution_mode="derived",
                derived_spec={
                    "operation": "share_of_total",
                    "source_step_id": "main",
                    "dimension_field": "门店",
                    "metric_field": "营收",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "source",
                            "binding_dimension": "门店",
                        }
                    ],
                    "compiled_source_step_graph_contracts": [
                        {
                            "source_step_id": "main",
                            "role": "source",
                            "binding_dimension": "门店",
                            "step_graph_signature": "terminal=aggregate | post=limit",
                        }
                    ],
                    "compiled_source_step_graph_signature": "main[source:门店]=>terminal=aggregate | post=limit",
                },
            ),
        ],
    )


def build_sql_step_source_step_graph_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
                execution_mode="sql",
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_terminal_node_type": "group_by",
                    "compiled_step_graph_signature": "terminal=group_by",
                },
            ),
            SqlDraftStep(
                step_id="comparison",
                sql="SELECT '朝阳店' AS 门店, 80 AS 营收",
                rationale="对比结果",
                execution_mode="sql",
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_terminal_node_type": "compare",
                    "compiled_dependency_contract": [
                        {
                            "source_step_id": "main",
                            "role": "baseline",
                        }
                    ],
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "aggregate_main",
                            "node_type": "group_by",
                            "source_step_id": "main",
                        }
                    ],
                    "compiled_source_step_graph_contracts": [
                        {
                            "source_step_id": "main",
                            "role": "baseline",
                            "step_graph_signature": "terminal=aggregate",
                        }
                    ],
                    "compiled_source_step_graph_signature": "main[baseline]=>terminal=aggregate",
                    "compiled_step_graph_signature": "terminal=compare | deps=main[baseline] | xstep=aggregate_main[group_by@main]",
                },
            ),
        ],
    )


def build_sql_step_plan_segment_drift_draft() -> SqlDraft:
    return SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT '朝阳店' AS 门店, 100 AS 营收",
                rationale="当前结果",
                execution_mode="sql",
                derived_spec={
                    "source": "logical_plan_compiler",
                    "compiled_terminal_node_type": "group_by",
                    "compiled_cross_step_input_nodes": [
                        {
                            "node_id": "seed_main",
                            "node_type": "step_output",
                            "source_step_id": "seed",
                        }
                    ],
                    "compiled_plan_segment": {
                        "segment_kind": "logical_sql_step",
                        "step_id": "main",
                        "terminal_node_id": "aggregate_main",
                        "terminal_node_type": "group_by",
                        "segment_node_ids": ["scan_main", "aggregate_main"],
                        "cross_step_input_node_ids": ["wrong_seed_main"],
                        "source_step_ids": [],
                        "segment_signature": (
                            "main | group_by | segment=scan_main -> aggregate_main | xstep=wrong_seed_main"
                        ),
                    },
                    "compiled_step_graph_signature": "terminal=group_by | xstep=seed_main[step_output@seed]",
                },
            )
        ],
    )


def test_execution_service_adapts_safety_decisions_to_read_models() -> None:
    raw_decisions = [
        {
            "decision": "allow",
            "reason": "SQL passed safety checks",
            "policy": "sql_safety",
            "visible_to_user": False,
            "risk_level": "low",
            "rule_version": "2026-07",
        }
    ]

    decisions = ExecutionService._to_safety_decision_reads(raw_decisions)

    assert all(isinstance(item, SafetyDecisionRead) for item in decisions)
    assert [item.model_dump(mode="json") for item in decisions] == raw_decisions


def test_execution_service_applies_postgresql_statement_timeout() -> None:
    service = ExecutionService()
    original_timeout = service.settings.default_query_timeout_seconds
    service.settings.default_query_timeout_seconds = 12
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    try:
        datasource = SimpleNamespace(id="pg-ds", db_type="postgresql", database_name="demo")
        result = service.execute(datasource, SemanticConfig(), build_draft())

        assert result.status == "success"
        executed_sql = [item[0] for item in fake_connection.executed]
        assert executed_sql[0] == "SET statement_timeout = :timeout_ms"
        assert fake_connection.executed[0][1]["timeout_ms"] == 12000
        assert any(sql.strip().lower().startswith("select") for sql in executed_sql)
        assert executed_sql[-1] == "RESET statement_timeout"
    finally:
        service.settings.default_query_timeout_seconds = original_timeout


def test_execution_service_skips_sqlite_statement_timeout_but_disposes_engine() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    result = service.execute(datasource, SemanticConfig(), build_draft())

    assert result.status == "success"
    executed_sql = [item[0] for item in fake_connection.executed]
    assert all("statement_timeout" not in sql for sql in executed_sql)
    assert all("max_execution_time" not in sql for sql in executed_sql)
    assert fake_engine.dispose_count == 1


def test_execution_service_truncates_large_result_sets() -> None:
    service = ExecutionService()
    original_max_rows = service.settings.max_rows
    service.settings.max_rows = 2
    fake_connection = FakeConnection(
        rows=[
            {"门店": "朝阳店", "营收": 100.0},
            {"门店": "海淀店", "营收": 90.0},
            {"门店": "通州店", "营收": 80.0},
        ]
    )
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    try:
        datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
        result = service.execute(datasource, SemanticConfig(), build_draft())

        assert result.status == "success"
        assert result.datasets[0].row_count == 2
        assert len(result.datasets[0].rows) == 2
        assert any("结果已截断至 2 行" in warning for warning in result.warnings)
    finally:
        service.settings.max_rows = original_max_rows


def test_execution_service_preserves_safety_decision_on_blocked_sql() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]
    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    semantic = SemanticConfig.model_validate(
        {
            "metrics": [
                {
                    "name": "营收",
                    "expression": "SUM(order_amount)",
                    "source_table": "sales_orders",
                }
            ],
            "sensitive_fields": [
                {"table": "sales_orders", "field": "customer_phone", "access": "deny"}
            ],
        }
    )
    draft = SqlDraft(
        approval_required=False,
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT customer_phone FROM sales_orders LIMIT 50",
                rationale="查看客户手机号",
            )
        ],
    )

    response = None
    try:
        service.execute(datasource, semantic, draft)
    except DomainError as exc:
        response = exc

    assert response is not None
    assert response.status_code == 400
    assert response.detail["safety_decisions"] == [
        {
            "decision": "block",
            "reason": "查询命中了敏感字段 customer_phone，默认不允许访问",
            "policy": "sensitive_field",
            "visible_to_user": True,
            "risk_level": "high",
            "blocked_fields": [
                {"table": "sales_orders", "field": "customer_phone", "access": "deny"}
            ],
            "remediation": "请移除敏感字段 customer_phone，或在语义层为该字段配置脱敏访问策略。",
        }
    ]


def test_execution_service_detects_share_of_total_dependency_contract_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    try:
        service.execute(datasource, SemanticConfig(), build_share_of_total_dependency_drift_draft())
    except DomainError as exc:
        detail = exc.detail
        assert exc.status_code == 400
        assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        assert detail["failed_step_id"] == "aggregate_1"
        assert "运行时依赖合同漂移" in detail["message"]
        assert "compiled_dependency_contract" in detail["message"]
        return
    raise AssertionError("expected execution to fail with dependency contract drift")


def test_execution_service_detects_compare_dataset_dependency_contract_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    try:
        service.execute(datasource, SemanticConfig(), build_compare_dependency_drift_draft())
    except DomainError as exc:
        detail = exc.detail
        assert exc.status_code == 400
        assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        assert detail["failed_step_id"] == "comparison_rollup_1"
        assert "binding_dimension" in detail["message"] or "dimension_field" in detail["message"]
        assert "comparison[baseline]:渠道" in detail["message"]
        return
    raise AssertionError(
        "expected compare_datasets execution to fail with dependency contract drift"
    )


def test_execution_service_detects_share_of_total_cross_step_input_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    try:
        service.execute(
            datasource, SemanticConfig(), build_share_of_total_cross_step_input_drift_draft()
        )
    except DomainError as exc:
        detail = exc.detail
        assert exc.status_code == 400
        assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        assert detail["failed_step_id"] == "aggregate_1"
        assert "跨步骤输入图" in detail["message"]
        assert "aggregate_missing" in detail["message"]
        assert "compiled_cross_step_input_nodes" in detail["message"]
        return
    raise AssertionError("expected derived step execution to fail with cross-step input drift")


def test_execution_service_detects_sql_step_cross_step_input_missing_source() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    try:
        service.execute(
            datasource, SemanticConfig(), build_sql_step_cross_step_input_missing_source_draft()
        )
    except DomainError as exc:
        detail = exc.detail
        assert exc.status_code == 400
        assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        assert detail["failed_step_id"] == "comparison"
        assert "跨步骤输入图" in detail["message"]
        assert "aggregate_1" in detail["message"]
        assert "compiled_cross_step_input_nodes" in detail["message"]
        return
    raise AssertionError("expected sql step execution to fail with cross-step input drift")


def test_execution_service_detects_sql_step_cross_step_input_contract_mismatch() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    try:
        service.execute(
            datasource, SemanticConfig(), build_sql_step_cross_step_input_contract_mismatch_draft()
        )
    except DomainError as exc:
        detail = exc.detail
        assert exc.status_code == 400
        assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        assert detail["failed_step_id"] == "comparison_rollup_1"
        assert "未出现在 compiled_dependency_contract" in detail["message"]
        assert "comparison" in detail["message"]
        return
    raise AssertionError(
        "expected sql step execution to fail with cross-step input contract mismatch"
    )


def test_execution_service_detects_sql_step_graph_signature_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    try:
        service.execute(datasource, SemanticConfig(), build_sql_step_graph_signature_drift_draft())
    except DomainError as exc:
        detail = exc.detail
        assert exc.status_code == 400
        assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        assert detail["failed_step_id"] == "main"
        assert "step graph" in detail["message"]
        assert "compiled_step_graph_signature" in detail["message"]
    assert (
        "expected_step_graph_signature=terminal=aggregate | post=sort -> limit" in detail["message"]
    )


def test_execution_service_detects_derived_source_step_graph_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    response = None
    try:
        service.execute(datasource, SemanticConfig(), build_derived_source_step_graph_drift_draft())
    except DomainError as exc:
        response = exc

    assert response is not None
    assert response.status_code == 400
    detail = response.detail
    assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
    assert detail["failed_step_id"] == "aggregate_1"
    assert "上游 step graph 合同" in detail["message"]
    assert "期望 terminal=aggregate | post=limit" in detail["message"]
    assert "实际 terminal=limit | post=sort -> limit" in detail["message"]


def test_execution_service_detects_sql_step_source_step_graph_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    response = None
    try:
        service.execute(
            datasource, SemanticConfig(), build_sql_step_source_step_graph_drift_draft()
        )
    except DomainError as exc:
        response = exc

    assert response is not None
    assert response.status_code == 400
    detail = response.detail
    assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
    assert detail["failed_step_id"] == "comparison"
    assert "上游 step graph 合同" in detail["message"]
    assert "期望 terminal=aggregate" in detail["message"]
    assert "实际 terminal=group_by" in detail["message"]


def test_execution_service_detects_sql_step_plan_segment_drift() -> None:
    service = ExecutionService()
    fake_connection = FakeConnection()
    fake_engine = FakeEngine(fake_connection)
    service.external_db.get_engine = lambda datasource: fake_engine  # type: ignore[assignment]

    datasource = SimpleNamespace(id="sqlite-ds", db_type="sqlite", database_name="demo.sqlite")
    response = None
    try:
        service.execute(datasource, SemanticConfig(), build_sql_step_plan_segment_drift_draft())
    except DomainError as exc:
        response = exc

    assert response is not None
    assert response.status_code == 400
    detail = response.detail
    assert detail["error_type"] == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
    assert detail["failed_step_id"] == "main"
    assert "计划片段" in detail["message"]
    assert "compiled_plan_segment" in detail["message"]
    assert "wrong_seed_main" in detail["message"]
