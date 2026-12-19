"""Session diagnostics / timing / handoff-highlight computation.

Extracted from QueryService to reduce God-class size. All methods are
pure computations over serialized DTOs – no database I/O.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.domain.sql.compiler_contracts import SQLCompilerContractService
from app.domain.sql.repair_artifacts import SQLRepairArtifactService
from app.models.enums import ExecutionErrorType, QuerySessionStatus
from app.models.query_contracts import (
    SqlDraft,
)
from app.models.query_session_schemas import (
    QuerySessionBriefingRead,
    QuerySessionEvidencePackRead,
    QuerySessionRead,
)
from app.models.result_schemas import (
    ExecutionResult,
)


class SessionDiagnosticsService:
    """Stateless service that computes diagnostics, timing summaries,
    approval analysis, and handoff highlights for query sessions."""

    # Security guards that MUST hard-block execution (matches QueryService).
    APPROVAL_HARD_BLOCK_GUARD_CODES = {
        "denied_sensitive_field_access",
        "user_filter_conflicts_with_role_scope",
        "role_scope_filter_unenforceable",
        "role_scope_policy_dimension_not_found",
        "role_scope_join_path_unresolved",
        "role_scope_business_object_unreachable",
        "role_scope_table_coverage_gap",
        "role_scope_sql_target_table_gap",
        "role_scope_primary_target_table_drift",
        "role_scope_step_target_table_drift",
        "role_scope_derived_source_step_drift",
        "raw_business_object_for_metric_query",
        "business_object_outside_grounding_scope",
        "high_scan_without_time_range",
        "multi_table_scan_without_focus",
        "unsupported_logical_node_type",
    }
    UNDERSTANDING_APPROVAL_CRITICAL_SLOTS = {
        "intent_type",
        "metrics",
        "dimensions",
        "time_range",
        "business_object",
    }

    def __init__(
        self, repair_artifact_service: SQLRepairArtifactService | None = None
    ) -> None:
        self.repair_artifact_service = repair_artifact_service or SQLRepairArtifactService()
        self.compiler_contract_service = SQLCompilerContractService()

    # ── repair statistics ──────────────────────────────

    def top_named_counter_key(self, counts: dict[str, int]) -> str | None:
        if not counts:
            return None
        return max(counts.items(), key=lambda item: (item[1], item[0]))[0]

    def summarize_repair_attempts(self, repair_attempts: list[Any]) -> dict[str, Any]:
        repair_attempt_payloads = [
            self.repair_attempt_payload(attempt) for attempt in repair_attempts
        ]
        category_counts: dict[str, int] = {}
        layer_counts: dict[str, int] = {}
        window_reason_counts: dict[str, int] = {}
        window_failure_node_kind_counts: dict[str, int] = {}
        role_scope_alignment_scope_counts: dict[str, int] = {}
        preflight_count = 0
        runtime_count = 0
        succeeded_count = 0
        failed_count = 0
        skipped_count = 0

        for attempt in repair_attempt_payloads:
            trigger = attempt.get("trigger")
            if trigger == "preflight":
                preflight_count += 1
            else:
                runtime_count += 1

            status = attempt.get("status")
            if status == "succeeded":
                succeeded_count += 1
            elif status == "failed":
                failed_count += 1
            elif status == "skipped":
                skipped_count += 1

            for category in self.repair_artifact_service.classify_attempt_categories(attempt):
                category_counts[category] = category_counts.get(category, 0) + 1
            layer = self.repair_artifact_service.classify_attempt_layer(attempt)
            if layer:
                layer_counts[layer] = layer_counts.get(layer, 0) + 1
            window_reason = self.repair_artifact_service.classify_attempt_window_reason(attempt)
            if window_reason:
                window_reason_counts[window_reason] = window_reason_counts.get(window_reason, 0) + 1
            window_failure_node_kind = (
                self.repair_artifact_service.classify_attempt_window_failure_node_kind(attempt)
            )
            if window_failure_node_kind:
                window_failure_node_kind_counts[window_failure_node_kind] = (
                    window_failure_node_kind_counts.get(window_failure_node_kind, 0) + 1
                )
            for scope in self.repair_artifact_service.classify_attempt_role_scope_alignment_scopes(
                attempt
            ):
                role_scope_alignment_scope_counts[scope] = (
                    role_scope_alignment_scope_counts.get(scope, 0) + 1
                )

        latest_attempt = repair_attempt_payloads[-1] if repair_attempt_payloads else None
        top_category = self.top_named_counter_key(category_counts)
        top_layer = self.top_named_counter_key(layer_counts)
        top_window_reason = self.top_named_counter_key(window_reason_counts)
        top_window_failure_node_kind = self.top_named_counter_key(window_failure_node_kind_counts)
        top_role_scope_alignment_scope = self.top_named_counter_key(
            role_scope_alignment_scope_counts
        )
        latest_categories = self.repair_artifact_service.classify_attempt_categories(
            latest_attempt
        )
        latest_layer = self.repair_artifact_service.classify_attempt_layer(latest_attempt)
        latest_draft_sources = self.repair_artifact_service.classify_attempt_draft_sources(
            latest_attempt
        )
        latest_window_reason = self.repair_artifact_service.classify_attempt_window_reason(
            latest_attempt
        )
        latest_window_scope = self.repair_artifact_service.classify_attempt_window_scope(
            latest_attempt
        )
        latest_window_failure_node_kind = (
            self.repair_artifact_service.classify_attempt_window_failure_node_kind(
                latest_attempt
            )
        )
        latest_role_scope_alignment_target = (
            self.repair_artifact_service.classify_attempt_role_scope_alignment_target(
                latest_attempt
            )
        )
        latest_role_scope_alignment_scopes = (
            self.repair_artifact_service.classify_attempt_role_scope_alignment_scopes(
                latest_attempt
            )
        )
        latest_role_scope_alignment_step_ids = (
            self.repair_artifact_service.classify_attempt_role_scope_alignment_step_ids(
                latest_attempt
            )
        )
        latest_role_scope_alignment_derived_step_ids = (
            self.repair_artifact_service.classify_attempt_role_scope_alignment_derived_step_ids(
                latest_attempt
            )
        )
        latest_role_scope_alignment_remaining_scopes = (
            self.repair_artifact_service.classify_attempt_role_scope_alignment_remaining_scopes(
                latest_attempt
            )
        )
        latest_role_scope_alignment_resolved = (
            self.repair_artifact_service.classify_attempt_role_scope_alignment_resolved(
                latest_attempt
            )
        )
        latest_status = latest_attempt.get("status") if isinstance(latest_attempt, dict) else None
        latest_trigger = latest_attempt.get("trigger") if isinstance(latest_attempt, dict) else None
        latest_window_transition = (
            latest_attempt.get("ranking_window_function_transition")
            if isinstance(latest_attempt, dict)
            and isinstance(latest_attempt.get("ranking_window_function_transition"), dict)
            else None
        )
        return {
            "repair_attempt_count": len(repair_attempt_payloads),
            "preflight_repair_attempt_count": preflight_count,
            "runtime_repair_attempt_count": runtime_count,
            "repair_succeeded_count": succeeded_count,
            "repair_failed_count": failed_count,
            "repair_skipped_count": skipped_count,
            "repair_category_counts": category_counts,
            "repair_layer_counts": layer_counts,
            "window_repair_reason_counts": window_reason_counts,
            "window_failure_node_kind_counts": window_failure_node_kind_counts,
            "top_repair_category": top_category,
            "top_repair_category_label": self.repair_artifact_service.label_for_category(
                top_category
            ),
            "top_repair_layer": top_layer,
            "top_repair_layer_label": self.repair_artifact_service.label_for_layer(top_layer),
            "top_window_repair_reason": top_window_reason,
            "top_window_repair_reason_label": (
                self.repair_artifact_service.label_for_window_repair_reason(top_window_reason)
            ),
            "top_window_failure_node_kind": top_window_failure_node_kind,
            "top_window_failure_node_kind_label": (
                self.repair_artifact_service.label_for_window_failure_node_kind(
                    top_window_failure_node_kind
                )
            ),
            "top_role_scope_alignment_scope": top_role_scope_alignment_scope,
            "latest_repair_status": latest_status,
            "latest_repair_trigger": latest_trigger,
            "latest_repair_categories": latest_categories,
            "latest_repair_category_labels": [
                self.repair_artifact_service.label_for_category(category)
                for category in latest_categories
            ],
            "latest_repair_layer": latest_layer,
            "latest_repair_layer_label": self.repair_artifact_service.label_for_layer(
                latest_layer
            ),
            "latest_repair_draft_sources": latest_draft_sources,
            "latest_window_repair_reason": latest_window_reason,
            "latest_window_repair_reason_label": (
                self.repair_artifact_service.label_for_window_repair_reason(
                    latest_window_reason
                )
            ),
            "latest_window_repair_scope": latest_window_scope,
            "latest_window_failure_node_kind": latest_window_failure_node_kind,
            "latest_window_failure_node_kind_label": (
                self.repair_artifact_service.label_for_window_failure_node_kind(
                    latest_window_failure_node_kind
                )
            ),
            "latest_ranking_window_function_transition": latest_window_transition,
            "role_scope_alignment_scope_counts": role_scope_alignment_scope_counts,
            "latest_role_scope_alignment_target": latest_role_scope_alignment_target,
            "latest_role_scope_alignment_scopes": latest_role_scope_alignment_scopes,
            "latest_role_scope_alignment_step_ids": latest_role_scope_alignment_step_ids,
            "latest_role_scope_alignment_derived_step_ids": latest_role_scope_alignment_derived_step_ids,
            "latest_role_scope_alignment_remaining_scopes": latest_role_scope_alignment_remaining_scopes,
            "latest_role_scope_alignment_resolved": latest_role_scope_alignment_resolved,
        }

    @staticmethod
    def repair_attempt_payload(attempt: Any) -> dict[str, Any]:
        if isinstance(attempt, dict):
            return dict(attempt)
        model_dump = getattr(attempt, "model_dump", None)
        if callable(model_dump):
            payload = model_dump(mode="json")
            return payload if isinstance(payload, dict) else {}
        return {}

    # ── approval diagnostics ───────────────────────────

    def build_approval_diagnostics(self, session: QuerySessionRead) -> dict[str, Any]:
        sql_draft = session.sql_draft if isinstance(session.sql_draft, SqlDraft) else None
        steps = sql_draft.steps if isinstance(sql_draft, SqlDraft) else []
        diagnostics = self.build_approval_diagnostics_from_steps(steps)
        logical_plan = None
        query_plan_payload: Any = getattr(session, "query_plan", None)
        if isinstance(query_plan_payload, dict):
            logical_plan = query_plan_payload.get("logical_plan")
        elif query_plan_payload is not None:
            logical_plan = getattr(query_plan_payload, "logical_plan", None)
        guard_flags = self._logical_plan_guard_flags(logical_plan)
        validation_errors = self._logical_plan_validation_errors(logical_plan)
        hard_block_codes = [
            str(item.get("code"))
            for item in guard_flags
            if str(item.get("code") or "") in self.APPROVAL_HARD_BLOCK_GUARD_CODES
            and str(item.get("severity") or "high").strip().lower() == "high"
        ]
        understanding_low_confidence_slots = self._understanding_low_confidence_slots(session)
        planning_signal_trace = self._planning_signal_trace(session)
        suppressed_planning_signals = [
            item
            for item in planning_signal_trace
            if isinstance(item, dict) and str(item.get("decision") or "").strip() == "suppressed"
        ]
        understanding_critical_low_confidence_slots = [
            item
            for item in understanding_low_confidence_slots
            if str(item.get("slot") or "") in self.UNDERSTANDING_APPROVAL_CRITICAL_SLOTS
        ]
        diagnostics.update(
            {
                "logical_plan_guard_flag_count": len(guard_flags),
                "logical_plan_validation_error_count": len(validation_errors),
                "approval_guard_blocker_count": len(hard_block_codes),
                "approval_guard_blocker_codes": hard_block_codes,
                "approval_guard_hard_blocked": bool(hard_block_codes),
                "understanding_low_confidence_slot_count": len(understanding_low_confidence_slots),
                "understanding_low_confidence_slots": understanding_low_confidence_slots,
                "understanding_critical_low_confidence_slot_count": len(
                    understanding_critical_low_confidence_slots
                ),
                "planning_signal_count": len(planning_signal_trace),
                "planning_suppressed_signal_count": len(suppressed_planning_signals),
                "planning_suppressed_paths": [
                    str(item.get("path") or "").strip()
                    for item in suppressed_planning_signals
                    if str(item.get("path") or "").strip()
                ],
            }
        )
        if hard_block_codes:
            self.set_approval_attention_level(diagnostics, "high")
        elif any(
            float(item.get("score", 1.0) or 1.0) < 0.45
            for item in understanding_critical_low_confidence_slots
        ):
            self.set_approval_attention_level(diagnostics, "high")
        elif understanding_critical_low_confidence_slots and str(
            diagnostics.get("approval_attention_level") or "normal"
        ) in {"normal", "low"}:
            self.set_approval_attention_level(diagnostics, "medium")
        elif (
            understanding_low_confidence_slots
            and str(diagnostics.get("approval_attention_level") or "normal") == "normal"
        ):
            self.set_approval_attention_level(diagnostics, "medium")
        elif (
            suppressed_planning_signals
            and str(diagnostics.get("approval_attention_level") or "normal") == "normal"
        ):
            self.set_approval_attention_level(diagnostics, "medium")
        elif (guard_flags or validation_errors) and str(
            diagnostics.get("approval_attention_level") or "normal"
        ) in {"normal", "low"}:
            self.set_approval_attention_level(diagnostics, "medium")
        return diagnostics

    def build_approval_diagnostics_from_sql_draft_payload(self, sql_draft: Any) -> dict[str, Any]:
        steps = sql_draft.get("steps", []) if isinstance(sql_draft, dict) else []
        return self.build_approval_diagnostics_from_steps(steps)

    def build_approval_diagnostics_from_steps(self, steps: list[Any]) -> dict[str, Any]:
        steps = [step for step in steps if isinstance(step, dict) or step is not None]
        target_tables: set[str] = set()
        high_risk_step_count = 0
        high_scan_step_count = 0
        sensitive_field_count = 0
        sensitive_step_count = 0
        runtime_binding_count = 0
        runtime_binding_step_count = 0
        join_path_risk_step_count = 0
        cross_table_metric_step_count = 0
        compiled_wrapper_chain_counts: dict[str, int] = {}
        compiled_post_chain_counts: dict[str, int] = {}
        compiled_dependency_chain_counts: dict[str, int] = {}
        compiled_cross_step_input_counts: dict[str, int] = {}
        compiled_source_step_graph_counts: dict[str, int] = {}
        compiled_step_graph_counts: dict[str, int] = {}
        compiled_plan_segment_counts: dict[str, int] = {}
        compiled_wrapper_chain_step_count = 0
        compiled_post_chain_step_count = 0
        compiled_operator_chain_step_count = 0
        compiled_dependency_chain_step_count = 0
        compiled_cross_step_input_step_count = 0
        compiled_source_step_graph_step_count = 0
        compiled_step_graph_step_count = 0
        compiled_plan_segment_step_count = 0

        for step in steps:
            risk_level = self._step_value(step, "risk_level", None)
            estimated_scan_level = self._step_value(step, "estimated_scan_level", None)
            sensitive_fields = self._step_value(step, "sensitive_fields", []) or []
            runtime_bindings = self._step_value(step, "runtime_bindings", []) or []
            risk_summary = self._step_value(step, "risk_summary", []) or []
            target_tables_payload = self._step_value(step, "target_tables", []) or []
            derived_spec = self._step_value(step, "derived_spec", {}) or {}
            if risk_level == "high":
                high_risk_step_count += 1
            if estimated_scan_level == "high":
                high_scan_step_count += 1
            if sensitive_fields:
                sensitive_step_count += 1
                sensitive_field_count += len(sensitive_fields)
            if runtime_bindings:
                runtime_binding_step_count += 1
                runtime_binding_count += len(runtime_bindings)
            if any("未找到可用关联路径" in str(risk) for risk in risk_summary):
                join_path_risk_step_count += 1
            if any("多指标来自不同事实表" in str(risk) for risk in risk_summary):
                cross_table_metric_step_count += 1
            target_tables.update(str(table) for table in target_tables_payload if table)

            if isinstance(derived_spec, dict):
                wrapper_chain = self._compiled_chain_signature(
                    derived_spec.get("compiled_wrapper_chain")
                )
                post_chain = self._compiled_chain_signature(
                    derived_spec.get("compiled_post_node_chain")
                )
                dependency_chain = self._compiled_dependency_signature(
                    derived_spec.get("compiled_dependency_contract")
                )
                cross_step_input_chain = self._compiled_cross_step_input_signature(
                    derived_spec.get("compiled_cross_step_input_nodes")
                )
                source_step_graph_chain = str(
                    derived_spec.get("compiled_source_step_graph_signature") or ""
                ).strip()
                step_graph_signature = str(
                    derived_spec.get("compiled_step_graph_signature") or ""
                ).strip()
                plan_segment_signature = self._compiled_plan_segment_signature(
                    derived_spec.get("compiled_plan_segment")
                )
                if wrapper_chain:
                    compiled_wrapper_chain_step_count += 1
                    compiled_wrapper_chain_counts[wrapper_chain] = (
                        compiled_wrapper_chain_counts.get(wrapper_chain, 0) + 1
                    )
                if post_chain:
                    compiled_post_chain_step_count += 1
                    compiled_post_chain_counts[post_chain] = (
                        compiled_post_chain_counts.get(post_chain, 0) + 1
                    )
                if dependency_chain:
                    compiled_dependency_chain_step_count += 1
                    compiled_dependency_chain_counts[dependency_chain] = (
                        compiled_dependency_chain_counts.get(dependency_chain, 0) + 1
                    )
                if cross_step_input_chain:
                    compiled_cross_step_input_step_count += 1
                    compiled_cross_step_input_counts[cross_step_input_chain] = (
                        compiled_cross_step_input_counts.get(cross_step_input_chain, 0) + 1
                    )
                if source_step_graph_chain:
                    compiled_source_step_graph_step_count += 1
                    compiled_source_step_graph_counts[source_step_graph_chain] = (
                        compiled_source_step_graph_counts.get(source_step_graph_chain, 0) + 1
                    )
                if step_graph_signature:
                    compiled_step_graph_step_count += 1
                    compiled_step_graph_counts[step_graph_signature] = (
                        compiled_step_graph_counts.get(step_graph_signature, 0) + 1
                    )
                if plan_segment_signature:
                    compiled_plan_segment_step_count += 1
                    compiled_plan_segment_counts[plan_segment_signature] = (
                        compiled_plan_segment_counts.get(plan_segment_signature, 0) + 1
                    )
                if wrapper_chain or post_chain or cross_step_input_chain:
                    compiled_operator_chain_step_count += 1

        attention_level = "normal"
        if (
            high_risk_step_count > 0
            or high_scan_step_count > 0
            or sensitive_field_count > 0
            or join_path_risk_step_count > 0
        ):
            attention_level = "high"
        elif (
            runtime_binding_count > 0
            or cross_table_metric_step_count > 0
            or len(target_tables) >= 2
        ):
            attention_level = "medium"
        elif len(steps) > 1:
            attention_level = "low"

        attention_labels = {
            "normal": "常规",
            "low": "轻度关注",
            "medium": "重点关注",
            "high": "高风险",
        }
        return {
            "approval_step_count": len(steps),
            "approval_target_table_count": len(target_tables),
            "approval_high_risk_step_count": high_risk_step_count,
            "approval_high_scan_step_count": high_scan_step_count,
            "approval_sensitive_step_count": sensitive_step_count,
            "approval_sensitive_field_count": sensitive_field_count,
            "approval_runtime_binding_step_count": runtime_binding_step_count,
            "approval_runtime_binding_count": runtime_binding_count,
            "approval_join_path_risk_step_count": join_path_risk_step_count,
            "approval_cross_table_metric_step_count": cross_table_metric_step_count,
            "approval_compiled_wrapper_chain_step_count": compiled_wrapper_chain_step_count,
            "approval_compiled_post_chain_step_count": compiled_post_chain_step_count,
            "approval_compiled_operator_chain_step_count": compiled_operator_chain_step_count,
            "approval_compiled_dependency_chain_step_count": compiled_dependency_chain_step_count,
            "approval_compiled_cross_step_input_step_count": compiled_cross_step_input_step_count,
            "approval_compiled_source_step_graph_step_count": compiled_source_step_graph_step_count,
            "approval_compiled_step_graph_step_count": compiled_step_graph_step_count,
            "approval_compiled_plan_segment_step_count": compiled_plan_segment_step_count,
            "approval_compiled_wrapper_chain_counts": compiled_wrapper_chain_counts,
            "approval_compiled_post_chain_counts": compiled_post_chain_counts,
            "approval_compiled_dependency_chain_counts": compiled_dependency_chain_counts,
            "approval_compiled_cross_step_input_counts": compiled_cross_step_input_counts,
            "approval_compiled_source_step_graph_counts": compiled_source_step_graph_counts,
            "approval_compiled_step_graph_counts": compiled_step_graph_counts,
            "approval_compiled_plan_segment_counts": compiled_plan_segment_counts,
            "top_compiled_wrapper_chain": self.top_named_counter_key(compiled_wrapper_chain_counts),
            "top_compiled_post_chain": self.top_named_counter_key(compiled_post_chain_counts),
            "top_compiled_dependency_chain": self.top_named_counter_key(
                compiled_dependency_chain_counts
            ),
            "top_compiled_cross_step_input": self.top_named_counter_key(
                compiled_cross_step_input_counts
            ),
            "top_compiled_source_step_graph": self.top_named_counter_key(
                compiled_source_step_graph_counts
            ),
            "top_compiled_step_graph": self.top_named_counter_key(compiled_step_graph_counts),
            "top_compiled_plan_segment": self.top_named_counter_key(compiled_plan_segment_counts),
            "approval_attention_level": attention_level,
            "approval_attention_level_label": attention_labels.get(attention_level, "待识别"),
            "approval_review_required": attention_level in {"medium", "high"},
        }

    def _compiled_chain_signature(self, payload: Any) -> str | None:
        return self.compiler_contract_service.compiled_chain_signature(payload)

    def _compiled_dependency_signature(self, payload: Any) -> str | None:
        return self.compiler_contract_service.compiled_dependency_signature(payload)

    def _compiled_cross_step_input_signature(self, payload: Any) -> str | None:
        return self.compiler_contract_service.compiled_cross_step_input_signature(payload)

    def _compiled_plan_segment_signature(self, payload: Any) -> str | None:
        return self.compiler_contract_service.compiled_plan_segment_signature(payload)

    def _step_value(self, step: Any, key: str, default: Any) -> Any:
        if isinstance(step, dict):
            return step.get(key, default)
        return getattr(step, key, default)

    def set_approval_attention_level(
        self,
        approval_diagnostics: dict[str, Any],
        level: str,
    ) -> None:
        attention_labels = {
            "normal": "常规",
            "low": "轻度关注",
            "medium": "重点关注",
            "high": "高风险",
        }
        approval_diagnostics["approval_attention_level"] = level
        approval_diagnostics["approval_attention_level_label"] = attention_labels.get(
            level, "待识别"
        )
        approval_diagnostics["approval_review_required"] = level in {"medium", "high"}

    def build_approval_review_fragments(self, diagnostics: dict[str, Any]) -> list[str]:
        fragments: list[str] = []
        preflight_repair_count = int(diagnostics.get("preflight_repair_attempt_count", 0) or 0)
        top_repair_category_label = diagnostics.get("top_repair_category_label")
        if preflight_repair_count > 0:
            if isinstance(top_repair_category_label, str) and top_repair_category_label:
                fragments.append(
                    f"审批前已发生 {preflight_repair_count} 次预修复，热点集中在 {top_repair_category_label}"
                )
            else:
                fragments.append(f"审批前已发生 {preflight_repair_count} 次预修复")

        high_risk_step_count = int(diagnostics.get("approval_high_risk_step_count", 0) or 0)
        high_scan_step_count = int(diagnostics.get("approval_high_scan_step_count", 0) or 0)
        if high_risk_step_count > 0 or high_scan_step_count > 0:
            fragments.append(
                f"{high_risk_step_count} 个高风险步骤、{high_scan_step_count} 个高扫描步骤"
            )

        sensitive_field_count = int(diagnostics.get("approval_sensitive_field_count", 0) or 0)
        if sensitive_field_count > 0:
            fragments.append(f"涉及 {sensitive_field_count} 个敏感字段")

        runtime_binding_count = int(diagnostics.get("approval_runtime_binding_count", 0) or 0)
        if runtime_binding_count > 0:
            fragments.append(f"包含 {runtime_binding_count} 个运行时绑定")

        join_path_risk_step_count = int(
            diagnostics.get("approval_join_path_risk_step_count", 0) or 0
        )
        if join_path_risk_step_count > 0:
            fragments.append(f"{join_path_risk_step_count} 个步骤仍存在关联路径风险")

        understanding_low_confidence_slots = diagnostics.get(
            "understanding_low_confidence_slots", []
        )
        if (
            isinstance(understanding_low_confidence_slots, list)
            and understanding_low_confidence_slots
        ):
            slot_labels: list[str] = []
            for item in understanding_low_confidence_slots[:3]:
                if not isinstance(item, dict):
                    continue
                slot_name = self._understanding_slot_label(item.get("slot"))
                score = item.get("score")
                if isinstance(score, (int, float)):
                    slot_labels.append(f"{slot_name}（{float(score):.2f}）")
                else:
                    slot_labels.append(slot_name)
            if slot_labels:
                fragments.append(
                    f"理解阶段仍有 {len(understanding_low_confidence_slots)} 个低置信槽位：{'、'.join(slot_labels)}"
                )

        planning_suppressed_paths = diagnostics.get("planning_suppressed_paths", [])
        if isinstance(planning_suppressed_paths, list) and planning_suppressed_paths:
            unique_paths: list[str] = []
            for item in planning_suppressed_paths:
                path = str(item or "").strip()
                if path and path not in unique_paths:
                    unique_paths.append(path)
            if unique_paths:
                fragments.append(
                    f"planning 已因当前不确定性保守抑制 {len(unique_paths)} 条复杂路径：{'、'.join(unique_paths[:3])}"
                )

        approval_guard_blocker_count = int(diagnostics.get("approval_guard_blocker_count", 0) or 0)
        if approval_guard_blocker_count > 0:
            fragments.append(f"{approval_guard_blocker_count} 个逻辑计划守卫正在阻止直接执行")
        elif int(diagnostics.get("logical_plan_guard_flag_count", 0) or 0) > 0:
            fragments.append(
                f"{int(diagnostics.get('logical_plan_guard_flag_count', 0) or 0)} 个逻辑计划守卫需要先复核"
            )

        target_table_count = int(diagnostics.get("approval_target_table_count", 0) or 0)
        if target_table_count >= 2:
            fragments.append(f"覆盖 {target_table_count} 张目标表")

        compiled_operator_chain_step_count = int(
            diagnostics.get("approval_compiled_operator_chain_step_count", 0) or 0
        )
        compiled_dependency_chain_step_count = int(
            diagnostics.get("approval_compiled_dependency_chain_step_count", 0) or 0
        )
        compiled_cross_step_input_step_count = int(
            diagnostics.get("approval_compiled_cross_step_input_step_count", 0) or 0
        )
        compiled_source_step_graph_step_count = int(
            diagnostics.get("approval_compiled_source_step_graph_step_count", 0) or 0
        )
        compiled_step_graph_step_count = int(
            diagnostics.get("approval_compiled_step_graph_step_count", 0) or 0
        )
        compiled_plan_segment_step_count = int(
            diagnostics.get("approval_compiled_plan_segment_step_count", 0) or 0
        )
        if compiled_operator_chain_step_count > 0:
            wrapper_chain = diagnostics.get("top_compiled_wrapper_chain")
            post_chain = diagnostics.get("top_compiled_post_chain")
            dependency_chain = diagnostics.get("top_compiled_dependency_chain")
            cross_step_input = diagnostics.get("top_compiled_cross_step_input")
            source_step_graph = diagnostics.get("top_compiled_source_step_graph")
            step_graph = diagnostics.get("top_compiled_step_graph")
            plan_segment = diagnostics.get("top_compiled_plan_segment")
            chain_fragments: list[str] = []
            if isinstance(wrapper_chain, str) and wrapper_chain:
                chain_fragments.append(f"包装链 {wrapper_chain}")
            if isinstance(post_chain, str) and post_chain:
                chain_fragments.append(f"后置算子链 {post_chain}")
            if isinstance(dependency_chain, str) and dependency_chain:
                chain_fragments.append(f"依赖链 {dependency_chain}")
            if isinstance(cross_step_input, str) and cross_step_input:
                chain_fragments.append(f"跨步骤输入链 {cross_step_input}")
            if isinstance(source_step_graph, str) and source_step_graph:
                chain_fragments.append(f"上游 step graph 合同 {source_step_graph}")
            if isinstance(step_graph, str) and step_graph:
                chain_fragments.append(f"step graph {step_graph}")
            if isinstance(plan_segment, str) and plan_segment:
                chain_fragments.append(f"计划片段 {plan_segment}")
            if chain_fragments:
                fragments.append(
                    f"{compiled_operator_chain_step_count} 个步骤已进入复杂 operator chain：{'；'.join(chain_fragments[:5])}"
                )
            else:
                fragments.append(
                    f"{compiled_operator_chain_step_count} 个步骤已进入复杂 operator chain"
                )
        elif compiled_plan_segment_step_count > 0:
            plan_segment = diagnostics.get("top_compiled_plan_segment")
            if isinstance(plan_segment, str) and plan_segment:
                fragments.append(
                    f"{compiled_plan_segment_step_count} 个步骤已显式映射到计划片段：{plan_segment}"
                )
        elif compiled_step_graph_step_count > 0:
            step_graph = diagnostics.get("top_compiled_step_graph")
            if isinstance(step_graph, str) and step_graph:
                fragments.append(
                    f"{compiled_step_graph_step_count} 个步骤保留了 step graph 合同：{step_graph}"
                )
        elif compiled_cross_step_input_step_count > 0:
            cross_step_input = diagnostics.get("top_compiled_cross_step_input")
            if isinstance(cross_step_input, str) and cross_step_input:
                fragments.append(
                    f"{compiled_cross_step_input_step_count} 个步骤保留了跨步骤输入链：{cross_step_input}"
                )
        elif compiled_source_step_graph_step_count > 0:
            source_step_graph = diagnostics.get("top_compiled_source_step_graph")
            if isinstance(source_step_graph, str) and source_step_graph:
                fragments.append(
                    f"{compiled_source_step_graph_step_count} 个步骤保留了上游 source-step graph 合同：{source_step_graph}"
                )
        elif compiled_dependency_chain_step_count > 0:
            dependency_chain = diagnostics.get("top_compiled_dependency_chain")
            if isinstance(dependency_chain, str) and dependency_chain:
                fragments.append(
                    f"{compiled_dependency_chain_step_count} 个步骤保留了结构化依赖链：{dependency_chain}"
                )

        return fragments

    def build_understanding_low_confidence_fragments(
        self,
        diagnostics: dict[str, Any],
        *,
        limit: int = 3,
    ) -> list[str]:
        slots = diagnostics.get("understanding_low_confidence_slots", [])
        if not isinstance(slots, list):
            return []
        fragments: list[str] = []
        for item in slots[:limit]:
            if not isinstance(item, dict):
                continue
            slot_name = self._understanding_slot_label(item.get("slot"))
            score = item.get("score")
            if isinstance(score, (int, float)):
                fragments.append(f"{slot_name}（{float(score):.2f}）")
            else:
                fragments.append(slot_name)
        return fragments

    # ── session diagnostics (composite) ────────────────

    def build_session_diagnostics(
        self,
        session: QuerySessionRead,
        timing_summary: dict[str, Any],
    ) -> dict[str, Any]:
        repair_summary = self.summarize_repair_attempts(session.repair_attempts)
        approval_diagnostics = self.build_approval_diagnostics(session)
        candidate_latencies = {
            "understanding": timing_summary.get("time_to_understanding_ms"),
            "sql_draft": timing_summary.get("time_to_sql_draft_ms"),
            "first_result": timing_summary.get("time_to_first_result_ms"),
            "approval_wait": timing_summary.get("approval_wait_ms"),
            "execution": timing_summary.get("execution_elapsed_ms"),
            "completion": timing_summary.get("time_to_completion_ms"),
        }
        dominant_latency_stage = None
        dominant_latency_ms = None
        for stage, elapsed in candidate_latencies.items():
            if not isinstance(elapsed, int):
                continue
            if dominant_latency_ms is None or elapsed > dominant_latency_ms:
                dominant_latency_stage = stage
                dominant_latency_ms = elapsed

        stage_labels = {
            "understanding": "问题理解",
            "sql_draft": "SQL 草案",
            "first_result": "首次结果",
            "approval_wait": "审批等待",
            "execution": "真实执行",
            "completion": "完整完成",
        }
        execution_result = (
            session.execution_result
            if isinstance(session.execution_result, ExecutionResult)
            else None
        )
        preflight_repair_count = int(repair_summary.get("preflight_repair_attempt_count", 0) or 0)
        current_attention_level = str(
            approval_diagnostics.get("approval_attention_level") or "normal"
        )
        runtime_dependency_contract_drift = bool(
            execution_result
            and execution_result.error_type == ExecutionErrorType.DEPENDENCY_CONTRACT_DRIFT
        )
        if preflight_repair_count > 0 and current_attention_level in {"normal", "low"}:
            self.set_approval_attention_level(approval_diagnostics, "medium")
        elif preflight_repair_count > 0:
            approval_diagnostics["approval_review_required"] = True
        return {
            **repair_summary,
            **approval_diagnostics,
            "failure_error_type": execution_result.error_type if execution_result else None,
            "failure_message": execution_result.message if execution_result else None,
            "runtime_dependency_contract_drift": runtime_dependency_contract_drift,
            "runtime_dependency_contract_drift_failed_step_id": (
                execution_result.failed_step_id
                if runtime_dependency_contract_drift and execution_result
                else None
            ),
            "dominant_latency_stage": dominant_latency_stage,
            "dominant_latency_stage_label": stage_labels.get(
                dominant_latency_stage if isinstance(dominant_latency_stage, str) else "",
                "待识别",
            ),
            "dominant_latency_ms": dominant_latency_ms,
        }

    # ── handoff operational highlights ─────────────────

    def build_handoff_operational_highlights(
        self,
        briefing: QuerySessionBriefingRead,
        evidence_pack: QuerySessionEvidencePackRead,
        feedback_highlights: list[dict[str, Any]],
    ) -> list[dict[str, str]]:
        highlights: list[dict[str, str]] = []
        insight_summary = evidence_pack.summary.get("insight_summary")
        if isinstance(insight_summary, str) and insight_summary.strip():
            highlights.append(
                {
                    "key": "insight_summary",
                    "title": "洞察摘要",
                    "detail": insight_summary.strip(),
                    "target": "canvas",
                }
            )
        if briefing.blockers:
            blocker = briefing.blockers[0]
            highlights.append(
                {
                    "key": "blocker",
                    "title": blocker.get("title", "当前阻塞"),
                    "detail": blocker.get("description", ""),
                    "target": "operations",
                }
            )
        elif briefing.next_actions:
            action = briefing.next_actions[0]
            highlights.append(
                {
                    "key": "next_action",
                    "title": action.get("label", "下一步动作"),
                    "detail": action.get("reason", ""),
                    "target": action.get("target", "overview"),
                }
            )
        completion_target = briefing.metrics.get("within_target_completion")
        completion_elapsed = briefing.metrics.get("time_to_completion_ms")
        if isinstance(completion_target, bool) and isinstance(completion_elapsed, int):
            highlights.append(
                {
                    "key": "performance",
                    "title": "运行性能",
                    "detail": (
                        f"完整会话耗时 {self.format_elapsed_label(completion_elapsed)}，"
                        f"{'已达到' if completion_target else '尚未达到'}完整报告 25s 目标。"
                    ),
                    "target": "operations",
                }
            )
        if (
            briefing.current_stage == QuerySessionStatus.APPROVAL_PENDING.value
            and briefing.metrics.get("approval_review_required")
        ):
            approval_fragments = self.build_approval_review_fragments(briefing.metrics)
            attention_level_label = briefing.metrics.get("approval_attention_level_label")
            highlights.append(
                {
                    "key": "approval_review",
                    "title": "审批前需重点复核",
                    "detail": (
                        f"当前审批关注级别为 {attention_level_label}，{'；'.join(approval_fragments[:3])}。"
                        if approval_fragments
                        and isinstance(attention_level_label, str)
                        and attention_level_label
                        else "当前草案仍有审批前重点复核项，建议先看检查清单再决定是否执行。"
                    ),
                    "target": "overview",
                }
            )
        if feedback_highlights:
            latest_feedback = feedback_highlights[0]
            feedback_comment = latest_feedback.get("comment")
            if isinstance(feedback_comment, str) and feedback_comment.strip():
                highlights.append(
                    {
                        "key": "feedback",
                        "title": "最近反馈",
                        "detail": feedback_comment.strip(),
                        "target": "feedback",
                    }
                )
        if evidence_pack.trace_summary.get("repair_attempt_count", 0):
            top_repair_category_label = evidence_pack.trace_summary.get("top_repair_category_label")
            repair_detail = (
                f"本轮共发生 {evidence_pack.trace_summary.get('repair_attempt_count', 0)} 次修复尝试，"
                f"热点集中在 {top_repair_category_label}，建议结合执行轨迹复盘。"
                if isinstance(top_repair_category_label, str) and top_repair_category_label
                else f"本轮共发生 {evidence_pack.trace_summary.get('repair_attempt_count', 0)} 次修复尝试，建议结合执行轨迹复盘。"
            )
            highlights.append(
                {
                    "key": "repair",
                    "title": "修复记录",
                    "detail": repair_detail,
                    "target": "operations",
                }
            )
        dominant_latency_stage_label = evidence_pack.trace_summary.get(
            "dominant_latency_stage_label"
        )
        dominant_latency_ms = (
            evidence_pack.summary.get("time_to_completion_ms")
            if evidence_pack.trace_summary.get("dominant_latency_stage") == "completion"
            else briefing.metrics.get("dominant_latency_ms")
        )
        if isinstance(dominant_latency_stage_label, str) and dominant_latency_stage_label:
            highlights.append(
                {
                    "key": "latency",
                    "title": "当前主要耗时段",
                    "detail": (
                        f"本轮最耗时的阶段是 {dominant_latency_stage_label}，耗时 {self.format_elapsed_label(dominant_latency_ms)}。"
                        if isinstance(dominant_latency_ms, int)
                        else f"本轮最值得优先复盘的阶段是 {dominant_latency_stage_label}。"
                    ),
                    "target": "operations",
                }
            )
        return highlights[:4]

    # ── timing ─────────────────────────────────────────

    def build_timing_summary(self, session: QuerySessionRead) -> dict[str, Any]:
        execution_result = (
            session.execution_result
            if isinstance(session.execution_result, ExecutionResult)
            else None
        )
        execution_elapsed_ms = (
            execution_result.elapsed_ms
            if execution_result and execution_result.elapsed_ms > 0
            else None
        )
        return self.build_timing_summary_from_values(
            created_at=session.created_at,
            updated_at=session.updated_at,
            state_history=session.state_history,
            execution_elapsed_ms=execution_elapsed_ms,
        )

    def build_timing_summary_from_values(
        self,
        *,
        created_at: datetime,
        updated_at: datetime,
        state_history: list[dict[str, Any]],
        execution_elapsed_ms: int | None = None,
    ) -> dict[str, Any]:
        state_events = self.coerce_state_timeline(state_history)
        transition_times: dict[str, datetime] = {}
        for event in state_events:
            transition_times.setdefault(event["to_status"], event["timestamp"])
        created_at = self.ensure_utc_datetime(created_at)
        updated_at = self.ensure_utc_datetime(updated_at)
        last_timestamp = updated_at if updated_at >= created_at else created_at
        status_durations: dict[str, int] = {}
        for index, event in enumerate(state_events):
            started_at = event["timestamp"]
            next_timestamp = (
                state_events[index + 1]["timestamp"]
                if index + 1 < len(state_events)
                else last_timestamp
            )
            if next_timestamp < started_at:
                continue
            status_durations[event["to_status"]] = int(
                (next_timestamp - started_at).total_seconds() * 1000
            )

        def elapsed_to(*statuses: str) -> int | None:
            for status in statuses:
                timestamp = transition_times.get(status)
                if timestamp is not None:
                    return max(0, int((timestamp - created_at).total_seconds() * 1000))
            return None

        time_to_understanding_ms = elapsed_to(
            QuerySessionStatus.PLANNED.value,
            QuerySessionStatus.SQL_DRAFT_READY.value,
            QuerySessionStatus.APPROVAL_PENDING.value,
            QuerySessionStatus.CLARIFY_PENDING.value,
        )
        time_to_sql_draft_ms = elapsed_to(
            QuerySessionStatus.SQL_DRAFT_READY.value,
            QuerySessionStatus.APPROVAL_PENDING.value,
        )
        time_to_first_result_ms = elapsed_to(
            QuerySessionStatus.POST_PROCESSING.value,
            QuerySessionStatus.VISUALIZING.value,
            QuerySessionStatus.INSIGHT_GENERATING.value,
            QuerySessionStatus.COMPLETED.value,
        )
        time_to_completion_ms = elapsed_to(QuerySessionStatus.COMPLETED.value)
        end_to_end_elapsed_ms = max(0, int((last_timestamp - created_at).total_seconds() * 1000))
        return {
            "end_to_end_elapsed_ms": end_to_end_elapsed_ms,
            "time_to_understanding_ms": time_to_understanding_ms,
            "time_to_sql_draft_ms": time_to_sql_draft_ms,
            "time_to_first_result_ms": time_to_first_result_ms,
            "time_to_completion_ms": time_to_completion_ms,
            "approval_wait_ms": status_durations.get(QuerySessionStatus.APPROVAL_PENDING.value),
            "execution_elapsed_ms": execution_elapsed_ms,
            "within_target_sql_draft": isinstance(time_to_sql_draft_ms, int)
            and time_to_sql_draft_ms <= 5_000,
            "within_target_first_result": isinstance(time_to_first_result_ms, int)
            and time_to_first_result_ms <= 10_000,
            "within_target_completion": isinstance(time_to_completion_ms, int)
            and time_to_completion_ms <= 25_000,
        }

    # ── timing / repair metrics extraction ─────────────

    def build_timing_metrics(self, timing_summary: dict[str, Any]) -> dict[str, Any]:
        _TIMING_KEYS = (
            "end_to_end_elapsed_ms",
            "time_to_understanding_ms",
            "time_to_sql_draft_ms",
            "time_to_first_result_ms",
            "time_to_completion_ms",
            "approval_wait_ms",
            "execution_elapsed_ms",
            "within_target_sql_draft",
            "within_target_first_result",
            "within_target_completion",
        )
        return {key: timing_summary.get(key) for key in _TIMING_KEYS}

    def build_repair_diagnostics_metrics(
        self, diagnostics: dict[str, Any], session: Any
    ) -> dict[str, Any]:
        _REPAIR_KEYS = (
            "repair_attempt_count",
            "preflight_repair_attempt_count",
            "runtime_repair_attempt_count",
            "top_repair_category",
            "top_repair_category_label",
            "top_repair_layer",
            "top_repair_layer_label",
            "top_window_repair_reason",
            "top_window_repair_reason_label",
            "top_window_failure_node_kind",
            "top_window_failure_node_kind_label",
            "top_role_scope_alignment_scope",
            "latest_repair_status",
            "latest_repair_trigger",
            "latest_repair_layer",
            "latest_repair_layer_label",
            "latest_window_repair_reason",
            "latest_window_repair_reason_label",
            "latest_window_repair_scope",
            "latest_window_failure_node_kind",
            "latest_window_failure_node_kind_label",
            "latest_role_scope_alignment_target",
            "latest_role_scope_alignment_resolved",
            "approval_review_required",
            "approval_attention_level",
            "approval_attention_level_label",
            "approval_guard_blocker_count",
            "approval_guard_hard_blocked",
            "logical_plan_guard_flag_count",
            "logical_plan_validation_error_count",
            "understanding_low_confidence_slot_count",
            "understanding_critical_low_confidence_slot_count",
            "planning_signal_count",
            "planning_suppressed_signal_count",
            "approval_step_count",
            "approval_target_table_count",
            "approval_high_risk_step_count",
            "approval_high_scan_step_count",
            "approval_sensitive_field_count",
            "approval_runtime_binding_count",
            "approval_join_path_risk_step_count",
            "approval_compiled_wrapper_chain_step_count",
            "approval_compiled_post_chain_step_count",
            "approval_compiled_operator_chain_step_count",
            "approval_compiled_dependency_chain_step_count",
            "approval_compiled_cross_step_input_step_count",
            "approval_compiled_source_step_graph_step_count",
            "approval_compiled_step_graph_step_count",
            "approval_compiled_plan_segment_step_count",
            "top_compiled_wrapper_chain",
            "top_compiled_post_chain",
            "top_compiled_dependency_chain",
            "top_compiled_cross_step_input",
            "top_compiled_source_step_graph",
            "top_compiled_step_graph",
            "top_compiled_plan_segment",
            "failure_error_type",
            "dominant_latency_stage",
            "dominant_latency_stage_label",
        )
        _REPAIR_LIST_KEYS = (
            "latest_repair_categories",
            "latest_repair_category_labels",
            "latest_repair_draft_sources",
            "latest_role_scope_alignment_scopes",
            "latest_role_scope_alignment_step_ids",
            "latest_role_scope_alignment_derived_step_ids",
            "latest_role_scope_alignment_remaining_scopes",
            "approval_guard_blocker_codes",
            "understanding_low_confidence_slots",
            "planning_suppressed_paths",
        )
        _REPAIR_DICT_KEYS = (
            "repair_category_counts",
            "repair_layer_counts",
            "window_repair_reason_counts",
            "window_failure_node_kind_counts",
            "role_scope_alignment_scope_counts",
            "approval_compiled_wrapper_chain_counts",
            "approval_compiled_post_chain_counts",
            "approval_compiled_dependency_chain_counts",
            "approval_compiled_cross_step_input_counts",
            "approval_compiled_source_step_graph_counts",
            "approval_compiled_plan_segment_counts",
        )
        result: dict[str, Any] = {}
        for key in _REPAIR_KEYS:
            value = diagnostics.get(key)
            if value is not None:
                result[key] = value
            elif key.endswith("_count"):
                result[key] = 0
            elif key == "approval_review_required":
                result[key] = False
            else:
                result[key] = None
        for key in _REPAIR_LIST_KEYS:
            result[key] = diagnostics.get(key, [])
        for key in _REPAIR_DICT_KEYS:
            result[key] = diagnostics.get(key, {})
        result["latest_ranking_window_function_transition"] = diagnostics.get(
            "latest_ranking_window_function_transition"
        )
        return result

    def _understanding_low_confidence_slots(
        self, session: QuerySessionRead
    ) -> list[dict[str, Any]]:
        grounded_context = (
            session.grounded_context
            if isinstance(getattr(session, "grounded_context", None), dict)
            else {}
        )
        direct_slots = (
            grounded_context.get("understanding_low_confidence_slots", [])
            if isinstance(grounded_context, dict)
            else []
        )
        normalized_slots = self._normalize_understanding_low_confidence_slots(direct_slots)
        if normalized_slots:
            return normalized_slots
        planning_risk_flags = (
            grounded_context.get("planning_risk_flags", [])
            if isinstance(grounded_context, dict)
            else []
        )
        derived_slots: list[dict[str, Any]] = []
        for item in planning_risk_flags if isinstance(planning_risk_flags, list) else []:
            if not isinstance(item, dict):
                continue
            if str(item.get("code") or "") != "understanding_low_confidence_slot":
                continue
            slot = str(item.get("slot") or "").strip()
            if not slot:
                continue
            score = item.get("score")
            derived_slots.append(
                {
                    "slot": slot,
                    "score": float(score) if isinstance(score, (int, float)) else None,
                    "reasons": [
                        str(reason)
                        for reason in item.get("reasons", [])
                        if isinstance(reason, str) and reason
                    ],
                }
            )
        return self._normalize_understanding_low_confidence_slots(derived_slots)

    def _planning_signal_trace(self, session: QuerySessionRead) -> list[dict[str, Any]]:
        grounded_context = (
            session.grounded_context
            if isinstance(getattr(session, "grounded_context", None), dict)
            else {}
        )
        payload = (
            grounded_context.get("planning_signal_trace", [])
            if isinstance(grounded_context, dict)
            else []
        )
        if not isinstance(payload, list):
            return []
        signals: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip()
            if not code:
                continue
            signals.append(item)
        return signals

    def _normalize_understanding_low_confidence_slots(self, payload: Any) -> list[dict[str, Any]]:
        if not isinstance(payload, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            slot = str(item.get("slot") or "").strip()
            if not slot:
                continue
            score = item.get("score")
            normalized.append(
                {
                    "slot": slot,
                    "score": round(float(score), 4) if isinstance(score, (int, float)) else None,
                    "reasons": [
                        str(reason)
                        for reason in item.get("reasons", [])
                        if isinstance(reason, str) and reason
                    ],
                }
            )
        normalized.sort(
            key=lambda entry: (
                (entry.get("score") if isinstance(entry.get("score"), (int, float)) else 0.99),
                str(entry.get("slot") or ""),
            )
        )
        return normalized

    def _understanding_slot_label(self, slot: Any) -> str:
        labels = {
            "intent_type": "意图",
            "metrics": "指标",
            "dimensions": "维度",
            "time_range": "时间范围",
            "business_object": "业务对象",
            "filters": "过滤条件",
            "metric_filters": "指标阈值",
            "comparison_basis": "对比基准",
            "partition_dimensions": "分组维度",
            "ranking_order": "排序方向",
            "ranking_window_function": "排名函数",
            "result_limit": "结果数量",
            "drilldown_target": "下钻目标",
            "aggregation_mode": "聚合方式",
            "evidence_expectation": "证据预期",
        }
        slot_name = str(slot or "").strip()
        return labels.get(slot_name, slot_name or "未知槽位")

    def _logical_plan_guard_flags(self, logical_plan: Any) -> list[dict[str, Any]]:
        if isinstance(logical_plan, dict):
            flags = logical_plan.get("guard_flags", [])
        else:
            flags = getattr(logical_plan, "guard_flags", [])
        if not isinstance(flags, list):
            return []
        return [item for item in flags if isinstance(item, dict)]

    def _logical_plan_validation_errors(self, logical_plan: Any) -> list[str]:
        if isinstance(logical_plan, dict):
            validation_errors = logical_plan.get("validation_errors", [])
        else:
            validation_errors = getattr(logical_plan, "validation_errors", [])
        if not isinstance(validation_errors, list):
            return []
        return [str(item) for item in validation_errors if isinstance(item, str) and item]

    # ── utility helpers ────────────────────────────────

    def coerce_state_timeline(self, state_history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for event in state_history:
            timestamp = self.parse_iso_timestamp(event.get("timestamp"))
            to_status = event.get("to_status")
            if timestamp is None or not isinstance(to_status, str):
                continue
            events.append({"timestamp": timestamp, "to_status": to_status})
        events.sort(key=lambda item: item["timestamp"])
        return events

    def parse_iso_timestamp(self, value: Any) -> datetime | None:
        if not isinstance(value, str) or not value:
            return None
        normalized = value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed

    def ensure_utc_datetime(self, value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)

    def format_elapsed_label(self, elapsed_ms: Any) -> str:
        if not isinstance(elapsed_ms, int):
            return "待记录"
        if elapsed_ms < 1_000:
            return f"{elapsed_ms}ms"
        seconds = elapsed_ms / 1_000
        if seconds < 60:
            return f"{seconds:.1f}s"
        minutes = int(seconds // 60)
        remaining_seconds = seconds % 60
        return f"{minutes}m {remaining_seconds:.1f}s"
