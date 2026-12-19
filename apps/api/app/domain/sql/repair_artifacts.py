"""SQL repair artifact summaries, guardrail diagnostics, and labels."""

from __future__ import annotations

import json
from typing import Any

from app.models.constants import (
    REPAIR_CATEGORY_LABELS,
    REPAIR_LAYER_LABELS,
    WINDOW_FAILURE_NODE_KIND_LABELS,
    WINDOW_REPAIR_REASON_LABELS,
)
from app.models.enums import ExecutionErrorType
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


class SQLRepairArtifactService:
    """Pure repair diagnostics and attempt classification policy."""

    @staticmethod
    def draft_signature(draft: SqlDraft) -> str:
        return json.dumps(draft.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)

    @staticmethod
    def request_signature(request: StructuredQueryRequest) -> str:
        return json.dumps(
            request.model_dump(
                mode="json",
                exclude={"assumptions"},
            ),
            ensure_ascii=False,
            sort_keys=True,
        )

    @staticmethod
    def semantic_signature(semantic: SemanticConfig) -> str:
        return json.dumps(semantic.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)

    @staticmethod
    def plan_signature(plan: QueryPlan) -> str:
        return json.dumps(plan.model_dump(mode="json"), ensure_ascii=False, sort_keys=True)

    @staticmethod
    def draft_generation_sources(draft: SqlDraft) -> list[str]:
        sources: list[str] = []
        for step in draft.steps:
            source: str | None = None
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            if step.execution_mode == "derived":
                operation = str(derived_spec.get("operation") or "").strip()
                source = f"derived:{operation}" if operation else "derived_step"
            else:
                source = str(derived_spec.get("source") or "").strip() or "template_generator"
            if source and source not in sources:
                sources.append(source)
        return sources

    @staticmethod
    def infer_repair_layer(
        changed_artifacts: list[str],
        draft_sources: list[str],
    ) -> str | None:
        if "plan" in changed_artifacts:
            return "plan_fix"
        if "logical_plan_compiler" in draft_sources:
            return "compiler_fix"
        if draft_sources or any(
            item in {"request", "semantic", "draft"} for item in changed_artifacts
        ):
            return "sql_text_fix"
        return None

    def build_repair_artifact_summary(
        self,
        *,
        original_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
        original_semantic: SemanticConfig,
        repaired_semantic: SemanticConfig,
        original_plan: QueryPlan,
        repaired_plan: QueryPlan,
        original_draft: SqlDraft | None,
        repaired_draft: SqlDraft | None,
        role_scope_alignment_diagnostics: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        changed_artifacts: list[str] = []
        if self.request_signature(original_request) != self.request_signature(repaired_request):
            changed_artifacts.append("request")
        if self.semantic_signature(original_semantic) != self.semantic_signature(
            repaired_semantic
        ):
            changed_artifacts.append("semantic")
        plan_changed = self.plan_signature(original_plan) != self.plan_signature(repaired_plan)
        if plan_changed:
            changed_artifacts.append("plan")
        if repaired_draft is not None:
            original_signature = (
                self.draft_signature(original_draft) if original_draft is not None else None
            )
            repaired_signature = self.draft_signature(repaired_draft)
            if original_signature != repaired_signature:
                changed_artifacts.append("draft")
        draft_sources = (
            self.draft_generation_sources(repaired_draft) if repaired_draft is not None else []
        )
        repair_layer = self.infer_repair_layer(changed_artifacts, draft_sources)

        summary: dict[str, Any] = {
            "changed_artifacts": changed_artifacts,
            "plan_changed": plan_changed,
        }
        understanding_guardrail_diagnostics = self.build_understanding_guardrail_diagnostics(
            original_draft=original_draft,
            repaired_draft=repaired_draft,
        )
        window_repair_diagnostics = self.build_window_repair_diagnostics(
            original_request=original_request,
            repaired_request=repaired_request,
        )
        if window_repair_diagnostics:
            summary["ranking_window_function_transition"] = window_repair_diagnostics["transition"]
            summary["window_repair_diagnostics"] = window_repair_diagnostics
        if understanding_guardrail_diagnostics:
            summary["understanding_guardrail_diagnostics"] = understanding_guardrail_diagnostics
        if draft_sources:
            summary["draft_generation_sources"] = draft_sources
            summary["compiler_used"] = "logical_plan_compiler" in draft_sources
        if repair_layer:
            summary["repair_layer"] = repair_layer
        if isinstance(role_scope_alignment_diagnostics, dict) and role_scope_alignment_diagnostics:
            summary["role_scope_alignment_diagnostics"] = role_scope_alignment_diagnostics
        return summary

    @staticmethod
    def build_window_repair_diagnostics(
        *,
        original_request: StructuredQueryRequest,
        repaired_request: StructuredQueryRequest,
    ) -> dict[str, Any] | None:
        original_function = original_request.ranking_window_function
        repaired_function = repaired_request.ranking_window_function
        if original_function == repaired_function:
            return None
        transition = {
            "from": original_function,
            "to": repaired_function,
        }
        reason_code = "window_function_adjusted"
        if original_function == "dense_rank" and repaired_function == "rank":
            reason_code = "dense_rank_to_rank"
        elif original_function == "rank" and repaired_function == "row_number":
            reason_code = "rank_to_row_number"
        return {
            "reason_code": reason_code,
            "scope": "partitioned" if repaired_request.partition_dimensions else "global",
            "transition": transition,
        }

    @staticmethod
    def collect_understanding_guardrails(
        draft: SqlDraft | None,
    ) -> list[dict[str, Any]]:
        if draft is None:
            return []
        collected: list[dict[str, Any]] = []
        for step in draft.steps:
            derived_spec = step.derived_spec if isinstance(step.derived_spec, dict) else {}
            guardrail = derived_spec.get("planning_guardrail")
            if not isinstance(guardrail, dict):
                continue
            code = str(guardrail.get("code") or "").strip()
            if not code:
                continue
            collected.append(
                {
                    "step_id": str(step.step_id or "").strip(),
                    "code": code,
                    "suppressed_path": str(guardrail.get("suppressed_path") or "").strip() or None,
                    "message": str(guardrail.get("message") or "").strip() or None,
                    "low_confidence_slots": [
                        str(item)
                        for item in guardrail.get("low_confidence_slots", [])
                        if isinstance(item, str) and item
                    ],
                }
            )
        return collected

    def build_understanding_guardrail_diagnostics(
        self,
        *,
        original_draft: SqlDraft | None,
        repaired_draft: SqlDraft | None,
    ) -> dict[str, Any] | None:
        repaired_guardrails = self.collect_understanding_guardrails(repaired_draft)
        if not repaired_guardrails:
            return None
        original_guardrails = self.collect_understanding_guardrails(original_draft)
        original_codes = {str(item.get("code") or "") for item in original_guardrails}
        repaired_codes = [
            str(item.get("code") or "")
            for item in repaired_guardrails
            if str(item.get("code") or "")
        ]
        step_ids = [
            str(item.get("step_id") or "")
            for item in repaired_guardrails
            if str(item.get("step_id") or "")
        ]
        suppressed_paths = [
            str(item.get("suppressed_path") or "")
            for item in repaired_guardrails
            if str(item.get("suppressed_path") or "")
        ]
        return {
            "codes": list(dict.fromkeys(repaired_codes)),
            "step_ids": list(dict.fromkeys(step_ids)),
            "suppressed_paths": list(dict.fromkeys(suppressed_paths)),
            "messages": [
                str(item.get("message") or "")
                for item in repaired_guardrails
                if str(item.get("message") or "")
            ],
            "newly_introduced_codes": [
                code for code in dict.fromkeys(repaired_codes) if code not in original_codes
            ],
            "guardrail_count": len(repaired_guardrails),
        }

    @staticmethod
    def extract_active_understanding_guardrails(
        grounded_context: dict[str, Any],
    ) -> list[dict[str, Any]]:
        raw_guardrails = grounded_context.get("_active_understanding_guardrails")
        if not isinstance(raw_guardrails, list):
            return []
        normalized: list[dict[str, Any]] = []
        for item in raw_guardrails:
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip()
            if not code:
                continue
            normalized.append(
                {
                    "step_id": str(item.get("step_id") or "").strip(),
                    "code": code,
                    "suppressed_path": str(item.get("suppressed_path") or "").strip() or None,
                    "message": str(item.get("message") or "").strip() or None,
                    "low_confidence_slots": [
                        str(slot)
                        for slot in item.get("low_confidence_slots", [])
                        if isinstance(slot, str) and slot
                    ],
                }
            )
        return normalized

    @staticmethod
    def build_understanding_guardrail_strategy(
        active_understanding_guardrails: list[dict[str, Any]] | None,
    ) -> str | None:
        if not active_understanding_guardrails:
            return None
        suppressed_paths = [
            str(item.get("suppressed_path") or "")
            for item in active_understanding_guardrails
            if str(item.get("suppressed_path") or "")
        ]
        low_confidence_slots = [
            slot
            for item in active_understanding_guardrails
            for slot in item.get("low_confidence_slots", [])
            if isinstance(slot, str) and slot
        ]
        path_clause = "保持当前已抑制的复杂路径"
        unique_paths = list(dict.fromkeys(suppressed_paths))
        if unique_paths:
            path_clause = f"保持已抑制的复杂路径（{'、'.join(unique_paths)}）"
        slot_clause = ""
        unique_slots = list(dict.fromkeys(low_confidence_slots))
        if unique_slots:
            slot_clause = f"，继续沿用低置信槽位（{'、'.join(unique_slots)}）对应的理解护栏"
        return f"沿用理解低置信护栏，{path_clause}{slot_clause}并重新生成更保守的 SQL"

    @staticmethod
    def detect_window_failure_context(
        failure: ExecutionResult,
        request: StructuredQueryRequest,
    ) -> dict[str, Any] | None:
        if request.intent_type != "ranking":
            return None
        if not request.partition_dimensions and request.ranking_window_function not in {
            "rank",
            "dense_rank",
        }:
            return None
        message = (failure.message or "").strip()
        lowered = message.lower()
        node_kind: str | None = None
        if "partition by" in lowered or "partition" in lowered:
            node_kind = "partition"
        elif "order by" in lowered:
            node_kind = "order_by"
        elif any(
            keyword in lowered
            for keyword in ("dense_rank", "rank()", "row_number", "window function", "over (")
        ):
            node_kind = "window_function"
        elif failure.error_type in {ExecutionErrorType.SYNTAX_ERROR, ExecutionErrorType.UNKNOWN}:
            node_kind = "window_function"
        if node_kind is None:
            return None
        _failure_error_type = failure.error_type
        error_type = (
            _failure_error_type.value
            if isinstance(_failure_error_type, ExecutionErrorType)
            else _failure_error_type
        )
        diagnostics = {
            "node_kind": node_kind,
            "scope": "partitioned" if request.partition_dimensions else "global",
            "error_type": error_type,
        }
        if message:
            diagnostics["message_excerpt"] = message[:160]
        return diagnostics

    def repair_state_signature(
        self,
        request: StructuredQueryRequest,
        semantic: SemanticConfig,
    ) -> str:
        return json.dumps(
            {
                "request": json.loads(self.request_signature(request)),
                "semantic": json.loads(self.semantic_signature(semantic)),
            },
            ensure_ascii=False,
            sort_keys=True,
        )

    def classify_attempt_categories(self, attempt: dict[str, Any] | None) -> list[str]:
        if not isinstance(attempt, dict):
            return []
        categories = attempt.get("categories")
        if isinstance(categories, list):
            normalized = [item for item in categories if isinstance(item, str) and item]
            if normalized:
                base_categories = list(dict.fromkeys(normalized))
                diagnostics = attempt.get("understanding_guardrail_diagnostics")
                if (
                    isinstance(diagnostics, dict)
                    and diagnostics.get("codes")
                    and "understanding_guardrail" not in base_categories
                ):
                    base_categories.append("understanding_guardrail")
                return base_categories
        base_categories = self.classify_strategy_categories(attempt.get("strategy"))
        diagnostics = attempt.get("understanding_guardrail_diagnostics")
        if (
            isinstance(diagnostics, dict)
            and diagnostics.get("codes")
            and "understanding_guardrail" not in base_categories
        ):
            base_categories.append("understanding_guardrail")
        return base_categories

    def classify_attempt_draft_sources(self, attempt: dict[str, Any] | None) -> list[str]:
        if not isinstance(attempt, dict):
            return []
        draft_sources = attempt.get("draft_generation_sources")
        if isinstance(draft_sources, list):
            normalized = [item for item in draft_sources if isinstance(item, str) and item]
            if normalized:
                return list(dict.fromkeys(normalized))
        draft_payload = attempt.get("draft")
        if isinstance(draft_payload, dict):
            try:
                return self.draft_generation_sources(SqlDraft.model_validate(draft_payload))
            except Exception:
                return []
        return []

    def classify_attempt_layer(self, attempt: dict[str, Any] | None) -> str | None:
        if not isinstance(attempt, dict):
            return None
        layer = attempt.get("repair_layer")
        if isinstance(layer, str) and layer in REPAIR_LAYER_LABELS:
            return layer
        changed_artifacts = (
            [
                item
                for item in attempt.get("changed_artifacts", [])
                if isinstance(item, str) and item
            ]
            if isinstance(attempt.get("changed_artifacts"), list)
            else []
        )
        return self.infer_repair_layer(
            changed_artifacts, self.classify_attempt_draft_sources(attempt)
        )

    @staticmethod
    def classify_attempt_window_reason(attempt: dict[str, Any] | None) -> str | None:
        if not isinstance(attempt, dict):
            return None
        diagnostics = attempt.get("window_repair_diagnostics")
        if isinstance(diagnostics, dict):
            reason_code = diagnostics.get("reason_code")
            if isinstance(reason_code, str) and reason_code:
                return reason_code
        transition = attempt.get("ranking_window_function_transition")
        if isinstance(transition, dict):
            original_function = transition.get("from")
            repaired_function = transition.get("to")
            if original_function == "dense_rank" and repaired_function == "rank":
                return "dense_rank_to_rank"
            if original_function == "rank" and repaired_function == "row_number":
                return "rank_to_row_number"
            return "window_function_adjusted"
        return None

    @staticmethod
    def classify_attempt_window_scope(attempt: dict[str, Any] | None) -> str | None:
        if not isinstance(attempt, dict):
            return None
        diagnostics = attempt.get("window_repair_diagnostics")
        if isinstance(diagnostics, dict):
            scope = diagnostics.get("scope")
            if isinstance(scope, str) and scope:
                return scope
        return None

    @staticmethod
    def classify_attempt_window_failure_node_kind(
        attempt: dict[str, Any] | None
    ) -> str | None:
        if not isinstance(attempt, dict):
            return None
        diagnostics = attempt.get("window_failure_diagnostics")
        if isinstance(diagnostics, dict):
            node_kind = diagnostics.get("node_kind")
            if isinstance(node_kind, str) and node_kind:
                return node_kind
        return None

    @staticmethod
    def classify_attempt_role_scope_alignment_target(
        attempt: dict[str, Any] | None
    ) -> str | None:
        if not isinstance(attempt, dict):
            return None
        diagnostics = attempt.get("role_scope_alignment_diagnostics")
        if isinstance(diagnostics, dict):
            target = diagnostics.get("alignment_target")
            if isinstance(target, str) and target:
                return target
        return None

    @staticmethod
    def classify_attempt_role_scope_alignment_scopes(
        attempt: dict[str, Any] | None
    ) -> list[str]:
        if not isinstance(attempt, dict):
            return []
        diagnostics = attempt.get("role_scope_alignment_diagnostics")
        if not isinstance(diagnostics, dict):
            return []
        scopes = diagnostics.get("drift_scopes")
        if not isinstance(scopes, list):
            return []
        return list(dict.fromkeys(item for item in scopes if isinstance(item, str) and item))

    @staticmethod
    def classify_attempt_role_scope_alignment_step_ids(
        attempt: dict[str, Any] | None
    ) -> list[str]:
        if not isinstance(attempt, dict):
            return []
        diagnostics = attempt.get("role_scope_alignment_diagnostics")
        if not isinstance(diagnostics, dict):
            return []
        step_ids = diagnostics.get("drifted_step_ids")
        if not isinstance(step_ids, list):
            return []
        return list(dict.fromkeys(item for item in step_ids if isinstance(item, str) and item))

    @staticmethod
    def classify_attempt_role_scope_alignment_derived_step_ids(
        attempt: dict[str, Any] | None
    ) -> list[str]:
        if not isinstance(attempt, dict):
            return []
        diagnostics = attempt.get("role_scope_alignment_diagnostics")
        if not isinstance(diagnostics, dict):
            return []
        step_ids = diagnostics.get("drifted_derived_step_ids")
        if not isinstance(step_ids, list):
            return []
        return list(dict.fromkeys(item for item in step_ids if isinstance(item, str) and item))

    @staticmethod
    def classify_attempt_role_scope_alignment_remaining_scopes(
        attempt: dict[str, Any] | None
    ) -> list[str]:
        if not isinstance(attempt, dict):
            return []
        diagnostics = attempt.get("role_scope_alignment_diagnostics")
        if not isinstance(diagnostics, dict):
            return []
        scopes = diagnostics.get("remaining_scopes")
        if not isinstance(scopes, list):
            return []
        return list(dict.fromkeys(item for item in scopes if isinstance(item, str) and item))

    @staticmethod
    def classify_attempt_role_scope_alignment_resolved(
        attempt: dict[str, Any] | None
    ) -> bool | None:
        if not isinstance(attempt, dict):
            return None
        diagnostics = attempt.get("role_scope_alignment_diagnostics")
        if not isinstance(diagnostics, dict):
            return None
        resolved = diagnostics.get("resolved")
        if isinstance(resolved, bool):
            return resolved
        return None

    @staticmethod
    def classify_strategy_categories(strategy: Any) -> list[str]:
        if not isinstance(strategy, str) or not strategy.strip():
            return []

        categories: list[str] = []
        if any(keyword in strategy for keyword in ("理解低置信护栏", "理解护栏", "沿用理解护栏")):
            categories.append("understanding_guardrail")
        if any(
            keyword in strategy
            for keyword in (
                "wrapper operator chain",
                "后置 operator chain",
                "后置算子链",
                "wrapper chain",
                "operator chain",
                "算子链",
                "step graph",
                "算子图",
                "计划片段",
                "plan segment",
            )
        ):
            categories.append("operator_chain")
        if "窗口分组字段" in strategy:
            categories.append("window_partition_alignment")
        if "窗口排序方向" in strategy or "窗口排序意图" in strategy:
            categories.append("window_order_alignment")
        if "窗口排名函数" in strategy:
            categories.append("window_ranking_fallback")
        if any(
            keyword in strategy
            for keyword in ("角色范围", "主对象漂移", "默认实体表回正", "业务主体回正")
        ):
            categories.append("role_scope_alignment")
        if any(
            keyword in strategy for keyword in ("关联路径", "关联维度的事实表", "可执行的事实表")
        ):
            categories.append("join_path")
        if any(
            keyword in strategy
            for keyword in ("运行时绑定", "绑定字段", "前置步骤", "绑定占位符", "执行链闭环")
        ):
            categories.append("runtime_binding")
        if any(keyword in strategy for keyword in ("映射为", "映射到")):
            categories.append("missing_column")
        if "可用表" in strategy:
            categories.append("missing_table")
        if any(keyword in strategy for keyword in ("过滤条件", "追问过滤条件", "维度字段")):
            categories.append("filter_relaxation")
        if any(keyword in strategy for keyword in ("来源表为空", "依赖空表", "非空表")):
            categories.append("empty_table_pruning")
        if "扩大时间窗口" in strategy:
            categories.append("time_range_expand")
        if "保守的 SQL" in strategy:
            categories.append("conservative_regeneration")

        if not categories:
            categories.append("other")
        return list(dict.fromkeys(categories))

    @staticmethod
    def label_for_category(category: Any) -> str:
        if not isinstance(category, str) or not category:
            return "待识别"
        return REPAIR_CATEGORY_LABELS.get(category, category)

    @staticmethod
    def label_for_layer(layer: Any) -> str:
        if not isinstance(layer, str) or not layer:
            return "待识别"
        return REPAIR_LAYER_LABELS.get(layer, layer)

    @staticmethod
    def label_for_window_repair_reason(reason: Any) -> str:
        if not isinstance(reason, str) or not reason:
            return "待识别"
        return WINDOW_REPAIR_REASON_LABELS.get(reason, reason)

    @staticmethod
    def label_for_window_failure_node_kind(node_kind: Any) -> str:
        if not isinstance(node_kind, str) or not node_kind:
            return "待识别"
        return WINDOW_FAILURE_NODE_KIND_LABELS.get(node_kind, node_kind)
