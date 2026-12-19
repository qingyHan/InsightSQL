from __future__ import annotations

from typing import Any

from app.domain.sql.empty_result_prune_policy import SQLEmptyResultPrunePolicy
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.domain.sql.repair_strategy_policy import SQLRepairStrategyPolicy
from app.domain.sql.schema_repair_policy import SQLSchemaRepairPolicy
from app.infrastructure.db.table_presence import SQLTablePresenceProbe
from app.models.db import DatasourceModel
from app.models.enums import ExecutionErrorType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRepairStrategyApplicationService:
    """Apply the next repair strategy to request and semantic state."""

    def __init__(
        self,
        *,
        repair_artifact_service: SQLRepairArtifactService | None = None,
        repair_strategy_policy: SQLRepairStrategyPolicy | None = None,
        schema_repair_policy: SQLSchemaRepairPolicy | None = None,
        empty_result_prune_policy: SQLEmptyResultPrunePolicy | None = None,
        table_presence_probe: SQLTablePresenceProbe | None = None,
    ) -> None:
        self.repair_artifact_service = repair_artifact_service or SQLRepairArtifactService()
        self.repair_strategy_policy = repair_strategy_policy or SQLRepairStrategyPolicy(
            self.repair_artifact_service
        )
        self.schema_repair_policy = schema_repair_policy or SQLSchemaRepairPolicy()
        self.empty_result_prune_policy = empty_result_prune_policy or SQLEmptyResultPrunePolicy(
            self.schema_repair_policy
        )
        self.table_presence_probe = table_presence_probe or SQLTablePresenceProbe()

    def apply(
        self,
        datasource: DatasourceModel,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        failure: ExecutionResult,
        attempt_no: int,
        repository_recall: dict[str, Any] | None = None,
        *,
        baseline_request: StructuredQueryRequest | None = None,
    ) -> tuple[StructuredQueryRequest, SemanticConfig, str]:
        candidate_tables = [
            table.get("name")
            for table in grounded_context.get("candidate_tables", [])
            if table.get("name")
        ]
        table_columns = {
            table.get("name"): {
                column.get("name") for column in table.get("columns", []) if column.get("name")
            }
            for table in grounded_context.get("candidate_tables", [])
            if table.get("name")
        }
        repaired_request = request.model_copy()
        repaired_request.assumptions = list(request.assumptions)
        repaired_semantic = self._clone_semantic_for_repair(semantic)
        strategies: list[str] = []
        preferred_categories = (
            repository_recall.get("suggested_categories", [])
            if isinstance(repository_recall, dict)
            else []
        )
        active_understanding_guardrails = (
            self.repair_artifact_service.extract_active_understanding_guardrails(
                grounded_context
            )
        )
        category_sequence = self.repair_strategy_policy.merge_strategy_category_sequence(
            preferred_categories,
            self.repair_strategy_policy.default_strategy_category_sequence(
                failure,
                repaired_request,
                active_understanding_guardrails=active_understanding_guardrails,
            ),
        )

        if failure.error_type == ExecutionErrorType.OBJECT_NOT_FOUND:
            if "missing_column" in category_sequence:
                strategies.extend(
                    self.schema_repair_policy.repair_missing_column(
                        repaired_request, repaired_semantic, table_columns, failure.message or ""
                    )
                )
            if "missing_table" in category_sequence:
                strategies.extend(
                    self.schema_repair_policy.repair_missing_table(
                        repaired_request,
                        repaired_semantic,
                        candidate_tables,
                        table_columns,
                    )
                )

        elif failure.error_type == ExecutionErrorType.UNREASONABLE_RESULT:
            if "join_path" in category_sequence:
                strategies.extend(
                    self.schema_repair_policy.repair_join_paths(
                        repaired_request,
                        repaired_semantic,
                        grounded_context,
                        table_columns,
                    )
                )

        elif failure.error_type == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT:
            for category in category_sequence:
                if category == "runtime_binding":
                    strategies.append(
                        "按当前前置步骤与绑定链合同回正派生步骤依赖，并重新生成一版更保守的 SQL"
                    )
                    break
                if category == "operator_chain":
                    strategies.append(
                        "按当前 logical_plan 回正 wrapper / post operator chain，并重新生成一版更保守的 SQL"
                    )
                    break
                if category == "understanding_guardrail":
                    understanding_strategy = (
                        self.repair_artifact_service.build_understanding_guardrail_strategy(
                            active_understanding_guardrails
                        )
                    )
                    if understanding_strategy:
                        strategies.append(understanding_strategy)
                        break
                if category == "conservative_regeneration":
                    strategies.append("基于当前结构化请求和跨步骤依赖合同重新生成一版更保守的 SQL")
                    break

        elif failure.error_type == ExecutionErrorType.SYNTAX_ERROR:
            for category in category_sequence:
                window_strategy = self.repair_strategy_policy.apply_window_repair_category(
                    repaired_request,
                    category,
                )
                if window_strategy:
                    strategies.append(window_strategy)
                    break
                if category == "filter_relaxation" and repaired_request.filters:
                    repaired_request.filters = []
                    strategies.append("移除附加过滤条件以降低语法风险")
                    break
                if category == "conservative_regeneration":
                    strategies.append("基于当前结构化请求重新生成一版更保守的 SQL")
                    break
                if category == "understanding_guardrail":
                    understanding_strategy = (
                        self.repair_artifact_service.build_understanding_guardrail_strategy(
                            active_understanding_guardrails
                        )
                    )
                    if understanding_strategy:
                        strategies.append(understanding_strategy)
                        break

        elif failure.error_type == ExecutionErrorType.EMPTY_RESULT:
            for category in category_sequence:
                if category == "empty_table_pruning":
                    empty_table_strategies = self.prune_empty_tables_for_empty_result(
                        datasource,
                        repaired_request,
                        repaired_semantic,
                        grounded_context,
                    )
                    if empty_table_strategies:
                        strategies.extend(empty_table_strategies)
                        break
                elif (
                    category == "filter_relaxation" and repaired_request.filters and attempt_no == 1
                ):
                    repaired_request.filters = []
                    strategies.append("去除高收敛过滤条件以扩大结果覆盖范围")
                    break
                elif (
                    category == "time_range_expand"
                    and repaired_request.time_range
                    and self.repair_strategy_policy.allows_time_range_expansion(
                        repaired_request
                    )
                ):
                    expansion_base_time_range = (
                        baseline_request.time_range
                        if baseline_request is not None and baseline_request.time_range
                        else repaired_request.time_range
                    )
                    repaired_request.time_range = self.repair_strategy_policy.expand_time_range(
                        expansion_base_time_range, attempt_no
                    )
                    strategies.append("扩大时间窗口以缓解空结果问题")
                    break
                elif category == "conservative_regeneration":
                    strategies.append("保持主逻辑不变，仅重新生成更保守的 SQL")
                    break
                elif category == "understanding_guardrail":
                    understanding_strategy = (
                        self.repair_artifact_service.build_understanding_guardrail_strategy(
                            active_understanding_guardrails
                        )
                    )
                    if understanding_strategy:
                        strategies.append(understanding_strategy)
                        break

        elif failure.error_type == ExecutionErrorType.UNKNOWN:
            for category in category_sequence:
                window_strategy = self.repair_strategy_policy.apply_window_repair_category(
                    repaired_request,
                    category,
                )
                if window_strategy:
                    strategies.append(window_strategy)
                    break
                if (
                    category == "time_range_expand"
                    and repaired_request.time_range
                    and attempt_no == 1
                    and self.repair_strategy_policy.allows_time_range_expansion(
                        repaired_request
                    )
                ):
                    expansion_base_time_range = (
                        baseline_request.time_range
                        if baseline_request is not None and baseline_request.time_range
                        else repaired_request.time_range
                    )
                    repaired_request.time_range = self.repair_strategy_policy.expand_time_range(
                        expansion_base_time_range, attempt_no
                    )
                    strategies.append("在未知异常下扩大时间窗口并重试")
                    break
                if category == "conservative_regeneration":
                    strategies.append("基于当前结构化请求重新生成一版更保守的 SQL")
                    break
                if category == "understanding_guardrail":
                    understanding_strategy = (
                        self.repair_artifact_service.build_understanding_guardrail_strategy(
                            active_understanding_guardrails
                        )
                    )
                    if understanding_strategy:
                        strategies.append(understanding_strategy)
                        break

        if not strategies:
            understanding_strategy = (
                self.repair_artifact_service.build_understanding_guardrail_strategy(
                    active_understanding_guardrails
                )
            )
            if understanding_strategy:
                strategies.append(understanding_strategy)
            else:
                strategies.append("基于当前结构化请求重新生成一版更保守的 SQL")

        repaired_request.assumptions = [
            *repaired_request.assumptions,
            f"自动修复策略: {'；'.join(strategies)}",
        ]
        return repaired_request, repaired_semantic, "；".join(strategies)

    def prune_empty_tables_for_empty_result(
        self,
        datasource: DatasourceModel,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
    ) -> list[str]:
        candidate_table_payloads = [
            table
            for table in grounded_context.get("candidate_tables", [])
            if isinstance(table, dict) and table.get("name")
        ]
        if not candidate_table_payloads:
            return []

        table_columns = {
            str(table.get("name")): {
                str(column.get("name")) for column in table.get("columns", []) if column.get("name")
            }
            for table in candidate_table_payloads
        }
        table_presence = {
            table_name: self.table_presence_probe.table_has_rows(datasource, table_name)
            for table_name in table_columns
        }
        return self.empty_result_prune_policy.prune_empty_tables_for_empty_result(
            request,
            semantic,
            table_columns=table_columns,
            table_presence=table_presence,
        )

    @staticmethod
    def _clone_semantic_for_repair(semantic: SemanticConfig) -> SemanticConfig:
        return semantic.model_copy(
            update={
                "metrics": [metric.model_copy(deep=True) for metric in semantic.metrics],
                "dimensions": [
                    dimension.model_copy(deep=True) for dimension in semantic.dimensions
                ],
            }
        )
