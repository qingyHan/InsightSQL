# ADR 0001: Root Monorepo Rebuild Boundary

## Status

Accepted.

## Context

The original InsightSQL codebase has been moved under `old/` as a migration source. The new repository root is being rebuilt from a clean architecture boundary.

The old root layout mixed deployable applications, configuration, datasets, evaluation, modeling, scripts, generated outputs, local runtime state, and course materials. Continuing with that layout would preserve the old coupling and make future architecture work harder.

## Decision

Use a monorepo layout with these first-class roots:

```text
apps/
packages/
configs/
datasets/
evaluation/
modeling/
infra/
tools/
docs/
```

The following roots are local or transitional and must remain ignored:

```text
old/
作业/
runtime/
outputs/
docs/learn/
```

Batch 0 creates only the repository skeleton, documentation, and structure guard. Business code migration starts in later batches.

## Consequences

- `old/` is a migration source only.
- New code must not import from or run through `old/`.
- Root-level `backend/`, `frontend/`, `scripts/`, `docker/`, and `data/` are no longer accepted target roots.
- Structure checks must run before migration batches are considered complete.
