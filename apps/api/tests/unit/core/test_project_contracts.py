"""项目级契约测试。

覆盖后端 Settings 与 `.env.example` 的配置键一致性，以及前端 service 中引用的 API path
是否存在于后端 router。
不覆盖 OpenAPI 字段 schema 细节和业务接口行为。
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

from app.core.config import Settings
from app.main import app

ROOT = Path(__file__).resolve().parents[5]


def _settings_env_names() -> set[str]:
    names: set[str] = set()
    for name, field in Settings.model_fields.items():
        names.add(f"INSIGHTSQL_{name.upper()}")
        alias = getattr(field, "validation_alias", None)
        if alias is None:
            continue
        choices = getattr(alias, "choices", None)
        if choices:
            names.update(str(choice) for choice in choices)
        else:
            names.add(str(alias))
    return names


def _env_example_keys() -> set[str]:
    keys: set[str] = set()
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\s*#?\s*([A-Z0-9_]+)=", line)
        if match:
            keys.add(match.group(1))
    return keys


def test_env_example_documents_runtime_settings() -> None:
    settings_names = _settings_env_names()
    documented_keys = _env_example_keys()
    missing = settings_names - documented_keys
    extras = documented_keys - settings_names
    allowed_extras = {
        key
        for key in extras
        if key.startswith("INSIGHTSQL_TEST_MYSQL_") or key.startswith("INSIGHTSQL_TEST_POSTGRES_")
    }

    assert missing == set()
    assert extras - allowed_extras == set()
    Settings(_env_file=ROOT / ".env.example")


def _normalize_frontend_path(path: str) -> str:
    normalized = re.sub(r"\?.*$", "", path)
    normalized = re.sub(r"\$\{[^}]+\}", "{param}", normalized)
    normalized = re.sub(r"(?<!/)\{param\}$", "", normalized)
    return normalized if normalized.startswith("/api") else f"/api{normalized}"


def _frontend_api_paths() -> set[str]:
    api_ts = (ROOT / "apps" / "web" / "src" / "services" / "api.ts").read_text(encoding="utf-8")
    prefixes = (
        "/auth",
        "/datasources",
        "/semantic-models",
        "/query-sessions",
        "/local-llm",
        "/system-runtime",
        "/runtime-feedback",
        "/training-ops",
        "/access-control",
        "/delivery-center",
        "/monitor-rules",
        "/alerts",
        "/audit",
        "/tasks",
    )
    paths: set[str] = set()
    for match in re.finditer(r"([`\"'])(/[^`\"']+)\1", api_ts):
        path = match.group(2)
        if path.startswith(prefixes):
            paths.add(_normalize_frontend_path(path))
    return paths


def _backend_api_paths() -> set[str]:
    paths: set[str] = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        if path.startswith("/api"):
            paths.add(re.sub(r"\{[^/]+\}", "{param}", path))
    return paths


def test_frontend_api_paths_exist_in_backend_router() -> None:
    assert _frontend_api_paths() - _backend_api_paths() == set()


def test_training_ops_builder_stays_in_application_boundary() -> None:
    from app.application.training_ops import TrainingOpsService, builder

    source = inspect.getsource(builder)
    assert "_resolve_parent" not in source
    assert "app.api.routes" not in source
    assert "OperationalExportService()" not in source
    assert "LLMDataPolicyService()" not in source
    assert "TrainingArtifactStore()" not in source
    assert "REPORT_PATHS:" not in source
    training_ops_service = TrainingOpsService()
    payload = builder.build_payload(training_ops_service.dependencies)
    assert set(payload["reports"]) == set(training_ops_service.dependencies.report_paths)
