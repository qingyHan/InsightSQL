"""Role-scope alignment repair policy for SQL recovery."""

from __future__ import annotations

from typing import Any

from app.domain.planning.scope_contract_policy import PlanScopeContractPolicy
from app.models.query_contracts import (
    SqlDraft,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class SQLRoleScopeRepairPolicy:
    """Repair and diagnose SQL target-table drift under role-scope constraints."""

    def __init__(self, scope_contract_policy: PlanScopeContractPolicy | None = None) -> None:
        self.scope_contract_policy = scope_contract_policy or PlanScopeContractPolicy()

    def repair_role_scope_target_drift(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        grounded_context: dict[str, Any],
        current_draft: SqlDraft,
    ) -> list[str]:
        dimension_map = {dimension.name: dimension for dimension in semantic.dimensions}
        join_path_candidates = grounded_context.get("join_path_candidates", [])
        allowed_primary_tables = self.scope_contract_policy.scope_allowed_primary_tables(
            request,
            semantic,
            join_path_candidates,
            dimension_map,
        )
        if not allowed_primary_tables:
            return []

        primary_drift = self.scope_contract_policy.scope_primary_sql_target_table_drift(
            request,
            semantic,
            current_draft,
            join_path_candidates,
            dimension_map,
        )
        step_drifts = self.scope_contract_policy.scope_step_target_table_drifts(
            request,
            semantic,
            current_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )
        derived_drifts = self.scope_contract_policy.scope_derived_source_step_drifts(
            request,
            semantic,
            current_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )
        if not primary_drift and not step_drifts and not derived_drifts:
            return []

        alignment_target = self.role_scope_alignment_target(
            request, semantic, allowed_primary_tables
        )
        if not alignment_target:
            return []

        strategies: list[str] = []
        if request.business_object != alignment_target:
            request.business_object = alignment_target
            strategies.append(
                f"检测到角色范围下的主对象漂移，将业务主体回正到可解释主对象 {alignment_target}"
            )
        elif primary_drift:
            strategies.append(
                f"检测到角色范围下的主对象漂移（当前主表 {primary_drift['table']}），"
                f"按可解释主对象 {alignment_target} 重新生成审批前草案"
            )
        if semantic.default_entity_table != alignment_target and (
            not semantic.default_entity_table
            or semantic.default_entity_table not in allowed_primary_tables
        ):
            semantic.default_entity_table = alignment_target
            strategies.append(f"同步将默认实体表回正到角色范围内的主对象 {alignment_target}")
        if step_drifts:
            formatted_step_drifts = "；".join(
                f"{item['step_id']} -> {item['table']}" for item in step_drifts
            )
            strategies.append(
                f"检测到角色范围下的后续 SQL 步骤主对象漂移（{formatted_step_drifts}），"
                f"按可解释主对象 {alignment_target} 重新生成审批前草案"
            )
        if derived_drifts:
            formatted_derived_drifts = "；".join(
                f"{item['step_id']} <- {item['source_step_ids']}" for item in derived_drifts
            )
            strategies.append(
                f"检测到角色范围下的派生步骤来源链漂移（{formatted_derived_drifts}），"
                f"按可解释主对象 {alignment_target} 重新生成审批前草案"
            )
        if not strategies:
            strategies.append(
                f"检测到角色范围下的主对象漂移，按可解释主对象 {alignment_target} 重新生成审批前草案"
            )
        return list(dict.fromkeys(strategies))

    def build_role_scope_alignment_diagnostics(
        self,
        *,
        original_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        original_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        original_draft: SqlDraft | None,
        repaired_draft: SqlDraft | None,
        grounded_context: dict[str, Any],
    ) -> dict[str, Any] | None:
        join_path_candidates = grounded_context.get("join_path_candidates", [])
        original_dimension_map = {
            dimension.name: dimension for dimension in original_semantic.dimensions
        }
        repaired_dimension_map = {
            dimension.name: dimension for dimension in repaired_semantic.dimensions
        }

        original_primary_drift = (
            self.scope_contract_policy.scope_primary_sql_target_table_drift(
                original_request,
                original_semantic,
                original_draft,
                join_path_candidates,
                original_dimension_map,
            )
        )
        original_step_drifts = self.scope_contract_policy.scope_step_target_table_drifts(
            original_request,
            original_semantic,
            original_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=original_dimension_map,
        )
        original_derived_drifts = self.scope_contract_policy.scope_derived_source_step_drifts(
            original_request,
            original_semantic,
            original_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=original_dimension_map,
        )
        if not original_primary_drift and not original_step_drifts and not original_derived_drifts:
            return None

        allowed_primary_tables = self.scope_contract_policy.scope_allowed_primary_tables(
            repaired_request,
            repaired_semantic,
            join_path_candidates,
            repaired_dimension_map,
        )
        alignment_target = (
            self.role_scope_alignment_target(
                repaired_request, repaired_semantic, allowed_primary_tables
            )
            or str(repaired_request.business_object or "").strip()
            or str(repaired_semantic.default_entity_table or "").strip()
            or None
        )

        repaired_primary_drift = (
            self.scope_contract_policy.scope_primary_sql_target_table_drift(
                repaired_request,
                repaired_semantic,
                repaired_draft,
                join_path_candidates,
                repaired_dimension_map,
            )
        )
        repaired_step_drifts = self.scope_contract_policy.scope_step_target_table_drifts(
            repaired_request,
            repaired_semantic,
            repaired_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=repaired_dimension_map,
        )
        repaired_derived_drifts = self.scope_contract_policy.scope_derived_source_step_drifts(
            repaired_request,
            repaired_semantic,
            repaired_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=repaired_dimension_map,
        )

        drift_scopes: list[str] = []
        if original_primary_drift:
            drift_scopes.append("primary")
        if original_step_drifts:
            drift_scopes.append("step")
        if original_derived_drifts:
            drift_scopes.append("derived")

        remaining_scopes: list[str] = []
        if repaired_primary_drift:
            remaining_scopes.append("primary")
        if repaired_step_drifts:
            remaining_scopes.append("step")
        if repaired_derived_drifts:
            remaining_scopes.append("derived")

        original_step_ids = [
            str(item.get("step_id") or "").strip()
            for item in original_step_drifts
            if str(item.get("step_id") or "").strip()
        ]
        repaired_step_ids = {
            str(item.get("step_id") or "").strip()
            for item in repaired_step_drifts
            if str(item.get("step_id") or "").strip()
        }
        original_derived_step_ids = [
            str(item.get("step_id") or "").strip()
            for item in original_derived_drifts
            if str(item.get("step_id") or "").strip()
        ]
        repaired_derived_step_ids = {
            str(item.get("step_id") or "").strip()
            for item in repaired_derived_drifts
            if str(item.get("step_id") or "").strip()
        }

        return {
            "alignment_target": alignment_target,
            "allowed_primary_tables": allowed_primary_tables,
            "drift_scopes": drift_scopes,
            "original_primary_target_table": original_primary_drift["table"]
            if original_primary_drift
            else None,
            "repaired_primary_target_table": (
                self.scope_contract_policy.primary_sql_target_table(repaired_draft)
            ),
            "drifted_steps": original_step_drifts,
            "drifted_step_ids": original_step_ids,
            "repaired_step_ids": [
                step_id for step_id in original_step_ids if step_id not in repaired_step_ids
            ],
            "drifted_derived_steps": [
                {
                    "step_id": str(item.get("step_id") or "").strip(),
                    "source_step_ids": [
                        part.strip()
                        for part in str(item.get("source_step_ids") or "").split("、")
                        if part.strip()
                    ],
                }
                for item in original_derived_drifts
            ],
            "drifted_derived_step_ids": original_derived_step_ids,
            "repaired_derived_step_ids": [
                step_id
                for step_id in original_derived_step_ids
                if step_id not in repaired_derived_step_ids
            ],
            "remaining_scopes": remaining_scopes,
            "resolved": not remaining_scopes,
        }

    @staticmethod
    def role_scope_alignment_target(
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        allowed_primary_tables: list[str],
    ) -> str | None:
        metric_map = {metric.name: metric for metric in semantic.metrics}
        candidate_targets: list[str] = []
        if request.business_object:
            candidate_targets.append(str(request.business_object).strip())
        candidate_targets.extend(
            str(metric_map[metric_name].source_table).strip()
            for metric_name in request.metrics
            if metric_name in metric_map and str(metric_map[metric_name].source_table or "").strip()
        )
        if semantic.default_entity_table:
            candidate_targets.append(str(semantic.default_entity_table).strip())
        candidate_targets.extend(allowed_primary_tables)
        for table_name in candidate_targets:
            if table_name and table_name in allowed_primary_tables:
                return table_name
        return None
