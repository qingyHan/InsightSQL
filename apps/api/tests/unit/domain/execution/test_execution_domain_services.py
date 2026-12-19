"""执行领域服务测试。

覆盖派生数据集执行、依赖契约校验、运行时绑定、错误分类和 precheck drift。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.domain.execution import (
    DependencyContractDriftError,
    DerivedDatasetExecutor,
    ExecutionContractValidator,
    ExecutionErrorClassifier,
    ExecutionPrecheckPolicy,
    RuntimeBindingRenderer,
)
from app.models.enums import ExecutionErrorType
from app.models.schemas import (
    ExecutionDataset,
    LogicalPlan,
    QueryPlan,
    RuntimeBinding,
    SqlDraft,
    SqlDraftStep,
)


def _dataset(step_id: str, rows: list[dict[str, object]]) -> ExecutionDataset:
    return ExecutionDataset(
        step_id=step_id,
        title=step_id,
        columns=list(rows[0].keys()) if rows else ["门店", "营收"],
        rows=rows,
        row_count=len(rows),
    )


def test_derived_dataset_executor_calculates_share_of_total_with_residual() -> None:
    executor = DerivedDatasetExecutor()
    step = SimpleNamespace(
        step_id="aggregate_1",
        rationale="贡献占比",
        derived_spec={
            "operation": "share_of_total",
            "source_step_id": "main",
            "dimension_field": "门店",
            "metric_field": "营收",
        },
    )

    result = executor.execute(
        step,
        {
            "main": _dataset(
                "main",
                [
                    {"门店": "A店", "营收": 1},
                    {"门店": "B店", "营收": 1},
                    {"门店": "C店", "营收": 1},
                ],
            )
        },
    )

    assert result.step_id == "aggregate_1"
    assert result.columns == ["门店", "营收", "贡献占比"]
    assert sum(row["贡献占比"] for row in result.rows) == pytest.approx(1.0)


def test_derived_dataset_executor_prefers_compiled_dependency_contract() -> None:
    executor = DerivedDatasetExecutor()
    step = SimpleNamespace(
        derived_spec={
            "operation": "share_of_total",
            "source_step_id": "stale_source",
            "compiled_dependency_contract": [
                {
                    "source_step_id": "main",
                    "role": "source",
                    "binding_dimension": "门店",
                }
            ],
        }
    )

    assert executor.dependencies(step) == ["main"]


def test_derived_dataset_executor_rejects_compare_dimension_contract_drift() -> None:
    executor = DerivedDatasetExecutor()
    step = SimpleNamespace(
        step_id="comparison_rollup_1",
        rationale="变化拆解",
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
    )

    with pytest.raises(DependencyContractDriftError, match="多个 binding_dimension"):
        executor.execute(
            step,
            {
                "main": _dataset("main", [{"门店": "A店", "营收": 100}]),
                "comparison": _dataset("comparison", [{"门店": "A店", "营收": 80}]),
            },
        )


def test_execution_contract_validator_rejects_self_cross_step_input() -> None:
    validator = ExecutionContractValidator()
    step = SimpleNamespace(
        step_id="main",
        derived_spec={
            "compiled_cross_step_input_nodes": [
                {
                    "node_id": "self_input",
                    "node_type": "step_output",
                    "source_step_id": "main",
                }
            ],
        },
    )

    with pytest.raises(DependencyContractDriftError, match="引用了当前步骤自身"):
        validator.validate_compiled_cross_step_inputs(step, {})


def test_runtime_binding_renderer_uses_named_params_from_prior_dataset() -> None:
    renderer = RuntimeBindingRenderer()

    result = renderer.render(
        "SELECT * FROM sales WHERE store_name = {{main.门店}}",
        [
            RuntimeBinding(
                source_step_id="main",
                source_field="门店",
                target_dimension_name="门店",
            )
        ],
        {"main": _dataset("main", [{"门店": "朝阳店", "营收": 100}])},
    )

    assert result.sql == "SELECT * FROM sales WHERE store_name = :main_门店"
    assert result.bind_params == {"main_门店": "朝阳店"}


def test_runtime_binding_renderer_rejects_missing_source_field() -> None:
    renderer = RuntimeBindingRenderer()

    with pytest.raises(ValueError, match="不包含字段 品类"):
        renderer.render(
            "SELECT * FROM sales WHERE category = {{main.品类}}",
            [
                RuntimeBinding(
                    source_step_id="main",
                    source_field="品类",
                    target_dimension_name="品类",
                )
            ],
            {"main": _dataset("main", [{"门店": "朝阳店", "营收": 100}])},
        )


def test_execution_error_classifier_handles_common_database_messages() -> None:
    classifier = ExecutionErrorClassifier()

    assert (
        classifier.classify('column "store_nam" does not exist')
        == ExecutionErrorType.OBJECT_NOT_FOUND
    )
    assert (
        classifier.classify("permission denied for table sales_orders")
        == ExecutionErrorType.PERMISSION_DENIED
    )
    assert (
        classifier.classify("canceling statement due to statement timeout")
        == ExecutionErrorType.TIMEOUT
    )


def test_execution_precheck_policy_builds_dependency_drift_failure() -> None:
    plan = QueryPlan(
        logical_plan=LogicalPlan(
            guard_flags=[
                {
                    "code": "compiled_dependency_contract_drift",
                    "message": "dependency contract mismatch",
                }
            ]
        )
    )
    draft = SqlDraft(
        steps=[
            SqlDraftStep(
                step_id="main",
                sql="SELECT * FROM sales",
                rationale="main query",
            )
        ]
    )

    failure = ExecutionPrecheckPolicy().build_drift_failure(plan, draft)

    assert failure is not None
    assert failure.error_type == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
    assert failure.failed_step_id == "main"
    assert "dependency contract mismatch" in str(failure.message)


def test_execution_precheck_policy_ignores_non_drift_guards() -> None:
    plan = QueryPlan(logical_plan=LogicalPlan(guard_flags=[{"code": "low_confidence"}]))

    failure = ExecutionPrecheckPolicy().build_drift_failure(plan, SqlDraft())

    assert failure is None
