from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, cast


@dataclass(frozen=True)
class EvaluationSessionPayload:
    request: dict[str, Any]
    plan: dict[str, Any]
    understanding_trace: dict[str, Any]
    execution_result: dict[str, Any]
    repair_attempts: list[dict[str, Any]]
    normalized_repair_attempts: list[dict[str, Any]]
    trace_events: list[dict[str, Any]]
    semantic_context: dict[str, Any]
    safety_decisions: list[dict[str, Any]]
    logical_plan_payload: dict[str, Any]
    logical_plan_nodes: list[Any]
    logical_plan_guard_flags: list[Any]
    logical_node_types: list[str]
    logical_plan_guard_codes: list[str]
    sql_draft_payload: dict[str, Any]
    sql_draft_steps: list[Any]
    grounded_context: dict[str, Any]
    token_stats: dict[str, Any]
    follow_up_context: dict[str, Any]
    clarification_questions: list[Any]
    clarification_answers: dict[str, Any]
    execution_elapsed_ms: Any

    @classmethod
    def from_session(cls, session: dict[str, Any]) -> EvaluationSessionPayload:
        request = _dict_payload(session.get("structured_request"))
        plan = _dict_payload(session.get("query_plan"))
        understanding_trace = _dict_payload(session.get("understanding_trace"))
        execution_result = _dict_payload(session.get("execution_result"))
        repair_attempts = cast(
            list[dict[str, Any]],
            session.get("repair_attempts") if isinstance(session.get("repair_attempts"), list) else [],
        )
        trace_events = cast(
            list[dict[str, Any]],
            session.get("trace_events") if isinstance(session.get("trace_events"), list) else [],
        )
        safety_decisions = _deduplicate_dicts(
            [
                *cast(
                    list[dict[str, Any]],
                    session.get("safety_decisions")
                    if isinstance(session.get("safety_decisions"), list)
                    else [],
                ),
                *cast(
                    list[dict[str, Any]],
                    execution_result.get("safety_decisions")
                    if isinstance(execution_result.get("safety_decisions"), list)
                    else [],
                ),
            ]
        )
        logical_plan_payload = _dict_payload(plan.get("logical_plan"))
        logical_plan_nodes = _list_payload(logical_plan_payload.get("nodes"))
        logical_plan_guard_flags = _list_payload(logical_plan_payload.get("guard_flags"))
        logical_node_types = [
            str(node.get("node_type") or "")
            for node in logical_plan_nodes
            if isinstance(node, dict) and str(node.get("node_type") or "")
        ]
        logical_plan_guard_codes = [
            str(item.get("code") or "").strip()
            for item in logical_plan_guard_flags
            if isinstance(item, dict) and str(item.get("code") or "").strip()
        ]
        sql_draft_payload = _dict_payload(session.get("sql_draft"))
        grounded_context = _dict_payload(session.get("grounded_context"))
        return cls(
            request=request,
            plan=plan,
            understanding_trace=understanding_trace,
            execution_result=execution_result,
            repair_attempts=repair_attempts,
            normalized_repair_attempts=[
                _normalize_repair_attempt(attempt) for attempt in repair_attempts
            ],
            trace_events=trace_events,
            semantic_context=_dict_payload(session.get("semantic_context")),
            safety_decisions=safety_decisions,
            logical_plan_payload=logical_plan_payload,
            logical_plan_nodes=logical_plan_nodes,
            logical_plan_guard_flags=logical_plan_guard_flags,
            logical_node_types=logical_node_types,
            logical_plan_guard_codes=logical_plan_guard_codes,
            sql_draft_payload=sql_draft_payload,
            sql_draft_steps=_list_payload(sql_draft_payload.get("steps")),
            grounded_context=grounded_context,
            token_stats=_dict_payload(grounded_context.get("token_stats")),
            follow_up_context=_dict_payload(session.get("follow_up_context")),
            clarification_questions=_list_payload(session.get("clarification_questions")),
            clarification_answers=_dict_payload(session.get("clarification_answers")),
            execution_elapsed_ms=execution_result.get("elapsed_ms", 0),
        )


def _dict_payload(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_payload(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _deduplicate_dicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    deduplicated: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        key = json.dumps(item, ensure_ascii=False, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        deduplicated.append(dict(item))
    return deduplicated


def _normalize_repair_attempt(attempt: dict[str, Any]) -> dict[str, Any]:
    if all(key in attempt for key in ("category", "success", "error_source")):
        return dict(attempt)
    taxonomy = _dict_payload(attempt.get("repair_taxonomy"))
    failure = _dict_payload(taxonomy.get("failure"))
    repair = _dict_payload(taxonomy.get("repair"))
    categories = attempt.get("categories")
    repair_categories = repair.get("categories")
    category = (
        str(attempt.get("category"))
        if attempt.get("category")
        else str(categories[0])
        if isinstance(categories, list) and categories
        else str(failure.get("family"))
        if failure.get("family")
        else str(repair_categories[0])
        if isinstance(repair_categories, list) and repair_categories
        else "unknown"
    )
    status = str(attempt.get("status") or "").lower()
    normalized = dict(attempt)
    normalized.setdefault("category", category)
    normalized.setdefault("success", status in {"success", "succeeded", "recovered"})
    normalized.setdefault("error_source", failure.get("family") or attempt.get("error_type") or category)
    return normalized
