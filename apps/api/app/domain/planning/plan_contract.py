from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from app.domain.planning.llm_candidate_normalizer import PlanningLLMCandidateNormalizer
from app.domain.planning.scope_contract_policy import PlanScopeContractPolicy
from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.models.query_contracts import (
    LogicalPlan,
    LogicalPlanNode,
    SqlDraft,
    SqlDraftStep,
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)


class PlanContractService:
    """Contract drift detection and signature computation service.

    Covers:
    - Scope dimension conflict / unenforceable detection
    - compiled_* drift detection (dependency/cross-step/wrapper/post/plan-segment/step-graph)
    - logical_plan_* signature computation
    - sql_draft_* signature computation
    - Filter condition parsing utilities
    """

    def __init__(
        self,
        *,
        dependency_contract_normalizer: Callable[[Any], list[dict[str, Any]]] | None = None,
        compiler_contract_service: SQLCompilerContractService | None = None,
        scope_contract_policy: PlanScopeContractPolicy | None = None,
    ) -> None:
        self._dependency_contract_normalizer = dependency_contract_normalizer
        self._llm_candidate_normalizer = PlanningLLMCandidateNormalizer()
        self._compiler_contract_service = (
            compiler_contract_service or SQLCompilerContractService()
        )
        self._scope_contract_policy = scope_contract_policy or PlanScopeContractPolicy()

    def _normalize_llm_plan_dependency_contract(self, payload: Any) -> list[dict[str, Any]]:
        if self._dependency_contract_normalizer is not None:
            return self._dependency_contract_normalizer(payload)
        return self._llm_candidate_normalizer.normalize_dependency_contract(payload)

    def conflicting_scope_dimensions(self, request: StructuredQueryRequest) -> list[str]:
        return self._conflicting_scope_dimensions(request)

    def unenforceable_scope_dimensions(
        self,
        request: StructuredQueryRequest,
        candidate_table_names: set[str],
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._unenforceable_scope_dimensions(
            request,
            candidate_table_names,
            dimension_map,
        )

    def unresolved_role_scope_policy_dimensions(self, role_scope_trace: Any) -> list[str]:
        return self._unresolved_role_scope_policy_dimensions(role_scope_trace)

    def scope_dimensions_with_unresolved_join_paths(
        self,
        request: StructuredQueryRequest,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
        candidate_table_names: set[str],
    ) -> list[str]:
        return self._scope_dimensions_with_unresolved_join_paths(
            request,
            join_path_candidates,
            dimension_map,
            candidate_table_names,
        )

    def scope_business_object_unreachable(
        self,
        request: StructuredQueryRequest,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> bool:
        return self._scope_business_object_unreachable(
            request,
            join_path_candidates,
            dimension_map,
        )

    def scope_table_coverage_gaps(
        self,
        request: StructuredQueryRequest,
        required_tables: list[str],
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._scope_table_coverage_gaps(
            request,
            required_tables,
            join_path_candidates,
            dimension_map,
        )

    def scope_sql_target_table_gaps(
        self,
        request: StructuredQueryRequest,
        sql_draft: SqlDraft | None,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._scope_sql_target_table_gaps(
            request,
            sql_draft,
            join_path_candidates,
            dimension_map,
        )

    def compiled_dependency_contract_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_dependency_contract_drifts(logical_plan, sql_draft)

    def compiled_cross_step_input_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_cross_step_input_drifts(logical_plan, sql_draft)

    def compiled_wrapper_chain_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_wrapper_chain_drifts(logical_plan, sql_draft)

    def compiled_source_step_graph_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_source_step_graph_drifts(logical_plan, sql_draft)

    def compiled_post_node_chain_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_post_node_chain_drifts(logical_plan, sql_draft)

    def compiled_step_graph_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_step_graph_drifts(logical_plan, sql_draft)

    def compiled_plan_segment_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        return self._compiled_plan_segment_drifts(logical_plan, sql_draft)

    def scope_primary_sql_target_table_drift(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> dict[str, Any] | None:
        return self._scope_primary_sql_target_table_drift(
            request,
            semantic,
            sql_draft,
            join_path_candidates,
            dimension_map,
        )

    def scope_step_target_table_drifts(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        *,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return self._scope_step_target_table_drifts(
            request,
            semantic,
            sql_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )

    def scope_derived_source_step_drifts(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        *,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return self._scope_derived_source_step_drifts(
            request,
            semantic,
            sql_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )

    def _conflicting_scope_dimensions(self, request: StructuredQueryRequest) -> list[str]:
        return self._scope_contract_policy.conflicting_scope_dimensions(request)

    def _unenforceable_scope_dimensions(
        self,
        request: StructuredQueryRequest,
        candidate_table_names: set[str],
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._scope_contract_policy.unenforceable_scope_dimensions(
            request,
            candidate_table_names,
            dimension_map,
        )

    def _unresolved_role_scope_policy_dimensions(self, role_scope_trace: Any) -> list[str]:
        return self._scope_contract_policy.unresolved_role_scope_policy_dimensions(
            role_scope_trace
        )

    def _scope_dimensions_with_unresolved_join_paths(
        self,
        request: StructuredQueryRequest,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
        candidate_table_names: set[str],
    ) -> list[str]:
        return self._scope_contract_policy.scope_dimensions_with_unresolved_join_paths(
            request,
            join_path_candidates,
            dimension_map,
            candidate_table_names,
        )

    def _scope_business_object_unreachable(
        self,
        request: StructuredQueryRequest,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> bool:
        return self._scope_contract_policy.scope_business_object_unreachable(
            request,
            join_path_candidates,
            dimension_map,
        )

    def _scope_table_coverage_gaps(
        self,
        request: StructuredQueryRequest,
        required_tables: list[str],
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._scope_contract_policy.scope_table_coverage_gaps(
            request,
            required_tables,
            join_path_candidates,
            dimension_map,
        )

    def _scope_sql_target_table_gaps(
        self,
        request: StructuredQueryRequest,
        sql_draft: SqlDraft | None,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._scope_contract_policy.scope_sql_target_table_gaps(
            request,
            sql_draft,
            join_path_candidates,
            dimension_map,
        )

    def _compiled_dependency_contract_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._logical_plan_dependency_contract_signatures(logical_plan)
        observed_signatures = self._sql_draft_dependency_contract_signatures(sql_draft)
        sql_step_ids = {
            str(step.step_id or "").strip()
            for step in sql_draft.steps
            if str(step.step_id or "").strip()
        }
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, expected_signature in expected_signatures.items():
            if step_id not in sql_step_ids:
                continue
            observed_signature = observed_signatures.get(step_id)
            if not observed_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "missing_in_sql",
                        "expected_signature": expected_signature,
                        "observed_signature": "missing",
                    }
                )
            elif observed_signature != expected_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _compiled_cross_step_input_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._logical_plan_cross_step_input_signatures(logical_plan)
        observed_signatures = self._sql_draft_cross_step_input_signatures(sql_draft)
        sql_step_ids = {
            str(step.step_id or "").strip()
            for step in sql_draft.steps
            if str(step.step_id or "").strip()
            and str(step.execution_mode or "").strip().lower() == "sql"
        }
        supported_step_ids = self._sql_draft_cross_step_input_contract_supported_step_ids(
            sql_draft
        )
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, expected_signature in expected_signatures.items():
            if step_id not in sql_step_ids:
                continue
            if step_id not in supported_step_ids:
                continue
            observed_signature = observed_signatures.get(step_id)
            if not observed_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "missing_in_sql",
                        "expected_signature": expected_signature,
                        "observed_signature": "missing",
                    }
                )
            elif observed_signature != expected_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _compiled_wrapper_chain_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._logical_plan_wrapper_chain_signatures(logical_plan)
        observed_signatures = self._sql_draft_wrapper_chain_signatures(sql_draft)
        sql_step_ids = {
            str(step.step_id or "").strip()
            for step in sql_draft.steps
            if str(step.step_id or "").strip()
        }
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, expected_signature in expected_signatures.items():
            if step_id not in sql_step_ids:
                continue
            observed_signature = observed_signatures.get(step_id)
            if not observed_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "missing_in_sql",
                        "expected_signature": expected_signature,
                        "observed_signature": "missing",
                    }
                )
            elif not self._wrapper_chain_signatures_equivalent(
                expected_signature, observed_signature
            ):
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _compiled_source_step_graph_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._expected_sql_draft_source_step_graph_contract_signatures(
            sql_draft
        )
        observed_signatures = self._sql_draft_source_step_graph_contract_signatures(sql_draft)
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, expected_signature in expected_signatures.items():
            observed_signature = observed_signatures.get(step_id)
            if not observed_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "missing_in_sql",
                        "expected_signature": expected_signature,
                        "observed_signature": "missing",
                    }
                )
            elif self._normalize_source_step_graph_signature(
                expected_signature
            ) != self._normalize_source_step_graph_signature(observed_signature):
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _compiled_plan_segment_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._logical_plan_plan_segment_signatures(logical_plan)
        observed_signatures = self._sql_draft_plan_segment_signatures(sql_draft)
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, observed_signature in observed_signatures.items():
            expected_signature = expected_signatures.get(step_id)
            if not expected_signature:
                continue
            elif observed_signature != expected_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _expected_sql_draft_source_step_graph_contract_signatures(
        self, sql_draft: SqlDraft
    ) -> dict[str, str]:
        step_support_map = self._sql_draft_step_graph_contract_support(sql_draft)
        source_graph_supported_step_ids = (
            self._sql_draft_source_step_graph_contract_supported_step_ids(sql_draft)
        )
        allowed_source_step_ids = {
            step_id for step_id, supported in step_support_map.items() if supported
        }
        source_step_graph_signatures = self._sql_draft_step_graph_signatures(sql_draft)
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            if step_id not in source_graph_supported_step_ids:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            dependency_contract = derived_spec.get("compiled_dependency_contract")
            if not isinstance(dependency_contract, list):
                continue
            fragments: list[str] = []
            for item in dependency_contract:
                if not isinstance(item, dict):
                    continue
                source_step_id = str(item.get("source_step_id") or "").strip()
                role = str(item.get("role") or "").strip()
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                if source_step_id not in allowed_source_step_ids:
                    continue
                source_signature = source_step_graph_signatures.get(source_step_id)
                if not source_step_id or not role or not source_signature:
                    continue
                role_fragment = f"{role}:{binding_dimension}" if binding_dimension else role
                fragments.append(f"{source_step_id}[{role_fragment}]=>{source_signature}")
            if fragments:
                signatures[step_id] = " -> ".join(dict.fromkeys(fragments))
        return signatures

    def _compiled_post_node_chain_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._logical_plan_post_chain_signatures(logical_plan)
        observed_signatures = self._sql_draft_post_chain_signatures(sql_draft)
        sql_step_ids = {
            str(step.step_id or "").strip()
            for step in sql_draft.steps
            if str(step.step_id or "").strip()
        }
        post_chain_supported_step_ids = self._sql_draft_post_chain_contract_supported_step_ids(
            sql_draft
        )
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, expected_signature in expected_signatures.items():
            if step_id not in sql_step_ids:
                continue
            if step_id not in post_chain_supported_step_ids:
                continue
            observed_signature = observed_signatures.get(step_id)
            if not observed_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "missing_in_sql",
                        "expected_signature": expected_signature,
                        "observed_signature": "missing",
                    }
                )
            elif not self._post_chain_signatures_equivalent(expected_signature, observed_signature):
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _compiled_step_graph_drifts(
        self,
        logical_plan: LogicalPlan,
        sql_draft: SqlDraft | None,
    ) -> list[dict[str, str]]:
        if not isinstance(sql_draft, SqlDraft):
            return []
        expected_signatures = self._logical_plan_step_graph_signatures(logical_plan)
        observed_signatures = self._sql_draft_step_graph_signatures(sql_draft)
        step_support_map = self._sql_draft_step_graph_contract_support(sql_draft)
        if not expected_signatures and not observed_signatures:
            return []

        drifts: list[dict[str, str]] = []
        for step_id, expected_signature in expected_signatures.items():
            if step_id not in step_support_map:
                continue
            if not step_support_map.get(step_id):
                continue
            observed_signature = observed_signatures.get(step_id)
            if not observed_signature:
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "missing_in_sql",
                        "expected_signature": expected_signature,
                        "observed_signature": "missing",
                    }
                )
            elif not self._step_graph_signatures_equivalent(expected_signature, observed_signature):
                drifts.append(
                    {
                        "step_id": step_id,
                        "reason": "signature_mismatch",
                        "expected_signature": expected_signature,
                        "observed_signature": observed_signature,
                    }
                )
        return drifts

    def _logical_plan_dependency_contract_signatures(
        self, logical_plan: LogicalPlan
    ) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            signature = self._dependency_contract_signature(metadata.get("dependency_contract"))
            if signature and step_id not in signatures:
                signatures[step_id] = signature
        return signatures

    def _logical_plan_wrapper_chain_signatures(self, logical_plan: LogicalPlan) -> dict[str, str]:
        signatures: dict[str, str] = {}
        step_nodes_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_nodes_map.setdefault(step_id, []).append(node)

        for step_id, step_nodes in step_nodes_map.items():
            terminal_node_id = self._logical_plan_step_output_node_id(logical_plan, step_nodes)
            if not terminal_node_id:
                continue
            step_node_chain = self._logical_plan_step_ordered_chain(step_nodes, terminal_node_id)
            wrapper_nodes = [
                {"node_type": node.node_type}
                for node in step_node_chain[:-1]
                if node.node_type in {"cte", "subquery"}
            ]
            if any(node.node_type == "window" for node in step_node_chain):
                wrapper_nodes.append({"node_type": "subquery"})
            signature = self._compiled_chain_signature(wrapper_nodes)
            if signature:
                signatures[step_id] = signature
        return signatures

    def _logical_plan_post_chain_signatures(self, logical_plan: LogicalPlan) -> dict[str, str]:
        signatures: dict[str, str] = {}
        step_nodes_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_nodes_map.setdefault(step_id, []).append(node)

        for step_id, step_nodes in step_nodes_map.items():
            terminal_node_id = self._logical_plan_step_output_node_id(logical_plan, step_nodes)
            if not terminal_node_id:
                continue
            step_node_chain = self._logical_plan_step_ordered_chain(step_nodes, terminal_node_id)
            signature = self._compiled_chain_signature(
                [
                    {"node_type": node.node_type}
                    for node in step_node_chain
                    if node.node_type in {"having", "sort", "limit", "window"}
                    and not (node.node_type == "having" and not node.having)
                ]
            )
            if signature:
                signatures[step_id] = signature
        return signatures

    def _logical_plan_plan_segment_signatures(self, logical_plan: LogicalPlan) -> dict[str, str]:
        signatures: dict[str, str] = {}
        node_map = {node.node_id: node for node in logical_plan.nodes if node.node_id}
        step_nodes_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_nodes_map.setdefault(step_id, []).append(node)

        for step_id, step_nodes in step_nodes_map.items():
            terminal_node_id = self._logical_plan_step_output_node_id(logical_plan, step_nodes)
            if not terminal_node_id:
                continue
            terminal_node = next(
                (node for node in step_nodes if node.node_id == terminal_node_id), None
            )
            if terminal_node is None:
                continue
            step_node_chain = self._logical_plan_step_ordered_chain(step_nodes, terminal_node_id)
            dependency_metadata = next(
                (
                    node.metadata
                    for node in reversed(step_node_chain)
                    if isinstance(node.metadata, dict) and node.metadata.get("dependency_contract")
                ),
                None,
            )
            dependency_contract = self._normalize_llm_plan_dependency_contract(
                dependency_metadata.get("dependency_contract")
                if isinstance(dependency_metadata, dict)
                else []
            )
            source_step_ids: list[str] = []
            for item in dependency_contract:
                source_step_id = str(item.get("source_step_id") or "").strip()
                if source_step_id and source_step_id not in source_step_ids:
                    source_step_ids.append(source_step_id)
            step_node_ids = {node.node_id for node in step_nodes if node.node_id}
            cross_step_input_node_ids: list[str] = []
            for node in step_node_chain:
                for input_id in node.inputs or []:
                    if input_id in step_node_ids:
                        continue
                    source_node = node_map.get(input_id)
                    if source_node is None or not source_node.node_id:
                        continue
                    source_metadata = (
                        source_node.metadata if isinstance(source_node.metadata, dict) else {}
                    )
                    source_step_id = str(source_metadata.get("step_id") or "").strip()
                    if not source_step_id or source_step_id == step_id:
                        continue
                    if source_node.node_id not in cross_step_input_node_ids:
                        cross_step_input_node_ids.append(source_node.node_id)
            payload = {
                "segment_kind": "logical_sql_step",
                "step_id": step_id,
                "terminal_node_id": terminal_node_id,
                "terminal_node_type": str(terminal_node.node_type or "").strip(),
                "segment_node_ids": [
                    str(node.node_id).strip()
                    for node in step_node_chain
                    if str(node.node_id or "").strip()
                ],
                "wrapper_node_ids": [
                    str(node.node_id).strip()
                    for node in step_node_chain[:-1]
                    if node.node_type in {"cte", "subquery"} and str(node.node_id or "").strip()
                ],
                "post_node_ids": [
                    str(node.node_id).strip()
                    for node in step_node_chain
                    if node.node_type in {"having", "sort", "limit", "window"}
                    and str(node.node_id or "").strip()
                ],
                "cross_step_input_node_ids": cross_step_input_node_ids,
                "source_step_ids": source_step_ids,
            }
            signature = self._compiled_plan_segment_signature(payload)
            if signature:
                signatures[step_id] = signature
        return signatures

    def _logical_plan_cross_step_input_signatures(
        self, logical_plan: LogicalPlan
    ) -> dict[str, str]:
        signatures: dict[str, str] = {}
        node_map = {node.node_id: node for node in logical_plan.nodes}
        step_nodes_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_nodes_map.setdefault(step_id, []).append(node)

        for step_id, step_nodes in step_nodes_map.items():
            derived_signature = self._logical_plan_derived_cross_step_input_signature(step_nodes)
            if derived_signature:
                signatures[step_id] = derived_signature
                continue
            terminal_node_id = self._logical_plan_step_terminal_node_id(step_nodes)
            if not terminal_node_id:
                continue
            chain_node_ids = self._logical_plan_step_node_chain(step_nodes, terminal_node_id)
            fragments: list[str] = []
            for node in step_nodes:
                if node.node_id not in chain_node_ids:
                    continue
                for input_id in node.inputs or []:
                    source_node = node_map.get(input_id)
                    if source_node is None:
                        continue
                    source_metadata = (
                        source_node.metadata if isinstance(source_node.metadata, dict) else {}
                    )
                    source_step_id = str(source_metadata.get("step_id") or "").strip()
                    if not source_step_id or source_step_id == step_id:
                        continue
                    fragment = f"{source_node.node_id}[{source_node.node_type}@{source_step_id}]"
                    if fragment not in fragments:
                        fragments.append(fragment)
            if fragments:
                signatures[step_id] = " -> ".join(fragments)
        return signatures

    def _logical_plan_derived_cross_step_input_signature(
        self, step_nodes: list[LogicalPlanNode]
    ) -> str | None:
        if not step_nodes:
            return None
        metadata = next(
            (
                node.metadata
                for node in reversed(step_nodes)
                if isinstance(node.metadata, dict) and node.metadata.get("dependency_contract")
            ),
            None,
        )
        if not isinstance(metadata, dict):
            return None
        step_type = str(metadata.get("step_type") or "").strip().lower()
        if step_type not in {"aggregate", "comparison_rollup"}:
            return None
        dependency_contract = self._normalize_llm_plan_dependency_contract(
            metadata.get("dependency_contract")
        )
        if not dependency_contract:
            return None
        dependency_key_counts = self._dependency_contract_key_counts(dependency_contract)
        fragments: list[str] = []
        for item in dependency_contract:
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if not source_step_id or not role:
                continue
            fragments.append(
                f"{self._cross_step_output_node_id(source_step_id=source_step_id, role=role, binding_dimension=binding_dimension, dependency_key_counts=dependency_key_counts)}[step_output@{source_step_id}]"
            )
        if not fragments:
            return None
        return " -> ".join(dict.fromkeys(fragments))

    def _logical_plan_step_graph_signatures(self, logical_plan: LogicalPlan) -> dict[str, str]:
        dependency_signatures = self._logical_plan_dependency_contract_signatures(logical_plan)
        wrapper_signatures = self._logical_plan_wrapper_chain_signatures(logical_plan)
        post_signatures = self._logical_plan_post_chain_signatures(logical_plan)
        cross_step_signatures = self._logical_plan_cross_step_input_signatures(logical_plan)
        terminal_types = self._logical_plan_step_terminal_node_types(logical_plan)
        step_ids = {
            *dependency_signatures.keys(),
            *wrapper_signatures.keys(),
            *post_signatures.keys(),
            *cross_step_signatures.keys(),
            *terminal_types.keys(),
        }
        signatures: dict[str, str] = {}
        for step_id in sorted(step_ids):
            signature = self._step_graph_signature(
                terminal_type=terminal_types.get(step_id),
                wrapper_signature=wrapper_signatures.get(step_id),
                post_signature=post_signatures.get(step_id),
                dependency_signature=dependency_signatures.get(step_id),
                cross_step_input_signature=cross_step_signatures.get(step_id),
            )
            if signature:
                signatures[step_id] = signature
        return signatures

    def _logical_plan_source_step_graph_contract_signatures(
        self,
        logical_plan: LogicalPlan,
        *,
        allowed_source_step_ids: set[str] | None = None,
    ) -> dict[str, str]:
        source_step_graph_signatures = self._logical_plan_step_graph_signatures(logical_plan)
        signatures: dict[str, str] = {}
        step_nodes_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_nodes_map.setdefault(step_id, []).append(node)

        for step_id, step_nodes in step_nodes_map.items():
            dependency_metadata: dict[str, Any] | None = next(
                (
                    node.metadata
                    for node in reversed(step_nodes)
                    if isinstance(node.metadata, dict) and node.metadata.get("dependency_contract")
                ),
                None,
            )
            if not isinstance(dependency_metadata, dict):
                continue
            step_type = str(dependency_metadata.get("step_type") or "").strip().lower()
            if step_type not in {"aggregate", "comparison_rollup"}:
                continue
            dependency_contract = self._normalize_llm_plan_dependency_contract(
                dependency_metadata.get("dependency_contract")
            )
            fragments: list[str] = []
            for item in dependency_contract:
                source_step_id = str(item.get("source_step_id") or "").strip()
                role = str(item.get("role") or "").strip()
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                source_signature = source_step_graph_signatures.get(source_step_id)
                if (
                    allowed_source_step_ids is not None
                    and source_step_id not in allowed_source_step_ids
                ):
                    continue
                if not source_step_id or not role or not source_signature:
                    continue
                role_fragment = f"{role}:{binding_dimension}" if binding_dimension else role
                fragments.append(f"{source_step_id}[{role_fragment}]=>{source_signature}")
            if fragments:
                signatures[step_id] = " -> ".join(dict.fromkeys(fragments))
        return signatures

    def _sql_draft_dependency_contract_signatures(self, sql_draft: SqlDraft) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            signature = self._dependency_contract_signature(
                derived_spec.get("compiled_dependency_contract")
            )
            if not signature:
                compiled_signature = str(
                    derived_spec.get("compiled_dependency_signature") or ""
                ).strip()
                signature = compiled_signature or None
            if signature:
                signatures[step_id] = signature
        return signatures

    def _sql_draft_wrapper_chain_signatures(self, sql_draft: SqlDraft) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            signature = self._compiled_chain_signature(derived_spec.get("compiled_wrapper_chain"))
            if signature:
                signatures[step_id] = signature
        return signatures

    def _sql_draft_post_chain_signatures(self, sql_draft: SqlDraft) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            signature = self._compiled_chain_signature(derived_spec.get("compiled_post_node_chain"))
            if signature:
                signatures[step_id] = signature
        return signatures

    def _sql_draft_post_chain_contract_supported_step_ids(self, sql_draft: SqlDraft) -> set[str]:
        supported_step_ids: set[str] = set()
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            if self._sql_step_supports_post_chain_contract(step):
                supported_step_ids.add(step_id)
        return supported_step_ids

    @staticmethod
    def _sql_step_supports_post_chain_contract(step: SqlDraftStep) -> bool:
        derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
        if str(derived_spec.get("source") or "").strip().lower() == "logical_plan_compiler":
            return True
        payload = derived_spec.get("compiled_post_node_chain")
        return isinstance(payload, list)

    def _sql_draft_cross_step_input_contract_supported_step_ids(
        self, sql_draft: SqlDraft
    ) -> set[str]:
        supported_step_ids: set[str] = set()
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            if self._sql_step_supports_cross_step_input_contract(step):
                supported_step_ids.add(step_id)
        return supported_step_ids

    @staticmethod
    def _sql_step_supports_cross_step_input_contract(step: SqlDraftStep) -> bool:
        derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
        if str(derived_spec.get("source") or "").strip().lower() == "logical_plan_compiler":
            return True
        payload = derived_spec.get("compiled_cross_step_input_nodes")
        return isinstance(payload, list)

    def _sql_draft_cross_step_input_signatures(self, sql_draft: SqlDraft) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            payload = derived_spec.get("compiled_cross_step_input_nodes")
            if not isinstance(payload, list):
                continue
            fragments: list[str] = []
            for item in payload:
                if not isinstance(item, dict):
                    continue
                node_id = str(item.get("node_id") or "").strip()
                node_type = str(item.get("node_type") or "").strip()
                source_step_id = str(item.get("source_step_id") or "").strip()
                if not node_id or not node_type or not source_step_id:
                    continue
                fragment = f"{node_id}[{node_type}@{source_step_id}]"
                if fragment not in fragments:
                    fragments.append(fragment)
            if fragments:
                signatures[step_id] = " -> ".join(fragments)
        return signatures

    def _sql_draft_source_step_graph_contract_supported_step_ids(
        self, sql_draft: SqlDraft
    ) -> set[str]:
        supported_step_ids: set[str] = set()
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            if self._sql_step_supports_source_step_graph_contract(step):
                supported_step_ids.add(step_id)
        return supported_step_ids

    @staticmethod
    def _sql_step_supports_source_step_graph_contract(step: SqlDraftStep) -> bool:
        derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
        if str(derived_spec.get("source") or "").strip().lower() == "logical_plan_compiler":
            return True
        if str(derived_spec.get("compiled_source_step_graph_signature") or "").strip():
            return True
        payload = derived_spec.get("compiled_source_step_graph_contracts")
        return isinstance(payload, list)

    def _sql_draft_source_step_graph_contract_signatures(
        self, sql_draft: SqlDraft
    ) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            compiled_signature = str(
                derived_spec.get("compiled_source_step_graph_signature") or ""
            ).strip()
            if compiled_signature:
                signatures[step_id] = compiled_signature
                continue
            payload = derived_spec.get("compiled_source_step_graph_contracts")
            if not isinstance(payload, list):
                continue
            fragments: list[str] = []
            for item in payload:
                if not isinstance(item, dict):
                    continue
                source_step_id = str(item.get("source_step_id") or "").strip()
                role = str(item.get("role") or "").strip()
                binding_dimension = str(item.get("binding_dimension") or "").strip()
                step_graph_signature = str(item.get("step_graph_signature") or "").strip()
                if not source_step_id or not role or not step_graph_signature:
                    continue
                role_fragment = f"{role}:{binding_dimension}" if binding_dimension else role
                fragments.append(f"{source_step_id}[{role_fragment}]=>{step_graph_signature}")
            if fragments:
                signatures[step_id] = " -> ".join(fragments)
        return signatures

    def _sql_draft_plan_segment_signatures(self, sql_draft: SqlDraft) -> dict[str, str]:
        signatures: dict[str, str] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            payload = derived_spec.get("compiled_plan_segment")
            if not isinstance(payload, dict):
                continue
            if str(payload.get("segment_kind") or "").strip() != "logical_sql_step":
                continue
            signature = str(payload.get("segment_signature") or "").strip()
            if not signature:
                signature = self._compiled_plan_segment_signature(payload) or ""
            if signature:
                signatures[step_id] = signature
        return signatures

    def _sql_draft_step_graph_signatures(self, sql_draft: SqlDraft) -> dict[str, str]:
        signatures: dict[str, str] = {}
        step_support_map = self._sql_draft_step_graph_contract_support(sql_draft)
        cross_step_signatures = self._sql_draft_cross_step_input_signatures(sql_draft)
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            if not step_support_map.get(step_id):
                continue
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            compiled_signature = str(
                derived_spec.get("compiled_step_graph_signature") or ""
            ).strip()
            if compiled_signature:
                signatures[step_id] = compiled_signature
                continue
            signature = self._step_graph_signature(
                terminal_type=str(derived_spec.get("compiled_terminal_node_type") or "").strip()
                or None,
                wrapper_signature=self._compiled_chain_signature(
                    derived_spec.get("compiled_wrapper_chain")
                ),
                post_signature=self._compiled_chain_signature(
                    derived_spec.get("compiled_post_node_chain")
                ),
                dependency_signature=self._dependency_contract_signature(
                    derived_spec.get("compiled_dependency_contract")
                )
                or (str(derived_spec.get("compiled_dependency_signature") or "").strip() or None),
                cross_step_input_signature=cross_step_signatures.get(step_id),
            )
            if signature:
                signatures[step_id] = signature
        return signatures

    def _sql_draft_step_graph_contract_support(self, sql_draft: SqlDraft) -> dict[str, bool]:
        support: dict[str, bool] = {}
        for step in sql_draft.steps:
            step_id = str(step.step_id or "").strip()
            if not step_id:
                continue
            support[step_id] = self._sql_step_supports_step_graph_contract(step)
        return support

    def _sql_step_supports_step_graph_contract(self, step: SqlDraftStep) -> bool:
        derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
        execution_mode = str(step.execution_mode or "").strip().lower()
        if execution_mode not in {"sql", "derived"}:
            return False
        source = str(derived_spec.get("source") or "").strip().lower()
        if source == "logical_plan_compiler":
            return True
        if str(derived_spec.get("compiled_step_graph_signature") or "").strip():
            return True
        if str(derived_spec.get("compiled_terminal_node_type") or "").strip():
            return True
        for key in (
            "compiled_wrapper_chain",
            "compiled_post_node_chain",
            "compiled_cross_step_input_nodes",
        ):
            payload = derived_spec.get(key)
            if isinstance(payload, list) and payload:
                return True
        return False

    def _logical_plan_step_terminal_node_types(self, logical_plan: LogicalPlan) -> dict[str, str]:
        terminal_types: dict[str, str] = {}
        step_nodes_map: dict[str, list[LogicalPlanNode]] = {}
        for node in logical_plan.nodes:
            metadata = node.metadata if isinstance(node.metadata, dict) else {}
            step_id = str(metadata.get("step_id") or "").strip()
            if not step_id:
                continue
            step_nodes_map.setdefault(step_id, []).append(node)

        for step_id, step_nodes in step_nodes_map.items():
            terminal_node_id = self._logical_plan_step_output_node_id(logical_plan, step_nodes)
            if not terminal_node_id:
                continue
            terminal_node = next(
                (node for node in step_nodes if node.node_id == terminal_node_id), None
            )
            if terminal_node is not None and str(terminal_node.node_type or "").strip():
                terminal_types[step_id] = str(terminal_node.node_type or "").strip()
        return terminal_types

    def _compiled_chain_signature(self, payload: Any) -> str | None:
        return self._compiler_contract_service.compiled_chain_signature(payload)

    def _split_chain_signature(self, signature: str | None) -> list[str]:
        return [part.strip() for part in str(signature or "").split("->") if part.strip()]

    def _compact_chain_nodes(self, nodes: list[str]) -> list[str]:
        compacted: list[str] = []
        for node in nodes:
            if compacted and compacted[-1] == node:
                continue
            compacted.append(node)
        return compacted

    def _chain_signature_variants(
        self,
        signature: str | None,
        *,
        wrapper_materialization: bool = False,
        ignore_trailing_limit: bool = False,
        ignore_trailing_sort: bool = False,
    ) -> set[str]:
        nodes = self._split_chain_signature(signature)
        if not nodes:
            return set()
        variants: set[str] = set()
        candidates = [nodes, self._compact_chain_nodes(nodes)]
        if ignore_trailing_limit:
            candidates.extend(
                candidate[:-1]
                for candidate in list(candidates)
                if candidate and candidate[-1] == "limit"
            )
        if ignore_trailing_sort:
            candidates.extend(
                candidate[:-1]
                for candidate in list(candidates)
                if candidate and candidate[-1] == "sort"
            )
        for candidate in candidates:
            if candidate:
                variants.add(" -> ".join(candidate))
        if wrapper_materialization and all(node in {"cte", "subquery"} for node in nodes):
            materialized_nodes = ["materialized_wrapper" for _node in nodes]
            variants.add(" -> ".join(materialized_nodes))
            variants.add(" -> ".join(self._compact_chain_nodes(materialized_nodes)))
        return {variant for variant in variants if variant}

    def _wrapper_chain_signatures_equivalent(
        self, expected: str | None, observed: str | None
    ) -> bool:
        expected_variants = self._chain_signature_variants(expected)
        observed_variants = self._chain_signature_variants(observed)
        if expected_variants and observed_variants and expected_variants & observed_variants:
            return True
        expected_nodes = self._split_chain_signature(expected)
        observed_nodes = self._split_chain_signature(observed)
        if not expected_nodes or not observed_nodes:
            return False
        if (
            len(observed_nodes) > len(expected_nodes)
            and observed_nodes[-len(expected_nodes) :] == expected_nodes
        ):
            leading_nodes = observed_nodes[: -len(expected_nodes)]
            if leading_nodes and all(node == "cte" for node in leading_nodes):
                return True
        if (
            len(expected_nodes) > len(observed_nodes)
            and expected_nodes[: len(observed_nodes)] == observed_nodes
        ):
            trailing_nodes = expected_nodes[len(observed_nodes) :]
            if trailing_nodes and all(node == "subquery" for node in trailing_nodes):
                return True
        return False

    def _normalize_source_step_graph_signature(self, signature: str | None) -> str:
        return re.sub(r" \| wrapper=cte(?= \||$)", "", str(signature or "").strip())

    def _post_chain_signatures_equivalent(self, expected: str | None, observed: str | None) -> bool:
        expected_variants = self._chain_signature_variants(expected, ignore_trailing_limit=True)
        observed_variants = self._chain_signature_variants(
            observed,
            ignore_trailing_limit=True,
            ignore_trailing_sort=True,
        )
        if expected_variants and observed_variants and expected_variants & observed_variants:
            return True
        # Suffix equivalence: if the expected chain is a suffix of the observed
        # chain, the leading nodes are implicit prerequisites (e.g. window is a
        # prerequisite for a ranking sort).
        expected_nodes = self._split_chain_signature(expected)
        observed_nodes = self._split_chain_signature(observed)
        if (
            expected_nodes
            and observed_nodes
            and len(observed_nodes) > len(expected_nodes)
            and observed_nodes[-len(expected_nodes) :] == expected_nodes
        ):
            leading_nodes = observed_nodes[: -len(expected_nodes)]
            if all(node in {"window", "having", "cte"} for node in leading_nodes):
                return True
        expected_without_trailing_limit = list(expected_nodes)
        if expected_without_trailing_limit and expected_without_trailing_limit[-1] == "limit":
            expected_without_trailing_limit = expected_without_trailing_limit[:-1]
        observed_without_trailing_sort = list(observed_nodes)
        if observed_without_trailing_sort and observed_without_trailing_sort[-1] == "sort":
            observed_without_trailing_sort = observed_without_trailing_sort[:-1]
        if (
            expected_without_trailing_limit == ["sort"]
            and observed_without_trailing_sort == ["window"]
        ):
            return True
        return False

    def _step_graph_signatures_equivalent(self, expected: str | None, observed: str | None) -> bool:
        expected_parts = self._step_graph_signature_parts(expected)
        observed_parts = self._step_graph_signature_parts(observed)
        if not expected_parts or not observed_parts:
            return False
        for key, expected_value in expected_parts.items():
            observed_value = observed_parts.get(key)
            if not observed_value:
                return False
            if key == "wrapper":
                if not self._wrapper_chain_signatures_equivalent(expected_value, observed_value):
                    return False
                continue
            if key == "post":
                if not self._post_chain_signatures_equivalent(expected_value, observed_value):
                    return False
                continue
            if key == "terminal":
                if observed_value == expected_value:
                    continue
                expected_post_nodes = set(self._split_chain_signature(expected_parts.get("post")))
                observed_post_nodes = set(self._split_chain_signature(observed_parts.get("post")))
                post_nodes = expected_post_nodes | observed_post_nodes
                if (
                    post_nodes
                    and expected_value in post_nodes
                    and observed_value in post_nodes
                    and self._post_chain_signatures_equivalent(
                        expected_parts.get("post"),
                        observed_parts.get("post"),
                    )
                ):
                    continue
                return False
            if observed_value != expected_value:
                return False
        return True

    def _step_graph_signature_parts(self, signature: str | None) -> dict[str, str]:
        parts: dict[str, str] = {}
        for fragment in str(signature or "").split(" | "):
            if "=" not in fragment:
                continue
            key, value = fragment.split("=", 1)
            key = key.strip()
            value = value.strip()
            if key and value:
                parts[key] = value
        return parts

    def _compiled_plan_segment_signature(self, payload: Any) -> str | None:
        return self._compiler_contract_service.compiled_plan_segment_signature(payload)

    def _step_graph_signature(
        self,
        *,
        terminal_type: str | None,
        wrapper_signature: str | None,
        post_signature: str | None,
        dependency_signature: str | None,
        cross_step_input_signature: str | None,
    ) -> str | None:
        parts: list[str] = []
        normalized_terminal = str(terminal_type or "").strip()
        if normalized_terminal:
            parts.append(f"terminal={normalized_terminal}")
        if wrapper_signature:
            parts.append(f"wrapper={wrapper_signature}")
        if post_signature:
            parts.append(f"post={post_signature}")
        if dependency_signature:
            parts.append(f"deps={dependency_signature}")
        if cross_step_input_signature:
            parts.append(f"xstep={cross_step_input_signature}")
        if not parts:
            return None
        return " | ".join(parts)

    def _logical_plan_step_terminal_node_id(self, step_nodes: list[LogicalPlanNode]) -> str | None:
        if not step_nodes:
            return None
        step_node_ids = {node.node_id for node in step_nodes}
        terminal_node_ids = [
            node.node_id
            for node in step_nodes
            if not any(input_id in step_node_ids for input_id in (node.inputs or []))
        ]
        if len(terminal_node_ids) != 1:
            return None
        return terminal_node_ids[0]

    def _logical_plan_step_node_chain(
        self, step_nodes: list[LogicalPlanNode], terminal_node_id: str
    ) -> set[str]:
        step_node_map = {node.node_id: node for node in step_nodes}
        step_node_ids = set(step_node_map)
        visited: set[str] = set()
        pending: list[str] = [terminal_node_id]
        while pending:
            node_id = pending.pop()
            if node_id in visited:
                continue
            visited.add(node_id)
            node = step_node_map.get(node_id)
            if node is None:
                continue
            for input_id in node.inputs or []:
                if input_id in step_node_ids and input_id not in visited:
                    pending.append(input_id)
        return visited

    def _logical_plan_step_output_node_id(
        self,
        logical_plan: LogicalPlan,
        step_nodes: list[LogicalPlanNode],
    ) -> str | None:
        if not step_nodes:
            return None
        step_node_ids = {node.node_id for node in step_nodes}
        referenced_inputs = {
            input_id
            for node in step_nodes
            for input_id in (node.inputs or [])
            if input_id in step_node_ids
        }
        output_node_ids = [node_id for node_id in step_node_ids if node_id not in referenced_inputs]
        if len(output_node_ids) == 1:
            return output_node_ids[0]
        if logical_plan.root_node_id and logical_plan.root_node_id in output_node_ids:
            return logical_plan.root_node_id
        return None

    def _logical_plan_step_ordered_chain(
        self,
        step_nodes: list[LogicalPlanNode],
        terminal_node_id: str,
    ) -> list[LogicalPlanNode]:
        step_node_map = {node.node_id: node for node in step_nodes}
        ordered_ids: list[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def visit(node_id: str) -> None:
            if node_id in visited or node_id not in step_node_map:
                return
            if node_id in visiting:
                return
            visiting.add(node_id)
            node = step_node_map[node_id]
            for input_id in node.inputs or []:
                if input_id in step_node_map:
                    visit(input_id)
            visiting.remove(node_id)
            visited.add(node_id)
            ordered_ids.append(node_id)

        visit(terminal_node_id)
        return [step_node_map[node_id] for node_id in ordered_ids if node_id in step_node_map]

    def _dependency_contract_signature(self, payload: Any) -> str | None:
        dependency_contract = self._normalize_llm_plan_dependency_contract(payload)
        if not dependency_contract:
            return None
        fragments: list[str] = []
        for item in dependency_contract:
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            binding_dimension = str(item.get("binding_dimension") or "").strip()
            if not source_step_id or not role:
                continue
            fragment = f"{source_step_id}[{role}]"
            if binding_dimension:
                fragment = f"{fragment}:{binding_dimension}"
            fragments.append(fragment)
        if not fragments:
            return None
        return " -> ".join(fragments)

    def _dependency_contract_key_counts(
        self, dependency_contract: list[dict[str, Any]]
    ) -> dict[tuple[str, str], int]:
        counts: dict[tuple[str, str], int] = {}
        for item in dependency_contract:
            if not isinstance(item, dict):
                continue
            source_step_id = str(item.get("source_step_id") or "").strip()
            role = str(item.get("role") or "").strip()
            if not source_step_id or not role:
                continue
            key = (source_step_id, role)
            counts[key] = counts.get(key, 0) + 1
        return counts

    def _binding_dimension_node_token(self, binding_dimension: str) -> str:
        normalized = re.sub(r"\W+", "_", binding_dimension.strip(), flags=re.UNICODE).strip("_")
        return normalized or "binding"

    def _cross_step_output_node_id(
        self,
        *,
        source_step_id: str,
        role: str,
        binding_dimension: str = "",
        dependency_key_counts: dict[tuple[str, str], int] | None = None,
    ) -> str:
        node_id = f"{source_step_id}_{role}"
        if (
            dependency_key_counts
            and dependency_key_counts.get((source_step_id, role), 0) > 1
            and binding_dimension
        ):
            return f"{node_id}_{self._binding_dimension_node_token(binding_dimension)}"
        return node_id

    def _scope_primary_sql_target_table_drift(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> dict[str, Any] | None:
        return self._scope_contract_policy.scope_primary_sql_target_table_drift(
            request,
            semantic,
            sql_draft,
            join_path_candidates,
            dimension_map,
        )

    def _scope_step_target_table_drifts(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        *,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return self._scope_contract_policy.scope_step_target_table_drifts(
            request,
            semantic,
            sql_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )

    def _scope_derived_source_step_drifts(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        sql_draft: SqlDraft | None,
        *,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[dict[str, Any]]:
        return self._scope_contract_policy.scope_derived_source_step_drifts(
            request,
            semantic,
            sql_draft,
            join_path_candidates=join_path_candidates,
            dimension_map=dimension_map,
        )

    def _primary_sql_target_table(self, sql_draft: SqlDraft | None) -> str | None:
        return self._scope_contract_policy.primary_sql_target_table(sql_draft)

    def _step_primary_sql_target_table(self, step: Any) -> str | None:
        return self._scope_contract_policy.step_primary_sql_target_table(step)

    def _derived_source_step_ids(self, step: Any) -> list[str]:
        return self._scope_contract_policy.derived_source_step_ids(step)

    def _scope_allowed_primary_tables(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
        join_path_candidates: Any,
        dimension_map: dict[str, Any],
    ) -> list[str]:
        return self._scope_contract_policy.scope_allowed_primary_tables(
            request,
            semantic,
            join_path_candidates,
            dimension_map,
        )

    def _scope_anchor_tables(
        self,
        request: StructuredQueryRequest,
        dimension_map: dict[str, Any],
    ) -> set[str]:
        return self._scope_contract_policy.scope_anchor_tables(request, dimension_map)

    def _reachable_scope_tables(
        self,
        scope_anchor_tables: set[str],
        join_path_candidates: Any,
    ) -> set[str]:
        return self._scope_contract_policy.reachable_scope_tables(
            scope_anchor_tables,
            join_path_candidates,
        )

    def _join_path_table_set(self, join_path_candidates: Any) -> set[str]:
        return self._scope_contract_policy.join_path_table_set(join_path_candidates)

    def _join_path_sets(self, join_path_candidates: Any) -> list[set[str]]:
        return self._scope_contract_policy.join_path_sets(join_path_candidates)

    def _filter_dimension_name(self, filter_condition: Any) -> str:
        return self._scope_contract_policy.filter_dimension_name(filter_condition)

    def _filter_operator(self, filter_condition: Any) -> str:
        return self._scope_contract_policy.filter_operator(filter_condition)

    def _filter_value(self, filter_condition: Any) -> Any:
        return self._scope_contract_policy.filter_value(filter_condition)

    def _filter_conditions_conflict(self, left: Any, right: Any) -> bool:
        return self._scope_contract_policy.filter_conditions_conflict(left, right)

    def _filter_value_members(self, operator: str, value: Any) -> set[str] | None:
        return self._scope_contract_policy.filter_value_members(operator, value)

    def _normalize_filter_value(self, value: Any) -> str:
        return self._scope_contract_policy.normalize_filter_value(value)
