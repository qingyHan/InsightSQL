from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.application.execution.service import ExecutionService
from app.application.sql.attempt_payload import SQLRepairAttemptPayloadAssembler
from app.application.sql.baseline_preparer import SQLRepairBaselinePreparer
from app.application.sql.generator_service import SQLGeneratorService
from app.application.sql.preflight_stabilizer import SQLRepairPreflightStabilizer
from app.application.sql.runtime_loop import SQLRepairRuntimeLoopExecutor
from app.application.sql.step_patch_service import SQLDraftStepPatchService
from app.application.sql.strategy_application import SQLRepairStrategyApplicationService
from app.domain.planning.scope_contract_policy import PlanScopeContractPolicy
from app.domain.sql.empty_result_prune_policy import SQLEmptyResultPrunePolicy
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.repair_strategy_policy import SQLRepairStrategyPolicy
from app.domain.sql.role_scope_repair_policy import SQLRoleScopeRepairPolicy
from app.domain.sql.runtime_step_prune_policy import SQLRuntimeStepPrunePolicy
from app.domain.sql.schema_repair_policy import SQLSchemaRepairPolicy
from app.infrastructure.db.table_presence import SQLTablePresenceProbe
from app.models.db import DatasourceModel
from app.models.query_contracts import (
    QueryPlan,
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairService:
    def __init__(self) -> None:
        self.sql_generator = SQLGeneratorService()
        self.execution_service = ExecutionService()
        self.table_presence_probe = SQLTablePresenceProbe()
        self.scope_contract_policy = PlanScopeContractPolicy()
        self.repair_artifact_service = SQLRepairArtifactService()
        self.repair_strategy_policy = SQLRepairStrategyPolicy(self.repair_artifact_service)
        self.attempt_payload_assembler = SQLRepairAttemptPayloadAssembler(
            repair_artifact_service=self.repair_artifact_service,
        )
        self.runtime_step_prune_policy = SQLRuntimeStepPrunePolicy()
        self.schema_repair_policy = SQLSchemaRepairPolicy()
        self.empty_result_prune_policy = SQLEmptyResultPrunePolicy(self.schema_repair_policy)
        self.role_scope_repair_policy = SQLRoleScopeRepairPolicy(self.scope_contract_policy)
        self.step_patch_service = SQLDraftStepPatchService(
            scope_contract_policy=self.scope_contract_policy,
            repair_artifact_service=self.repair_artifact_service,
        )
        self.strategy_application = SQLRepairStrategyApplicationService(
            repair_artifact_service=self.repair_artifact_service,
            repair_strategy_policy=self.repair_strategy_policy,
            schema_repair_policy=self.schema_repair_policy,
            empty_result_prune_policy=self.empty_result_prune_policy,
            table_presence_probe=self.table_presence_probe,
        )
        self.baseline_preparer = SQLRepairBaselinePreparer(
            sql_generator=self.sql_generator,
            repair_artifact_service=self.repair_artifact_service,
            schema_repair_policy=self.schema_repair_policy,
            role_scope_repair_policy=self.role_scope_repair_policy,
            step_patch_service=self.step_patch_service,
            runtime_step_prune_policy=self.runtime_step_prune_policy,
        )
        self.preflight_stabilizer = SQLRepairPreflightStabilizer(
            baseline_preparer=self.baseline_preparer,
            role_scope_repair_policy=self.role_scope_repair_policy,
            repair_artifact_service=self.repair_artifact_service,
            attempt_payload_assembler=self.attempt_payload_assembler,
        )
        self.runtime_loop = SQLRepairRuntimeLoopExecutor(
            baseline_preparer=self.baseline_preparer,
            repair_artifact_service=self.repair_artifact_service,
            strategy_application=self.strategy_application,
            step_patch_service=self.step_patch_service,
            sql_generator=self.sql_generator,
            role_scope_repair_policy=self.role_scope_repair_policy,
            attempt_payload_assembler=self.attempt_payload_assembler,
            execution_service=self.execution_service,
        )
        self.correction_repository_service: Any | None = None

    def attach_correction_repository_service(self, correction_repository_service: Any) -> None:
        self.correction_repository_service = correction_repository_service
        self.runtime_loop.attach_correction_repository_service(correction_repository_service)

    def stabilize_before_approval(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        row_limit: int,
    ) -> tuple[StructuredQueryRequest, QueryPlan, SqlDraft, list[dict[str, Any]]]:
        return self.preflight_stabilizer.stabilize_before_approval(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=row_limit,
        )

    def align_execution_baseline(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        *,
        row_limit: int,
    ) -> tuple[StructuredQueryRequest, QueryPlan, SemanticConfig, SqlDraft]:
        return self.preflight_stabilizer.align_execution_baseline(
            request,
            semantic,
            plan,
            grounded_context,
            current_draft,
            row_limit=row_limit,
        )

    MAX_ATTEMPTS_BY_ERROR_TYPE = SQLRepairRuntimeLoopExecutor.MAX_ATTEMPTS_BY_ERROR_TYPE
    MAX_TOTAL_REPAIR_BUDGET = SQLRepairRuntimeLoopExecutor.MAX_TOTAL_REPAIR_BUDGET

    def attempt_repair(
        self,
        datasource: DatasourceModel,
        semantic: SemanticConfig,
        request: StructuredQueryRequest,
        plan: QueryPlan,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
        failure: ExecutionResult,
        *,
        db: Session | None = None,
        tenant_id: str | None = None,
        row_limit: int,
        max_attempts: int | None = None,
        prior_attempt_count: int = 0,
    ) -> tuple[SqlDraft | None, ExecutionResult | None, list[dict[str, Any]]]:
        return self.runtime_loop.attempt_repair(
            datasource,
            semantic,
            request,
            plan,
            grounded_context,
            current_draft,
            failure,
            db=db,
            tenant_id=tenant_id,
            row_limit=row_limit,
            max_attempts=max_attempts,
            prior_attempt_count=prior_attempt_count,
        )
