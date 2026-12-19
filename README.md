# InsightSQL

InsightSQL is a monorepo for a conversational Text-to-SQL data insight platform.
New work stays inside the architecture below and keeps deployable apps, shared
contracts, evaluation assets, and modeling assets under clear ownership.

## Layout

```text
apps/          Deployable applications: API and Web
packages/      Shared contracts and optional shared packages
configs/       Versioned runtime configuration
datasets/      Governed demo, labeled, raw, staging, and processed data assets
evaluation/    Evaluation runners, metrics, suites, and generated reports
modeling/      Training, exports, reports, splits, and model-side assets
infra/         Docker, deployment, and monitoring assets
tools/         CI, local development, data, and release tools
docs/          Formal architecture, decisions, onboarding, operations, and evaluation docs
```

Windows (primary local development environment):

```powershell
python -m pip install uv
uv sync --project apps/api --extra dev
Set-Location apps/web
npm ci
Set-Location ../..
pwsh -File tools/dev/verify_windows.ps1
```

Linux/macOS:

```bash
make batch0-verify
```

See `docs/operations/startup.md` for local startup and fallback modes. The
architecture reference is `docs/architecture/architecture.md`.
