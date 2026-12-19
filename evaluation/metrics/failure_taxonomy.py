from __future__ import annotations

from typing import Any

CONTRACT_DRIFT_GUARD_CODES = {
    "compiled_wrapper_chain_drift",
    "compiled_post_node_chain_drift",
    "compiled_step_graph_drift",
    "compiled_dependency_contract_drift",
    "compiled_cross_step_input_drift",
    "compiled_source_step_graph_drift",
}

CONTRACT_DRIFT_FAMILIES = {
    "contract_drift",
    "dependency_contract_drift",
}

SEMANTIC_MISMATCH_FAMILIES = {
    "semantic_result",
    "schema_reference",
}

TRACE_STAGE_FAILURE_ROOT_CAUSES = {
    "sql_generation": "C-sql-generation",
    "visualization": "V-visualization",
    "insight": "I-insight",
}


def classify_failure_root_cause(
    case_report: dict[str, Any],
    session: dict[str, Any],
) -> str:
    if case_report.get("end_to_end_matched"):
        return "PASS"
    if case_report.get("error") or case_report.get("timeout"):
        return "E-evaluation"
    if not case_report.get("understanding_success"):
        return "U-understanding"
    if _has_grounding_failure(session):
        return "U-grounding"
    if not case_report.get("planning_success"):
        return "P-planning"
    if not case_report.get("compilation_success"):
        return "C-compilation"

    if _has_contract_drift(session):
        return "C-contract-drift"
    if _has_safety_block(session):
        return "S-safety"
    trace_stage_root_cause = _trace_stage_failure_root_cause(session)
    if trace_stage_root_cause:
        return trace_stage_root_cause
    if case_report.get("repair_attempted") and not case_report.get("repair_success"):
        return "R-repair"

    if case_report.get("initial_status") == "clarify_pending" and not case_report.get(
        "clarification_matched"
    ):
        return "U-understanding"
    if not case_report.get("intent_matched"):
        return "U-understanding"
    if not case_report.get("metrics_matched"):
        return "U-understanding"
    if not case_report.get("dimensions_matched"):
        return "U-understanding"
    if not case_report.get("strategy_matched"):
        return "P-planning"

    if case_report.get("execution_evaluated") and not case_report.get("execution_success"):
        return "X-execution"

    if case_report.get("sql_result_evaluated") and not case_report.get("sql_result_matched"):
        if case_report.get("result_validation_semantic_mismatch") or _has_semantic_mismatch_evidence(
            session
        ):
            return "M-semantic-mismatch"
        return "E-result-mismatch"

    return "E-result-mismatch"


def first_blocking_stage(case_report: dict[str, Any]) -> str:
    root_cause = str(case_report.get("failure_root_cause") or "").strip()
    if root_cause:
        mapped = _stage_from_root_cause(root_cause)
        if mapped is not None:
            return mapped
    if not case_report.get("understanding_success"):
        return "understanding"
    if not case_report.get("planning_success"):
        return "planning"
    if not case_report.get("compilation_success"):
        return "compilation"
    if case_report.get("repair_attempted") and not case_report.get("repair_success"):
        return "repair"
    if case_report.get("execution_evaluated") and not case_report.get("execution_success"):
        return "execution"
    if case_report.get("sql_result_evaluated") and not case_report.get("sql_result_matched"):
        return "result_validation"
    return "pass"


def _stage_from_root_cause(root_cause: str) -> str | None:
    if root_cause == "PASS":
        return "pass"
    if root_cause.startswith("U-grounding"):
        return "grounding"
    if root_cause.startswith("U-"):
        return "understanding"
    if root_cause.startswith("P-"):
        return "planning"
    if root_cause.startswith("C-"):
        return "compilation"
    if root_cause.startswith("S-"):
        return "safety"
    if root_cause.startswith("X-"):
        return "execution"
    if root_cause.startswith("R-"):
        return "repair"
    if root_cause.startswith("V-"):
        return "visualization"
    if root_cause.startswith("I-"):
        return "insight"
    if root_cause.startswith("M-"):
        return "semantic_mismatch"
    if root_cause.startswith("E-result"):
        return "result_validation"
    if root_cause.startswith("E-"):
        return "evaluation_error"
    return None


def repair_categories(repair_attempts: list[dict[str, Any]]) -> set[str]:
    categories: set[str] = set()
    for item in repair_attempts:
        if not isinstance(item, dict):
            continue
        payload = item.get("categories", [])
        if not isinstance(payload, list):
            continue
        for category in payload:
            text = str(category or "").strip()
            if text:
                categories.add(text)
    return categories


def _logical_plan_guard_codes(session: dict[str, Any]) -> set[str]:
    logical_plan = (
        session.get("query_plan", {}) if isinstance(session.get("query_plan"), dict) else {}
    )
    logical_plan_payload = (
        logical_plan.get("logical_plan", {})
        if isinstance(logical_plan.get("logical_plan"), dict)
        else {}
    )
    guard_flags = (
        logical_plan_payload.get("guard_flags", [])
        if isinstance(logical_plan_payload.get("guard_flags"), list)
        else []
    )
    return {
        str(item.get("code") or "").strip()
        for item in guard_flags
        if isinstance(item, dict) and str(item.get("code") or "").strip()
    }


def _sql_draft_has_schema_risk(session: dict[str, Any]) -> bool:
    sql_draft = session.get("sql_draft", {}) if isinstance(session.get("sql_draft"), dict) else {}
    steps = sql_draft.get("steps") if isinstance(sql_draft.get("steps"), list) else []
    risk_lines: list[str] = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        risk_lines.extend(
            str(item) for item in step.get("risk_summary", []) if isinstance(item, str)
        )
    risk_text = " ".join(risk_lines)
    return "未找到可用关联路径" in risk_text or "unknown_table" in risk_text


def _has_grounding_failure(session: dict[str, Any]) -> bool:
    for event in _list_payload(session.get("trace_events")):
        if not isinstance(event, dict):
            continue
        stage = str(event.get("stage") or "").strip().lower()
        status = str(event.get("status") or "").strip().lower()
        if stage == "grounding" and status in {"failed", "blocked"}:
            return True
    semantic_context = _dict_payload(session.get("semantic_context"))
    schema_warnings = _list_payload(semantic_context.get("schema_warnings"))
    if schema_warnings and not _list_payload(semantic_context.get("matched_metrics")):
        return True
    return False


def _trace_stage_failure_root_cause(session: dict[str, Any]) -> str:
    for event in _list_payload(session.get("trace_events")):
        if not isinstance(event, dict):
            continue
        stage = str(event.get("stage") or "").strip().lower()
        status = str(event.get("status") or "").strip().lower()
        if status in {"failed", "blocked"} and stage in TRACE_STAGE_FAILURE_ROOT_CAUSES:
            return TRACE_STAGE_FAILURE_ROOT_CAUSES[stage]
    return ""


def _has_safety_block(session: dict[str, Any]) -> bool:
    decisions = list(_list_payload(session.get("safety_decisions")))
    execution_result = _dict_payload(session.get("execution_result"))
    decisions.extend(_list_payload(execution_result.get("safety_decisions")))
    return any(
        isinstance(item, dict)
        and str(item.get("decision") or "").strip().lower() == "block"
        for item in decisions
    )


def _has_contract_drift(session: dict[str, Any]) -> bool:
    if _logical_plan_guard_codes(session) & CONTRACT_DRIFT_GUARD_CODES:
        return True
    execution_result = _dict_payload(session.get("execution_result"))
    if str(execution_result.get("error_type") or "").strip() == "DEPENDENCY_CONTRACT_DRIFT":
        return True
    return bool(_repair_failure_families(session) & CONTRACT_DRIFT_FAMILIES)


def _has_semantic_mismatch_evidence(session: dict[str, Any]) -> bool:
    semantic_context = _dict_payload(session.get("semantic_context"))
    if _list_payload(semantic_context.get("schema_warnings")):
        return True
    if _repair_failure_families(session) & SEMANTIC_MISMATCH_FAMILIES:
        return True
    if _sql_draft_has_schema_risk(session):
        return True
    return False


def _repair_failure_families(session: dict[str, Any]) -> set[str]:
    families: set[str] = set()
    for attempt in _list_payload(session.get("repair_attempts")):
        if not isinstance(attempt, dict):
            continue
        taxonomy = _dict_payload(attempt.get("repair_taxonomy"))
        failure = _dict_payload(taxonomy.get("failure"))
        family = str(failure.get("family") or "").strip()
        if family:
            families.add(family)
        error_source = str(attempt.get("error_source") or "").strip()
        if error_source:
            families.add(error_source)
    return families


def _dict_payload(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list_payload(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []
