# InsightSQL Delivery Closeout Implementation Plan

This execution plan lives under the repository-approved evaluation documentation root.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close InsightSQL to a reproducible delivery standard using only the configured remote LLM, Podman-compatible infrastructure, real model-backed feedback, and an independently valid real holdout set.

**Architecture:** Preserve the existing route/service/orchestrator and governance architecture. Extend the developer tooling at its current ownership boundaries: one container-runtime resolver feeds stack scripts and `full_verify`; one deterministic question source feeds the existing real query-session route; existing export, holdout, evaluation, training-ops, and scorecard pipelines remain the evidence owners.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, pytest, Ruff, React, TypeScript, Vitest, OpenAPI, Podman Compose, remote SiliconFlow OpenAI-compatible API.

## Global Constraints

- Never start, probe, or test a local LLM. `INSIGHTSQL_LLM_BACKEND=api` is mandatory for model-backed evidence.
- Never fabricate feedback, session exports, holdout cases, evaluation results, or release reports.
- Container validation must work with Podman and must not require a Docker daemon.
- Preserve all pre-existing dirty-worktree changes. Do not reset, revert, stage, or commit unrelated files.
- Use focused tests while implementing. Run broad verification only after the focused gates pass.
- A repeated question does not count toward the 40-question real holdout target.
- Completion requires current artifacts, not merely successful console output.

---

## Task 1: Make Container Tooling Runtime-Neutral

**Files:**
- Create: `tools/dev/container_runtime.py`
- Create: `apps/api/tests/unit/tools/test_container_runtime.py`
- Modify: `tools/dev/validate_docker_stack.py`
- Modify: `tools/dev/full_verify.py`
- Modify: `tools/dev/start_local_stack.sh`
- Modify: `tools/dev/start_local_stack.ps1`
- Modify: `Makefile`
- Modify as required: `tools/ci/test_governance_scripts.py`

- [x] Add failing unit tests for explicit runtime selection, Podman-first auto-detection, Docker fallback, compose command construction, and unavailable-runtime diagnostics.
- [x] Implement a small runtime resolver honoring `INSIGHTSQL_CONTAINER_RUNTIME`, then Podman, then Docker.
- [x] Route stack validation and `full_verify` through the resolver while retaining compatible command names where contracts require them.
- [x] Add `container-up`, `container-down`, and Podman aliases; keep Docker aliases as compatibility shims.
- [x] Update shell and PowerShell launchers to use the selected runtime.
- [x] Run focused unit/governance tests and `ruff check` for touched Python files.

**Acceptance:** With Docker unavailable and Podman installed, stack command construction and verification selection pass without mentioning a required Docker daemon.

## Task 2: Provide a Unique Real Query Collection Source

**Files:**
- Modify: `tools/dev/run_runtime_feedback_smoke.py`
- Modify: `apps/api/tests/unit/tools/test_runtime_feedback_smoke.py`
- Create if useful: `configs/evaluation/runtime_feedback_questions.json`
- Modify as required: `tools/ci/check_repository_structure.py` and its focused tests

- [x] Add failing tests proving the collector rejects a target larger than the available unique question source instead of silently cycling duplicates.
- [x] Add at least 45 semantically distinct, fixture-compatible Chinese business questions covering metrics, dimensions, time windows, ranking, comparison, and trends.
- [x] Keep questions deterministic and standalone; expose source/count in the collection manifest.
- [x] Ensure `--session-only` creates no feedback labels and `--require-model-backed` rejects heuristic/fallback providers.
- [x] Run focused collector tests and Ruff.

**Acceptance:** A 40-session collection plan maps to 40 unique standalone questions and remains entirely model-backed when required.

## Task 3: Validate the Podman Stack Without a Local Model

**Files:**
- Runtime artifacts only under `runtime/` and generated reports.

- [x] Start `podman-machine-default` only if needed and record its status.
- [x] Validate Compose parsing and service startup through the runtime-neutral validator.
- [x] Confirm application dependencies become healthy without any local-LLM service or probe.
- [x] Stop unnecessary services after validation if they are not required for remote collection.

**Acceptance:** The infrastructure validation report is green under Podman and no local model process is launched.

## Task 4: Collect Real Remote-Model Sessions and Feedback

**Files:**
- Generated system database under `runtime/`
- Generated exports under `modeling/exports/`
- Generated reports under `modeling/reports/`

- [ ] Run the project remote preflight with the configured unified API profile and persist sanitized diagnostics.
- [ ] Collect at least 10 completed model-backed sessions with submitted feedback through `/api/query-sessions`, approval routes, and feedback routes.
- [ ] Collect enough additional `--session-only` model-backed sessions to make at least 40 unique holdout-source questions available.
- [ ] Export runtime feedback and query sessions from the actual system database.
- [ ] Verify provider attribution, unique question counts, successful completion, and absence of secret material in artifacts.

**Acceptance:** Current exports prove at least 10 model-backed feedback records and at least 40 unique model-backed completed query sessions.

## Task 5: Materialize and Evaluate the Real Holdout

**Files:**
- Generated candidates/review files under `evaluation/holdout/`
- Generated dataset under `evaluation/datasets/`
- Generated reports under `evaluation/reports/` and `modeling/reports/`

- [ ] Build candidates from real session exports with `--only-model-backed --dedupe-by-question`.
- [ ] Validate standalone-context readiness and provenance; do not copy demo/synthetic labels into the real set.
- [ ] Review/materialize at least 40 unique approved real cases using the repository's existing review and validation commands.
- [ ] Run contract gates and real holdout evaluation.
- [ ] Confirm `strict_end_to_end_matched`, slot-level metrics, result-match metrics, and failure-case reports are freshly generated.

**Acceptance:** The real holdout validator reports at least 40 approved, unique, standalone-ready, model-backed cases with no invalid approvals or duplicate-question inflation.

## Task 6: Refresh Feedback, Training, and Delivery Governance

**Files:**
- Generated reports under `modeling/reports/`
- Generated training assets under `modeling/exports/` and configured training directories

- [x] Refresh runtime-feedback dashboard, gap report, preference/revision assets, and training pack from the real export.
- [x] Refresh training-ops and project-governance reports.
- [ ] Ensure the current successful remote preflight replaces stale 403-era diagnostics.
- [ ] Generate a fresh release scorecard and reconcile counts across project status, training ops, delivery center, and full-verify reports.

**Acceptance:** All governance surfaces agree on counts and readiness; no stale provider failure remains the latest evidence.

## Task 7: Close Backend, Frontend, and Contract Gates

**Files:**
- Modify only where failing verification identifies a real defect.
- Regenerate: `packages/contracts/openapi/openapi.json`
- Regenerate: `apps/web/src/types/api.gen.ts`

- [x] Run backend focused tests for query sessions, feedback, semantic loading, SQL safety/repair, evaluation, and delivery routes.
- [x] Export/check OpenAPI and regenerate/check frontend API types.
- [x] Run frontend typecheck, unit tests, and production build.
- [x] Run repository-structure and test-governance guards.
- [x] Diagnose every failure before editing; add regression coverage for any code defect fixed.

**Acceptance:** Backend, frontend, OpenAPI, structure, and governance checks all pass against the same source state.

## Task 8: Produce Final Delivery Evidence

**Files:**
- Generated: `modeling/reports/release-scorecard-latest.json`
- Generated: `modeling/reports/full-verify-latest.json`
- Generated delivery-center/project/training reports
- Create or update only if required: delivery handoff report under the existing report ownership path

- [ ] Run the complete verification pipeline once, using Podman and the remote API only.
- [ ] Audit `full-verify-latest.json` for zero failed steps and zero failed gates.
- [ ] Audit `release-scorecard-latest.json` for `ready: true` and zero blockers.
- [ ] Verify at least 10 model-backed feedback records and 40 valid real holdout cases in final artifacts.
- [x] Scan generated artifacts for secrets, machine-only absolute paths, stale timestamps, and contradictory counts.
- [ ] Record reproducible commands, environment prerequisites, known residual risks, and artifact locations.

**Acceptance:** A new developer can reproduce the green delivery decision using documented commands, remote credentials, and Podman, without any local model.
