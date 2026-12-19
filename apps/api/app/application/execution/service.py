from __future__ import annotations

import time
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.errors import DomainError
from app.domain.execution import (
    DependencyContractDriftError,
    DerivedDatasetExecutor,
    ExecutionContractValidator,
    ExecutionErrorClassifier,
    RuntimeBindingRenderer,
)
from app.infrastructure.db.external_database import ExternalDatabaseService
from app.infrastructure.db.sql_executor import SQLExecutor
from app.models.db import DatasourceModel
from app.models.enums import ExecutionErrorType
from app.models.observability_schemas import SafetyDecisionRead
from app.models.query_contracts import (
    SqlDraft,
)
from app.models.result_schemas import (
    ExecutionDataset,
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.security.sql_safety_service import SQLSafetyService, SQLSafetyViolation


class ExecutionService:
    def __init__(self) -> None:
        self.external_db = ExternalDatabaseService()
        self.sql_safety = SQLSafetyService()
        self.sql_executor = SQLExecutor()
        self.settings = get_settings()
        self.contract_validator = ExecutionContractValidator()
        self.derived_dataset_executor = DerivedDatasetExecutor(self.contract_validator)
        self.runtime_binding_renderer = RuntimeBindingRenderer()
        self.error_classifier = ExecutionErrorClassifier()

    @staticmethod
    def _to_safety_decision_reads(
        decisions: list[dict[str, Any]],
    ) -> list[SafetyDecisionRead]:
        return [SafetyDecisionRead.model_validate(decision) for decision in decisions]

    def execute(
        self,
        datasource: DatasourceModel,
        semantic: SemanticConfig,
        draft: SqlDraft,
        grounded_context: dict[str, Any] | None = None,
    ) -> ExecutionResult:
        start = time.perf_counter()
        datasets: list[ExecutionDataset] = []
        warnings: list[str] = []
        safety_decisions: list[SafetyDecisionRead] = []
        dataset_map: dict[str, ExecutionDataset] = {}
        draft_step_map: dict[str, Any] = {
            str(step.step_id or "").strip(): step
            for step in draft.steps
            if str(step.step_id or "").strip()
        }
        preflight_failure = self._build_draft_preflight_failure(draft)
        if preflight_failure is not None:
            raise DomainError("SQL草案预检失败", detail=preflight_failure.model_dump(mode="json"))

        engine = self.external_db.get_engine(datasource)
        current_step_id: str | None = None
        current_sql: str | None = None
        try:
            with engine.connect() as connection:
                timeout_applied = self.external_db.apply_statement_timeout(
                    connection,
                    datasource,
                    self.settings.default_query_timeout_seconds,
                )
                try:
                    for step in draft.steps:
                        current_step_id = step.step_id
                        self.contract_validator.validate_compiled_plan_segment(step)
                        self.contract_validator.validate_compiled_step_graph_signature(step)
                        self.contract_validator.validate_compiled_source_step_graph_contracts(
                            step, draft_step_map
                        )
                        empty_dependency_warning = self._build_empty_dependency_warning(
                            step, dataset_map
                        )
                        if empty_dependency_warning is not None:
                            warnings.append(empty_dependency_warning)
                            break
                        self.contract_validator.validate_compiled_cross_step_inputs(
                            step, dataset_map
                        )
                        if step.execution_mode == "derived":
                            dataset = self.derived_dataset_executor.execute(step, dataset_map)
                            datasets.append(dataset)
                            dataset_map[step.step_id] = dataset
                            continue

                        bound_sql = self.runtime_binding_renderer.render(
                            step.sql, step.runtime_bindings, dataset_map
                        )
                        current_sql = bound_sql.sql
                        safety = self.sql_safety.validate(bound_sql.sql, semantic, grounded_context)
                        warnings.extend(safety.warnings)
                        safety_decisions.extend(self._to_safety_decision_reads(safety.decisions))
                        all_bind_params = {
                            **getattr(step, "bind_params", {}),
                            **bound_sql.bind_params,
                        }
                        execution_rows = self.sql_executor.execute(
                            connection,
                            bound_sql.sql,
                            all_bind_params,
                            max_rows=self.settings.max_rows,
                        )
                        if execution_rows.truncated:
                            warnings.append(
                                f"步骤 {step.step_id} 结果已截断至 {self.settings.max_rows} 行，请收敛筛选条件或改为导出。"
                            )
                        dataset = ExecutionDataset(
                            step_id=step.step_id,
                            title=step.rationale,
                            columns=execution_rows.columns,
                            rows=execution_rows.rows,
                            row_count=len(execution_rows.rows),
                        )
                        datasets.append(dataset)
                        dataset_map[step.step_id] = dataset
                finally:
                    self.external_db.reset_statement_timeout(
                        connection, datasource, timeout_applied
                    )
        except SQLAlchemyError as exc:
            failure = self._build_failure_result(
                exc,
                warnings,
                step_id=current_step_id or "unknown",
                sql=current_sql or "",
            )
            raise DomainError("执行失败", detail=failure.model_dump(mode="json")) from exc
        except DependencyContractDriftError as exc:
            failure = ExecutionResult(
                status="failed",
                datasets=[],
                warnings=list(dict.fromkeys(warnings)),
                error_type=ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT,
                message=str(exc),
                failed_step_id=current_step_id,
                failed_sql=current_sql,
                safety_decisions=safety_decisions,
            )
            raise DomainError("依赖契约漂移", detail=failure.model_dump(mode="json")) from exc
        except SQLSafetyViolation as exc:
            failure = ExecutionResult(
                status="failed",
                datasets=[],
                warnings=list(dict.fromkeys(warnings)),
                error_type=ExecutionErrorType.UNREASONABLE_RESULT,
                message=str(exc),
                failed_step_id=current_step_id,
                failed_sql=current_sql,
                safety_decisions=self._to_safety_decision_reads(exc.decisions),
            )
            raise DomainError("结果异常", detail=failure.model_dump(mode="json")) from exc
        except ValueError as exc:
            failure = ExecutionResult(
                status="failed",
                datasets=[],
                warnings=list(dict.fromkeys(warnings)),
                error_type=ExecutionErrorType.UNREASONABLE_RESULT,
                message=str(exc),
                failed_step_id=current_step_id,
                failed_sql=current_sql,
                safety_decisions=safety_decisions,
            )
            raise DomainError("结果异常", detail=failure.model_dump(mode="json")) from exc
        finally:
            if datasource.db_type == "sqlite":
                engine.dispose()

        error_type = None
        if not datasets or all(dataset.row_count == 0 for dataset in datasets):
            warnings.append("查询成功执行，但结果为空")
            error_type = ExecutionErrorType.EMPTY_RESULT

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return ExecutionResult(
            status="success",
            datasets=datasets,
            elapsed_ms=elapsed_ms,
            warnings=list(dict.fromkeys(warnings)),
            error_type=error_type,
            safety_decisions=safety_decisions,
        )

    def _build_draft_preflight_failure(self, draft: SqlDraft) -> ExecutionResult | None:
        unresolved_messages: list[str] = []
        failed_step_id: str | None = None
        failed_sql: str | None = None
        for step in draft.steps:
            blocking_risks = [item for item in step.risk_summary if "未找到可用关联路径" in item]
            if not blocking_risks:
                continue
            unresolved_messages.extend(blocking_risks)
            failed_step_id = step.step_id
            failed_sql = step.sql
            break

        if not unresolved_messages:
            return None

        return ExecutionResult(
            status="failed",
            datasets=[],
            warnings=[],
            error_type=ExecutionErrorType.UNREASONABLE_RESULT,
            message="；".join(unresolved_messages),
            failed_step_id=failed_step_id,
            failed_sql=failed_sql,
        )

    def _build_empty_dependency_warning(
        self,
        step: Any,
        dataset_map: dict[str, ExecutionDataset],
    ) -> str | None:
        if step.execution_mode == "derived":
            for dependency_step_id in self.derived_dataset_executor.dependencies(step):
                source_dataset = dataset_map.get(dependency_step_id)
                if source_dataset is not None and not source_dataset.rows:
                    return (
                        f"步骤 {step.step_id} 依赖前置步骤 {dependency_step_id} 的空结果，"
                        "已停止后续链路"
                    )
            return None

        for binding in step.runtime_bindings:
            source_dataset = dataset_map.get(binding.source_step_id)
            if source_dataset is not None and not source_dataset.rows:
                return (
                    f"步骤 {step.step_id} 依赖前置步骤 {binding.source_step_id} 的空结果，"
                    "已停止后续链路"
                )
        return None

    def _build_failure_result(
        self,
        exc: SQLAlchemyError,
        warnings: list[str],
        *,
        step_id: str,
        sql: str,
    ) -> ExecutionResult:
        message = str(exc)
        return ExecutionResult(
            status="failed",
            datasets=[],
            warnings=list(dict.fromkeys(warnings)),
            error_type=self.error_classifier.classify(message),
            message=message,
            failed_step_id=step_id,
            failed_sql=sql,
        )
