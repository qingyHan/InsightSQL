# Failure Attribution MVP Design

Date: 2026-06-19

## Context

InsightSQL has completed the trusted-query observability baseline. A query session can now expose trace events, semantic context, safety decisions, and normalized repair attempts through the backend read model and evaluation payloads.

The next strategic step for stage 2 is not to broaden SQL generation immediately. The current gap is that evaluation can already receive rich evidence, but failure attribution still relies on a compact heuristic in `evaluation/metrics/failure_taxonomy.py`. That makes it harder to tell whether a failed case belongs to understanding, grounding, planning, compilation, safety, execution, repair, or semantic mismatch.

## Goals

1. Make evaluation distinguish the major stage 2 failure layers:
   - understanding
   - grounding
   - planning
   - compilation
   - safety
   - execution
   - repair
   - semantic mismatch
   - result validation
2. Reuse the trusted-query evidence already emitted by the runtime:
   - `trace_events`
   - `semantic_context`
   - `safety_decisions`
   - `repair_taxonomy`
   - `execution_result.error_type`
3. Keep the change in the evaluation/reporting layer so it is low-risk and directly verifiable.
4. Preserve existing report fields:
   - `failure_root_cause`
   - `first_blocking_stage`
   - `failure_root_cause_rate`
   - `first_blocking_stage_rate`

## Non-Goals

This MVP does not change SQL generation, planning, compiler output, runtime execution, repair strategies, OpenAPI contracts, or QueryWorkbench UI.

It also does not introduce a full dialect abstraction or a full query IR. Those remain later stage 2 work once failure attribution can measure whether engine changes improve the right layer.

## Current Evidence Sources

The design relies on existing source paths:

- `evaluation/metrics/failure_taxonomy.py`: current root-cause and blocking-stage classification.
- `evaluation/runners/session_payload.py`: extracts `trace_events`, `semantic_context`, `safety_decisions`, and normalized repair attempts from sessions.
- `evaluation/reporting/case_report.py`: appends `failure_root_cause` and `first_blocking_stage` to each case report.
- `evaluation/reporting/run_summary.py`: aggregates failure root-cause and blocking-stage rates.
- `apps/api/app/domain/sql/repair_taxonomy_service.py`: normalizes repair failure family, category, layer, and outcome.
- `apps/api/app/security/sql_safety_service.py`: emits structured safety allow/block decisions.
- `apps/api/app/application/execution/service.py`: carries execution errors and safety decisions into `ExecutionResult`.

## Proposed Classification Contract

`failure_root_cause` should use stable, compact bucket strings:

- `PASS`: case passed.
- `U-understanding`: intent, metric, dimension, clarification, or slot-level understanding failure.
- `U-grounding`: trace or semantic evidence shows grounding failure before a valid query plan or executable draft.
- `P-planning`: query plan was absent, incomplete, or strategy mismatched.
- `C-compilation`: SQL draft was missing or compiler output failed before execution.
- `C-contract-drift`: compiled dependency, source-step, wrapper, post-node, or step-graph contract drift.
- `S-safety`: SQL safety gateway blocked execution.
- `X-execution`: runtime SQL execution failed for syntax, permission, timeout, object-not-found, or unknown execution errors that are not better explained by safety or contract drift.
- `R-repair`: repair was attempted but did not recover the case.
- `M-semantic-mismatch`: result mismatch is likely tied to semantic context, schema warnings, missing mappings, or semantic-result repair taxonomy.
- `E-result-mismatch`: SQL executed but result comparison failed without stronger semantic evidence.
- `E-evaluation`: evaluation infrastructure failed.

`first_blocking_stage` should use parallel stage buckets:

- `pass`
- `understanding`
- `grounding`
- `planning`
- `compilation`
- `safety`
- `execution`
- `repair`
- `semantic_mismatch`
- `result_validation`
- `evaluation_error`

## Classification Order

The classifier should be deterministic and evidence-prioritized:

1. Pass cases return `PASS` and `pass`.
2. Evaluation errors and timeouts keep their existing evaluation-level handling.
3. Understanding failures remain first among product pipeline failures.
4. Grounding failures are detected from failed trace events or missing/low semantic evidence before planning.
5. Planning failures are detected from `planning_success`.
6. Compilation failures are detected from `compilation_success` and compiler/contract evidence.
7. Safety blocks are detected from `safety_decisions` with `decision == "block"` or execution-level safety decisions.
8. Repair failures use normalized repair taxonomy and repair status.
9. Execution failures use `execution_result.error_type`, with contract drift separated from generic execution errors.
10. Result mismatches split into semantic mismatch when semantic evidence, schema warnings, or semantic-result repair taxonomy indicates semantic risk; otherwise they remain result validation.

## Data Flow

1. `EvaluationRunner._run_case` fetches a completed or failed query session.
2. `EvaluationSessionPayload.from_session` normalizes session evidence.
3. `EvaluationCaseReportAssembler.build` constructs the case report.
4. `failure_taxonomy` receives the case report and session payload.
5. The classifier writes `failure_root_cause` and `first_blocking_stage`.
6. `EvaluationRunSummaryBuilder` aggregates the existing summary fields.

No runtime endpoint, frontend component, or SQL compiler consumes this classifier.

## Implementation Shape

The implementation should remain small:

1. Refactor `evaluation/metrics/failure_taxonomy.py` into evidence helpers:
   - safety block detection
   - grounding failure detection
   - repair taxonomy family extraction
   - semantic mismatch evidence detection
   - contract drift detection
2. Keep public functions compatible:
   - `classify_failure_root_cause(case_report, session)`
   - `first_blocking_stage(case_report)`
   - `repair_categories(repair_attempts)`
3. Add a direct unit test file for failure taxonomy behavior.
4. Avoid changing report output schema beyond the bucket values.

## Testing Plan

Add direct tests for `evaluation/metrics/failure_taxonomy.py` covering:

1. Existing pass behavior stays `PASS` / `pass`.
2. Existing understanding, planning, and compilation ordering stays intact.
3. A safety block decision maps to `S-safety` and `safety`.
4. A failed grounding trace maps to `U-grounding` and `grounding`.
5. Repair taxonomy with contract drift maps to `C-contract-drift` or repair, depending on whether the case reached repair failure first.
6. Repair taxonomy with semantic result evidence maps to semantic mismatch when the final failure is result mismatch.
7. Execution failure without safety or contract drift maps to `X-execution`.
8. Result mismatch with schema warnings maps to `M-semantic-mismatch`.
9. Result mismatch without semantic evidence maps to `E-result-mismatch`.

Run focused verification:

- `uv run pytest apps/api/tests/unit/evaluation/test_failure_taxonomy.py -q`
- `uv run pytest apps/api/tests/unit/evaluation/test_evaluation_observability.py apps/api/tests/unit/evaluation/test_evaluation_runner.py -q`
- `uv run ruff check evaluation/metrics/failure_taxonomy.py apps/api/tests/unit/evaluation/test_failure_taxonomy.py`

If repository governance requires it, also run:

- `uv run python tools/ci/check_repository_structure.py`
- `uv run python tools/ci/check_test_governance.py`

## Acceptance Criteria

1. Evaluation can explicitly separate understanding, grounding, planning, compilation, safety, execution, repair, semantic mismatch, and result validation failures.
2. Existing evaluation reports keep their current fields and aggregate summaries.
3. New taxonomy behavior is covered by direct unit tests.
4. No runtime query behavior changes.
5. No frontend or OpenAPI changes are required for this MVP.

## Follow-Up Work

After this MVP lands, the next stage 2 candidates are:

1. Add `sql_generation_provenance` to `SqlDraftStep` so generation ownership is visible per step.
2. Add a minimal dialect capability profile to support safer compiler and safety-gateway decisions.
3. Use the improved taxonomy to compare SQL engine changes by failure layer instead of only overall end-to-end accuracy.
