# API App

FastAPI backend application. This directory is the backend deployable app under
the monorepo `apps/` boundary, parallel to `apps/web`.

API contract and frontend integration standard:

- [API.md](API.md)

Current internal structure:

```text
apps/api/
  app/
    api/                 # HTTP route / dependency / response layer
    application/         # use-case orchestration
    domain/              # domain policies and pure business rules
    infrastructure/      # DB / LLM / external adapters
  tests/
  migrations/
  pyproject.toml
```

Naming note:

- `apps/api` names the backend deployable app, parallel to `apps/web`.
- `apps/api/app/api` names the internal HTTP interface layer for routes,
  dependencies, response helpers, and request/response boundaries.
- Business orchestration belongs in `application`, stable rules belong in
  `domain`, and external adapters belong in `infrastructure`.
