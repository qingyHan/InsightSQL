# Failure Attribution MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade evaluation failure attribution so InsightSQL can distinguish understanding, grounding, planning, compilation, safety, execution, repair, semantic mismatch, and result-validation failures from existing trusted-query evidence.

**Architecture:** Keep the change inside the evaluation layer. Add direct unit coverage for `evaluation/metrics/failure_taxonomy.py`, then refactor that module into small evidence helpers while preserving its public functions and existing report schema.

**Tech Stack:** Python 3, pytest, ruff, existing InsightSQL evaluation modules.

---

## File Structure

- Create: `apps/api/tests/unit/evaluation/test_failure_taxonomy.py`
  - Responsibility: direct behavior tests for failure-root-cause and first-blocking-stage classification.
- Modify: `evaluation/metrics/failure_taxonomy.py`
  - Responsibility: classify case/session evidence into stable root-cause and blocking-stage buckets.
- No changes:
  - Runtime query execution.
  - SQL generation.
  - OpenAPI schemas.
  - Frontend QueryWorkbench.

## Task 1: Lock The New Taxonomy With Failing Tests

**Files:**
- Create: `apps/api/tests/unit/evaluation/test_failure_taxonomy.py`

- [ ] **Step 1: Write the failing taxonomy tests**

Create `apps/api/tests/unit/evaluation/test_failure_taxonomy.py` with:

```python
from __future__ import annotations

from evaluation.metrics.failure_taxonomy import (
    classify_failure_root_cause,
    first_blocking_stage,
)


def _passing_case() -> dict[str, object]:
    return {
        "end_to_end_matched": True,
        "understanding_success": True,
        "planning_success": True,
        "compilation_success": True,
        "repair_attempted": False,
        "repair_success": True,
        "execution_evaluated": True,
        "execution_success": True,
        "sql_result_evaluated": True,
        "sql_result_matched": True,
    }


def _healthy_failed_case() -> dict[str, object]:
    return {
        "end_to_end_matched": False,
        "understanding_success": True,
        "planning_success": True,
        "compilation_success": True,
        "repair_attempted": False,
        "repair_success": True,
        "execution_evaluated": False,
        "execution_success": False,
        "sql_result_evaluated": False,
        "sql_result_matched": False,
        "intent_matched": True,
        "metrics_matched": True,
        "dimensions_matched": True,
        "strategy_matched": True,
        "clarification_matched": True,
        "initial_status": "completed",
    }


def test_pass_case_keeps_existing_pass_bucket() -> None:
    case_report = _passing_case()

    assert classify_failure_root_cause(case_report, {}) == "PASS"
    assert first_blocking_stage(case_report) == "pass"


def test_existing_stage_ordering_stays_understanding_planning_compilation_first() -> None:
    understanding = {**_healthy_failed_case(), "understanding_success": False}
    planning = {**_healthy_failed_case(), "planning_success": False}
    compilation = {**_healthy_failed_case(), "compilation_success": False}

    assert classify_failure_root_cause(understanding, {}) == "U-understanding"
    assert first_blocking_stage(understanding) == "understanding"
    assert classify_failure_root_cause(planning, {}) == "P-planning"
    assert first_blocking_stage(planning) == "planning"
    assert classify_failure_root_cause(compilation, {}) == "C-compilation"
    assert first_blocking_stage(compilation) == "compilation"


def test_grounding_trace_failure_maps_to_grounding_bucket() -> None:
    case_report = _healthy_failed_case()
    session = {
        "trace_events": [
            {
                "stage": "grounding",
                "status": "failed",
                "risk_flags": [{"code": "schema_drift"}],
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "U-grounding"
    assert first_blocking_stage({**case_report, "failure_root_cause": "U-grounding"}) == "grounding"


def test_safety_block_maps_to_safety_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "execution_evaluated": True,
        "execution_success": False,
    }
    session = {
        "safety_decisions": [
            {
                "decision": "block",
                "policy": "sensitive_field",
                "risk_level": "high",
            }
        ],
        "execution_result": {
            "status": "failed",
            "error_type": "UNREASONABLE_RESULT",
            "safety_decisions": [
                {
                    "decision": "block",
                    "policy": "sensitive_field",
                    "risk_level": "high",
                }
            ],
        },
    }

    assert classify_failure_root_cause(case_report, session) == "S-safety"
    assert first_blocking_stage({**case_report, "failure_root_cause": "S-safety"}) == "safety"


def test_contract_drift_maps_to_contract_bucket_before_generic_execution() -> None:
    case_report = {
        **_healthy_failed_case(),
        "execution_evaluated": True,
        "execution_success": False,
    }
    session = {
        "execution_result": {
            "status": "failed",
            "error_type": "DEPENDENCY_CONTRACT_DRIFT",
            "message": "compiled dependency contract drift",
        }
    }

    assert classify_failure_root_cause(case_report, session) == "C-contract-drift"
    assert (
        first_blocking_stage({**case_report, "failure_root_cause": "C-contract-drift"})
        == "compilation"
    )


def test_generic_execution_failure_maps_to_execution_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "execution_evaluated": True,
        "execution_success": False,
    }
    session = {
        "execution_result": {
            "status": "failed",
            "error_type": "SYNTAX_ERROR",
            "message": "near SELECT syntax error",
        }
    }

    assert classify_failure_root_cause(case_report, session) == "X-execution"
    assert first_blocking_stage({**case_report, "failure_root_cause": "X-execution"}) == "execution"


def test_repair_failure_uses_repair_bucket() -> None:
    case_report = {
        **_healthy_failed_case(),
        "repair_attempted": True,
        "repair_success": False,
    }
    session = {
        "repair_attempts": [
            {
                "status": "failed",
                "repair_taxonomy": {
                    "failure": {"family": "schema_reference"},
                    "repair": {"categories": ["missing_column"], "layer": "semantic_fix"},
                },
            }
        ]
    }

    assert classify_failure_root_cause(case_report, session) == "R-repair"
    assert first_blocking_stage(case_report) == "repair"


def test_result_mismatch_with_semantic_warning_maps_to_semantic_mismatch() -> None:
    case_report = {
        **_healthy_failed_case(),
        "sql_result_evaluated": True,
        "sql_result_matched": False,
    }
    session = {
        "semantic_context": {
            "schema_warnings": ["orders.legacy_region missing"],
            "matched_metrics": [{"name": "营收"}],
        }
    }

    assert classify_failure_root_cause(case_report, session) == "M-semantic-mismatch"
    assert (
        first_blocking_stage({**case_report, "failure_root_cause": "M-semantic-mismatch"})
        == "semantic_mismatch"
    )


def test_result_mismatch_without_semantic_evidence_maps_to_result_mismatch() -> None:
    case_report = {
        **_healthy_failed_case(),
        "sql_result_evaluated": True,
        "sql_result_matched": False,
    }

    assert classify_failure_root_cause(case_report, {}) == "E-result-mismatch"
    assert (
        first_blocking_stage({**case_report, "failure_root_cause": "E-result-mismatch"})
        == "result_validation"
    )
```

- [ ] **Step 2: Run the new test file to verify it fails**

Run:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest apps/api/tests/unit/evaluation/test_failure_taxonomy.py -q
```

Expected result: failures for the new bucket expectations such as `U-grounding`, `S-safety`, `C-contract-drift`, `X-execution`, `M-semantic-mismatch`, and `E-result-mismatch`.

## Task 2: Implement Evidence-Based Failure Attribution

**Files:**
- Modify: `evaluation/metrics/failure_taxonomy.py`
- Test: `apps/api/tests/unit/evaluation/test_failure_taxonomy.py`

- [ ] **Step 1: Replace the classifier with evidence helpers**

Update `evaluation/metrics/failure_taxonomy.py` so it keeps the existing public functions but adds small helpers. The final structure should include:

```python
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
        if _has_semantic_mismatch_evidence(session):
            return "M-semantic-mismatch"
        return "E-result-mismatch"

    return "E-result-mismatch"
```

- [ ] **Step 2: Update `first_blocking_stage` to honor root-cause evidence**

In the same file, update `first_blocking_stage` so callers can pass either raw booleans or the computed `failure_root_cause`:

```python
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
    if root_cause.startswith("M-"):
        return "semantic_mismatch"
    if root_cause.startswith("E-result"):
        return "result_validation"
    if root_cause.startswith("E-"):
        return "evaluation_error"
    return None
```

- [ ] **Step 3: Add helper functions at the bottom of the file**

Add these helpers under the existing `_sql_draft_has_schema_risk` logic or replace that helper if it is no longer used:

```python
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
```

- [ ] **Step 4: Run the focused tests until green**

Run:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest apps/api/tests/unit/evaluation/test_failure_taxonomy.py -q
```

Expected result: all tests in `test_failure_taxonomy.py` pass.

## Task 3: Verify Existing Evaluation Reporting Still Works

**Files:**
- No planned source changes unless tests expose a compatibility issue.
- Test: `apps/api/tests/unit/evaluation/test_evaluation_observability.py`
- Test: `apps/api/tests/unit/evaluation/test_evaluation_runner.py`

- [ ] **Step 1: Run observability and runner regression tests**

Run:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest apps/api/tests/unit/evaluation/test_evaluation_observability.py apps/api/tests/unit/evaluation/test_evaluation_runner.py -q
```

Expected result: both test files pass. Existing summary fields such as `failure_root_cause_rate`, `first_blocking_stage_rate`, and `repair_recovery_rate_by_failure_root_cause` remain present.

- [ ] **Step 2: If runner tests expect legacy bucket names, update only test fixtures that assert explicit synthetic bucket names**

Only change tests if they are asserting literal old names from synthetic fixtures and the new buckets are intentional. Do not change production report field names.

Example acceptable fixture update:

```python
"failure_root_cause": "E-result-mismatch",
"first_blocking_stage": "result_validation",
```

Example unacceptable change:

```python
"failure_cause_v2": "E-result-mismatch"
```

The second example is not allowed because the MVP preserves report schema.

## Task 4: Run Lint And Governance Checks

**Files:**
- Modify only if checks expose real issues in changed files.

- [ ] **Step 1: Run ruff on changed Python files**

Run:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run ruff check evaluation/metrics/failure_taxonomy.py apps/api/tests/unit/evaluation/test_failure_taxonomy.py
```

Expected result: `All checks passed!`

- [ ] **Step 2: Run repository structure governance**

Run:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run python tools/ci/check_repository_structure.py
```

Expected result: repository structure check passes.

- [ ] **Step 3: Run test governance**

Run:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run python tools/ci/check_test_governance.py
```

Expected result: test governance check passes.

## Task 5: Commit The Implementation

**Files:**
- Stage:
  - `evaluation/metrics/failure_taxonomy.py`
  - `apps/api/tests/unit/evaluation/test_failure_taxonomy.py`
  - `docs/superpowers/plans/2026-06-19-failure-attribution-mvp.md`

- [ ] **Step 1: Review the diff**

Run:

```bash
git diff --stat
git diff -- evaluation/metrics/failure_taxonomy.py apps/api/tests/unit/evaluation/test_failure_taxonomy.py
```

Expected result: only the failure taxonomy implementation, tests, and implementation plan are changed.

- [ ] **Step 2: Stage the files**

Run:

```bash
git add evaluation/metrics/failure_taxonomy.py apps/api/tests/unit/evaluation/test_failure_taxonomy.py docs/superpowers/plans/2026-06-19-failure-attribution-mvp.md
```

Expected result: the three intended paths are staged.

- [ ] **Step 3: Commit**

Run:

```bash
git commit -m "feat: classify evaluation failure attribution"
```

Expected result: commit succeeds with the implementation and plan.
