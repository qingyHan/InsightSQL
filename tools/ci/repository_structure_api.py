"""API governance checks for repository structure validation."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

OPENAPI_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}

FRONTEND_API_SERVICE_DYNAMIC_DOWNLOAD_OPERATIONS = {
    ("/api/runtime-feedback/export/{artifact_key}", "get"),
    ("/api/training-ops/export/{report_key}", "get"),
    ("/api/training-ops/export/{report_key}.md", "get"),
}

API_ROUTE_OWNER_TAXONOMY = {
    "access_control": ("/access-control", "access-control"),
    "alerts": ("/alerts", "alerts"),
    "audit": ("/audit", "audit"),
    "auth": ("/auth", "auth"),
    "datasources": ("/datasources", "datasources"),
    "delivery_center": ("/delivery-center", "delivery-center"),
    "local_llm": ("/local-llm", "local-llm"),
    "monitor_rules": ("/monitor-rules", "monitor-rules"),
    "query_sessions": ("/query-sessions", "query-sessions"),
    "runtime_feedback": ("/runtime-feedback", "runtime-feedback"),
    "semantic": ("/semantic-models", "semantic"),
    "system_runtime": ("/system-runtime", "system-runtime"),
    "tasks": ("/tasks", "tasks"),
    "training_ops": ("/training-ops", "training-ops"),
}

API_ROUTE_REQUIRED_SERVICE_PROVIDERS = {
    "access_control": ("get_access_control_dependencies", "get_operational_export_service"),
    "alerts": ("get_monitor_service",),
    "audit": ("get_audit_service",),
    "datasources": ("get_datasource_service", "get_metadata_profile_service"),
    "delivery_center": ("get_delivery_center_service",),
    "local_llm": ("get_local_llm_service", "get_llm_runtime_service"),
    "monitor_rules": ("get_monitor_service",),
    "query_sessions": (
        "get_query_command_use_cases",
        "get_query_read_use_cases",
        "get_query_feedback_use_cases",
        "get_query_suggestion_use_cases",
        "get_query_export_use_cases",
        "get_background_task_service",
        "get_query_event_broker",
    ),
    "runtime_feedback": ("get_runtime_feedback_service",),
    "semantic": (
        "get_semantic_service",
        "get_semantic_suggestion_service",
        "get_semantic_bootstrap_service",
    ),
    "system_runtime": ("get_system_runtime_service",),
    "tasks": (
        "get_background_task_service",
        "get_task_center_metrics_service",
        "get_operational_export_service",
        "get_operational_archive_package_builder",
    ),
    "training_ops": ("get_training_ops_service",),
}

API_TAG_BY_PREFIX = {
    f"/api{prefix}": tag
    for prefix, tag in API_ROUTE_OWNER_TAXONOMY.values()
}

API_WEBSOCKET_ROUTE_TAXONOMY = {
    "query_sessions": {
        "/{session_id}/events": "/api/query-sessions/{session_id}/events",
    },
}

API_COLLECTION_DOMAINS = {
    "alerts",
    "datasources",
    "monitor-rules",
    "query-sessions",
    "semantic-models",
    "tasks",
}

API_OPERATIONAL_DOMAINS = {
    "access-control",
    "audit",
    "auth",
    "delivery-center",
    "local-llm",
    "runtime-feedback",
    "system-runtime",
    "training-ops",
}

API_STANDARD_EXPORT_DOMAINS = {
    "access-control",
    "delivery-center",
    "runtime-feedback",
    "system-runtime",
    "tasks",
    "training-ops",
}

API_RESOURCE_EXPORT_DOMAINS = {
    "query-sessions",
}

API_SHARED_EXPORT_LEAVES = {
    "briefing.md",
    "handoff",
    "handoff.md",
    "share.md",
    "archive-manifest",
    "archive.zip",
}

API_EXPORT_EXTRA_LEAVES_BY_DOMAIN = {
    "query-sessions": {"html", "pdf", "evidence"},
    "runtime-feedback": {"{artifact_key}"},
    "system-runtime": {"startup-guide.md"},
    "training-ops": {"{report_key}", "{report_key}.md"},
}

API_ACTION_SEGMENT_TOKENS = {
    "acknowledge",
    "approval",
    "approve",
    "archive",
    "bootstrap",
    "build",
    "clarification",
    "clarify",
    "close",
    "create",
    "delete",
    "download",
    "export",
    "follow",
    "generate",
    "logout",
    "refresh",
    "resume",
    "rollback",
    "run",
    "sync",
    "update",
}

API_ACTION_SEGMENT_ALLOWLIST = {
    "approval-decisions",
    "approval-tasks",
    "archive-manifest",
    "archive.zip",
    "bootstrap-drafts",
    "clarification-responses",
    "demo-enterprise-bootstrap-runs",
    "export",
    "follow-up-sessions",
    "offline-refresh-runs",
    "refresh-runs",
    "run-tasks",
    "schema-sync-runs",
}

API_TASK_CREATION_LEAVES = {
    "approval-tasks",
    "run-tasks",
}

API_RUN_CREATION_LEAVES = {
    "demo-enterprise-bootstrap-runs",
    "offline-refresh-runs",
    "refresh-runs",
    "runs",
    "schema-sync-runs",
}

RETIRED_OPENAPI_PATHS = {
    "/api/health": "root /health is the only health probe",
    "/api/auth/demo-session": "demo auth sessions are created via /api/auth/demo-sessions",
    "/api/auth/logout": "current auth session is deleted via DELETE /api/auth/session",
    "/api/alerts/{alert_id}/acknowledge": "alert state changes use PUT /api/alerts/{alert_id}/status",
    "/api/alerts/{alert_id}/close": "alert state changes use PUT /api/alerts/{alert_id}/status",
    "/api/datasources/{datasource_id}/sync": "datasource schema sync uses schema-sync-runs",
    "/api/datasources/bootstrap/demo-enterprise": "demo datasource bootstrap uses demo-enterprise-bootstrap-runs",
    "/api/delivery-center/refresh": "delivery refresh uses refresh-runs",
    "/api/monitor-rules/{rule_id}/run": "monitor rule sync execution uses POST /runs",
    "/api/monitor-rules/{rule_id}/run-async": "monitor rule async execution uses run-tasks",
    "/api/query-sessions/{session_id}/approve": "query session approval uses approval-decisions",
    "/api/query-sessions/{session_id}/approve-async": "query session background approval uses approval-tasks",
    "/api/query-sessions/{session_id}/clarify": "query session clarification uses clarification-responses",
    "/api/query-sessions/{session_id}/close": "query session closure uses closures",
    "/api/query-sessions/{session_id}/follow-up": "query session follow-up creation uses follow-up-sessions",
    "/api/query-sessions/{session_id}/resume": "query session resumption uses resumptions",
    "/api/runtime-feedback/refresh": "runtime feedback refresh uses refresh-runs",
    "/api/semantic-models": "semantic model saves use PUT /api/semantic-models/{datasource_id}",
    "/api/semantic-models/{datasource_id}/bootstrap": "semantic bootstrap uses bootstrap-drafts",
    "/api/semantic-models/{datasource_id}/revisions/{revision_id}/rollback": "semantic revision restore uses restorations",
    "/api/training-ops/refresh": "training ops refresh uses refresh-runs",
    "/api/training-ops/refresh-offline": "training ops offline refresh uses offline-refresh-runs",
    "/api/training-ops/reports/archive-manifest": "training ops exports live under /export",
    "/api/training-ops/reports/archive.zip": "training ops exports live under /export",
    "/api/training-ops/reports/briefing.md": "training ops exports live under /export",
    "/api/training-ops/reports/handoff": "training ops exports live under /export",
    "/api/training-ops/reports/handoff.md": "training ops exports live under /export",
    "/api/training-ops/reports/share.md": "training ops exports live under /export",
    "/api/training-ops/reports/{report_key}": "training ops exports live under /export",
    "/api/training-ops/reports/{report_key}.md": "training ops exports live under /export",
}

RETIRED_API_LITERAL_PATTERNS = {
    r"/api/health(?![A-Za-z0-9_-])": "root /health is the only health probe",
    r"/api/auth/demo-session(?![A-Za-z0-9_-])": "demo auth sessions are created via /api/auth/demo-sessions",
    r"/api/auth/logout(?![A-Za-z0-9_-])": "current auth session is deleted via DELETE /api/auth/session",
    r"/api/alerts/[^\"'`\s]+/(acknowledge|close)(?![A-Za-z0-9_-])": (
        "alert state changes use PUT /api/alerts/{alert_id}/status"
    ),
    r"/api/datasources/[^\"'`\s]+/sync(?![A-Za-z0-9_-])": (
        "datasource schema sync uses schema-sync-runs"
    ),
    r"/api/datasources/bootstrap/demo-enterprise(?![A-Za-z0-9_-])": (
        "demo datasource bootstrap uses demo-enterprise-bootstrap-runs"
    ),
    r"/api/delivery-center/refresh(?![A-Za-z0-9_-])": "delivery refresh uses refresh-runs",
    r"/api/monitor-rules/[^\"'`\s]+/run(?![A-Za-z0-9_-])": (
        "monitor rule sync execution uses POST /runs"
    ),
    r"/api/monitor-rules/[^\"'`\s]+/run-async(?![A-Za-z0-9_-])": (
        "monitor rule async execution uses run-tasks"
    ),
    r"/api/query-sessions/[^\"'`\s]+/approve(?![A-Za-z0-9_-])": (
        "query session approval uses approval-decisions"
    ),
    r"/api/query-sessions/[^\"'`\s]+/approve-async(?![A-Za-z0-9_-])": (
        "query session background approval uses approval-tasks"
    ),
    r"/api/query-sessions/[^\"'`\s]+/clarify(?![A-Za-z0-9_-])": (
        "query session clarification uses clarification-responses"
    ),
    r"/api/query-sessions/[^\"'`\s]+/close(?![A-Za-z0-9_-])": (
        "query session closure uses closures"
    ),
    r"/api/query-sessions/[^\"'`\s]+/follow-up(?![A-Za-z0-9_-])": (
        "query session follow-up creation uses follow-up-sessions"
    ),
    r"/api/query-sessions/[^\"'`\s]+/resume(?![A-Za-z0-9_-])": (
        "query session resumption uses resumptions"
    ),
    r"/api/runtime-feedback/refresh(?![A-Za-z0-9_-])": (
        "runtime feedback refresh uses refresh-runs"
    ),
    r"/api/semantic-models(?![A-Za-z0-9_/-])": (
        "semantic model saves use PUT /api/semantic-models/{datasource_id}"
    ),
    r"/api/semantic-models/[^\"'`\s]+/bootstrap(?![A-Za-z0-9_-])": (
        "semantic bootstrap uses bootstrap-drafts"
    ),
    r"/api/semantic-models/[^\"'`\s]+/revisions/[^\"'`\s]+/rollback(?![A-Za-z0-9_-])": (
        "semantic revision restore uses restorations"
    ),
    r"/api/training-ops/refresh(?![A-Za-z0-9_-])": "training ops refresh uses refresh-runs",
    r"/api/training-ops/refresh-offline(?![A-Za-z0-9_-])": (
        "training ops offline refresh uses offline-refresh-runs"
    ),
    r"/api/training-ops/reports(?![A-Za-z0-9_-])": "training ops exports live under /export",
}


def _read_openapi_paths() -> tuple[dict[str, object] | None, list[str]]:
    openapi_path = ROOT / "packages" / "contracts" / "openapi" / "openapi.json"
    if not openapi_path.exists():
        return None, [f"{openapi_path.relative_to(ROOT).as_posix()}: OpenAPI contract is missing"]

    try:
        schema = json.loads(openapi_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return None, [
            f"{openapi_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
            f"OpenAPI contract is not valid JSON: {exc.msg}"
        ]

    paths = schema.get("paths", {})
    if not isinstance(paths, dict):
        return None, [
            f"{openapi_path.relative_to(ROOT).as_posix()}: OpenAPI contract must contain a paths object"
        ]
    return paths, []


def _skip_ts_string_literal(source: str, index: int) -> int:
    quote = source[index]
    index += 1
    escaped = False
    while index < len(source):
        char = source[index]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == quote:
            return index + 1
        index += 1
    return index


def _skip_ts_type_arguments(source: str, index: int) -> int:
    if index >= len(source) or source[index] != "<":
        return index

    depth = 0
    while index < len(source):
        char = source[index]
        if char in {"'", '"', "`"}:
            index = _skip_ts_string_literal(source, index)
            continue
        if char == "<":
            depth += 1
        elif char == ">":
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return index


def _find_matching_ts_call_paren(source: str, open_index: int) -> int:
    depth = 0
    index = open_index
    while index < len(source):
        char = source[index]
        if char in {"'", '"', "`"}:
            index = _skip_ts_string_literal(source, index)
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return len(source)


def _read_ts_string_literal(source: str, index: int) -> tuple[str | None, int]:
    quote = source[index]
    index += 1
    start = index
    escaped = False
    while index < len(source):
        char = source[index]
        if escaped:
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == quote:
            return source[start:index], index + 1
        index += 1
    return None, index


def _frontend_api_service_calls(
    api_service: str,
) -> list[tuple[int, str, str | None, str, str]]:
    """Extract low-level frontend API calls as line/helper/path/kind/method tuples."""

    calls: list[tuple[int, str, str | None, str, str]] = []
    helper_pattern = re.compile(r"\b(apiRequest|apiDownloadBlob)\b")
    for match in helper_pattern.finditer(api_service):
        helper_name = match.group(1)
        index = match.end()
        while index < len(api_service) and api_service[index].isspace():
            index += 1
        index = _skip_ts_type_arguments(api_service, index)
        while index < len(api_service) and api_service[index].isspace():
            index += 1
        if index >= len(api_service) or api_service[index] != "(":
            continue

        open_index = index
        close_index = _find_matching_ts_call_paren(api_service, open_index)
        call_body = api_service[open_index : close_index + 1]
        line_number = api_service.count("\n", 0, match.start()) + 1
        index += 1
        while index < len(api_service) and api_service[index].isspace():
            index += 1

        method_match = re.search(
            r"\bmethod\s*:\s*([\"'])([A-Za-z]+)\1",
            call_body,
        )
        method = method_match.group(2).lower() if method_match else "get"
        if method not in OPENAPI_HTTP_METHODS:
            method = "get"
        if helper_name == "apiDownloadBlob":
            method = "get"

        if api_service.startswith("normalizeApiDownloadPath(", index):
            calls.append((line_number, helper_name, None, "normalized-download", method))
            continue

        if index < len(api_service) and api_service[index] in {'"', "'", "`"}:
            raw_path, _ = _read_ts_string_literal(api_service, index)
            kind = "literal" if raw_path is not None else "unclosed-literal"
            calls.append((line_number, helper_name, raw_path, kind, method))
            continue

        calls.append((line_number, helper_name, None, "dynamic", method))
    return calls


def _frontend_api_service_function_by_line(api_service: str) -> dict[int, str | None]:
    """Map service source lines to the current exported API function."""

    function_by_line: dict[int, str | None] = {}
    current_function: str | None = None
    function_pattern = re.compile(r"\s*export\s+(?:async\s+)?function\s+([A-Za-z0-9_]+)\b")
    for line_number, line in enumerate(api_service.splitlines(), start=1):
        function_match = function_pattern.match(line)
        if function_match:
            current_function = function_match.group(1)
        function_by_line[line_number] = current_function
    return function_by_line


def _frontend_api_candidate_for(raw_path: str) -> str:
    value = raw_path.strip()
    value = re.sub(r"\$\{suffix\}$", "", value)
    value = re.sub(r"\?.*$", "", value)
    value = re.sub(r"\$\{[^}]+\}", "{}", value)
    return f"/api{value}" if value.startswith("/") else value


def _frontend_api_matched_openapi_path(
    candidate: str,
    path_templates: set[str],
) -> str | None:
    if candidate in path_templates:
        return candidate
    candidate_parts = candidate.strip("/").split("/")
    for path_template in path_templates:
        template_parts = path_template.strip("/").split("/")
        if len(candidate_parts) != len(template_parts):
            continue
        if all(
            candidate_part == template_part
            or (
                candidate_part == "{}"
                and template_part.startswith("{")
                and template_part.endswith("}")
            )
            for candidate_part, template_part in zip(candidate_parts, template_parts)
        ):
            return path_template
    return None


def _frontend_api_service_openapi_violations() -> list[str]:
    """Require frontend service operations to match the generated OpenAPI contract."""

    api_service_path = ROOT / "apps" / "web" / "src" / "services" / "api.ts"
    if not api_service_path.exists():
        return [f"{api_service_path.relative_to(ROOT).as_posix()}: frontend API service is missing"]
    openapi_paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert openapi_paths is not None

    path_templates = set(openapi_paths)
    api_service = api_service_path.read_text(encoding="utf-8")
    function_by_line = _frontend_api_service_function_by_line(api_service)

    violations: list[str] = []
    for line_number, helper_name, raw_path, kind, method in _frontend_api_service_calls(
        api_service
    ):
        if kind == "normalized-download":
            if helper_name != "apiDownloadBlob":
                violations.append(
                    f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "only apiDownloadBlob may use normalizeApiDownloadPath()"
                )
            continue
        if kind != "literal" or raw_path is None:
            violations.append(
                f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                f"{helper_name} must use a literal/template path that matches OpenAPI"
            )
            continue
        if not raw_path.startswith("/"):
            violations.append(
                f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                f"{helper_name} path must be an absolute business path"
            )
            continue
        candidate = _frontend_api_candidate_for(raw_path)
        matched_path = _frontend_api_matched_openapi_path(candidate, path_templates)
        if matched_path is None:
            violations.append(
                f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                f"{helper_name} path `{raw_path}` does not match OpenAPI"
            )
            continue
        operations = openapi_paths.get(matched_path, {})
        if not isinstance(operations, dict) or method not in operations:
            violations.append(
                f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                f"{helper_name} {method.upper()} `{raw_path}` does not match an OpenAPI operation"
            )
            continue
        if method == "post":
            leaf = matched_path.rsplit("/", 1)[-1]
            function_name = function_by_line.get(line_number)
            if leaf in API_TASK_CREATION_LEAVES and not (
                isinstance(function_name, str)
                and re.fullmatch(r"create[A-Za-z0-9]+Task", function_name)
            ):
                violations.append(
                    f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "frontend task creation wrappers must use create...Task names"
                )
            if leaf in API_RUN_CREATION_LEAVES and not (
                isinstance(function_name, str)
                and re.fullmatch(r"create[A-Za-z0-9]+Run", function_name)
            ):
                violations.append(
                    f"{api_service_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "frontend run/refresh wrappers must use create...Run names"
                )
    return violations


def _frontend_api_service_coverage_violations() -> list[str]:
    """Require every application OpenAPI operation to enter the frontend API service surface."""

    api_service_path = ROOT / "apps" / "web" / "src" / "services" / "api.ts"
    if not api_service_path.exists():
        return [f"{api_service_path.relative_to(ROOT).as_posix()}: frontend API service is missing"]
    openapi_paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert openapi_paths is not None

    openapi_operations = {
        (path, method)
        for path, operations in openapi_paths.items()
        if path.startswith("/api/") and isinstance(operations, dict)
        for method in operations
        if method in OPENAPI_HTTP_METHODS
    }
    path_templates = set(openapi_paths)
    api_service = api_service_path.read_text(encoding="utf-8")
    covered_operations: set[tuple[str, str]] = set()
    has_normalized_download = False

    for _, helper_name, raw_path, kind, method in _frontend_api_service_calls(api_service):
        if kind == "normalized-download" and helper_name == "apiDownloadBlob":
            has_normalized_download = True
            continue
        if kind != "literal" or raw_path is None or not raw_path.startswith("/"):
            continue
        candidate = _frontend_api_candidate_for(raw_path)
        matched_path = _frontend_api_matched_openapi_path(candidate, path_templates)
        if matched_path is not None:
            covered_operations.add((matched_path, method))

    if has_normalized_download:
        covered_operations.update(FRONTEND_API_SERVICE_DYNAMIC_DOWNLOAD_OPERATIONS)

    violations: list[str] = []
    for operation in sorted(FRONTEND_API_SERVICE_DYNAMIC_DOWNLOAD_OPERATIONS):
        if operation not in openapi_operations:
            path, method = operation
            violations.append(
                f"{api_service_path.relative_to(ROOT).as_posix()}: dynamic download coverage "
                f"points to missing OpenAPI operation {method.upper()} {path}"
            )

    for path, method in sorted(openapi_operations - covered_operations):
        violations.append(
            f"{api_service_path.relative_to(ROOT).as_posix()}: missing frontend service wrapper "
            f"for {method.upper()} {path}"
        )
    return violations


def _api_prefix_contract_violations() -> list[str]:
    """Block application API version prefixes while allowing external provider protocols."""

    explicit_guarded_files = [
        ROOT / "apps" / "api" / "API.md",
        ROOT / "apps" / "api" / "app" / "main.py",
        ROOT / "apps" / "web" / "src" / "services" / "httpClient.ts",
        ROOT / "apps" / "web" / "src" / "services" / "httpClient.test.ts",
        ROOT / "packages" / "contracts" / "openapi" / "openapi.json",
        ROOT / "apps" / "web" / "src" / "types" / "api.gen.ts",
    ]
    explicit_guarded_files.extend((ROOT / "docs" / "architecture").glob("*.md"))

    guarded_roots = (
        ROOT / "apps" / "api" / "app",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "apps" / "api" / "tests",
        ROOT / "apps" / "web" / "src",
        ROOT / "evaluation",
        ROOT / "modeling" / "training",
        ROOT / "tools" / "dev",
    )
    guarded_suffixes = {".py", ".ts", ".tsx", ".sh", ".ps1"}
    guarded_files: list[Path] = []
    seen: set[Path] = set()
    for path in explicit_guarded_files:
        if path.exists() and path not in seen:
            guarded_files.append(path)
            seen.add(path)
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if "__pycache__" in path.parts or "node_modules" in path.parts:
                continue
            if not path.is_file() or path.suffix not in guarded_suffixes:
                continue
            if path not in seen:
                guarded_files.append(path)
                seen.add(path)

    forbidden_patterns = (
        re.compile(r"(?<![A-Za-z0-9_/-])/?api/v[0-9]+(?:/[A-Za-z0-9_.{}:-]+)*"),
        re.compile(r"(?<![A-Za-z0-9_])api_v[0-9]+(?![A-Za-z0-9_])"),
        re.compile(r"(?<![A-Za-z0-9_])API_V[0-9]+(?![A-Za-z0-9_])"),
    )
    provider_protocol_label_literals = {
        "lmstudio_rest_v1": "LM Studio REST status must use provider protocol naming",
        "REST API v1": "LM Studio REST user-facing copy must use provider protocol naming",
    }
    external_protocol_allowlist = {
        "apps/api/app/infrastructure/llm/local.py": {
            "/api/v1/models",
        },
        "apps/api/tests/unit/infrastructure/llm/test_local_llm_service.py": {
            "/api/v1/models",
        },
    }
    violations: list[str] = []
    for path in guarded_files:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if relative == "apps/api/API.md" and (
                "不允许新增" in line or "禁止新增" in line
            ):
                continue
            for literal, reason in provider_protocol_label_literals.items():
                if literal in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
            allowed_literals = external_protocol_allowlist.get(relative, set())
            for pattern in forbidden_patterns:
                for match in pattern.finditer(line):
                    if match.group(0) in allowed_literals:
                        continue
                    violations.append(
                        f"{relative}:{line_number}: application API paths must use the stable /api prefix"
                    )
    return violations


def _api_local_llm_status_field_naming_violations() -> list[str]:
    """Require local LLM status readiness fields to use current API naming."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "models" / "schemas.py",
        ROOT / "apps" / "api" / "app" / "infrastructure" / "llm" / "local.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "api" / "test_local_llm_api.py",
        ROOT
        / "apps"
        / "api"
        / "tests"
        / "unit"
        / "infrastructure"
        / "llm"
        / "test_local_llm_service.py",
        ROOT / "apps" / "web" / "src" / "types" / "api.ts",
        ROOT / "apps" / "web" / "src" / "types" / "api.gen.ts",
        ROOT
        / "apps"
        / "web"
        / "src"
        / "features"
        / "local-llm"
        / "LocalLLMConnectivitySection.tsx",
        ROOT / "packages" / "contracts" / "openapi" / "openapi.json",
    )
    retired_snippets = {
        "compatible_with_project": "local LLM status API uses project_ready",
        "Compatible With Project": "local LLM status OpenAPI title uses Project Ready",
        "marks_incompatible": "local LLM status tests use project readiness naming",
        "兼容性判断": "local LLM status tests describe project readiness",
        "适配当前项目": "local LLM UI labels readiness as project_ready",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for snippet, reason in retired_snippets.items():
                if snippet in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
    return violations


def _retired_openapi_path_violations() -> list[str]:
    """Block public API paths that have already been replaced by resource names."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    return [
        f"{path}: retired API path must not be exposed; {reason}"
        for path, reason in sorted(RETIRED_OPENAPI_PATHS.items())
        if path in paths
    ]


def _retired_api_literal_violations() -> list[str]:
    """Block retired public API path literals from executable code and dev tools."""

    guarded_roots = (
        ROOT / "apps" / "api" / "app",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "apps" / "web" / "src",
        ROOT / "evaluation",
        ROOT / "modeling",
        ROOT / "tools" / "dev",
    )
    guarded_suffixes = {".py", ".ts", ".tsx", ".ps1", ".sh"}
    compiled_patterns = [
        (re.compile(pattern), reason)
        for pattern, reason in RETIRED_API_LITERAL_PATTERNS.items()
    ]

    violations: list[str] = []
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*")):
            if "__pycache__" in path.parts or "node_modules" in path.parts:
                continue
            if not path.is_file() or path.suffix not in guarded_suffixes:
                continue
            relative = path.relative_to(ROOT).as_posix()
            for line_number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                for pattern, reason in compiled_patterns:
                    if pattern.search(line):
                        violations.append(
                            f"{relative}:{line_number}: retired public API path literal; {reason}"
                        )
                        break
    return violations


def _api_identity_dependency_boundary_violations() -> list[str]:
    dependencies_path = ROOT / "apps" / "api" / "app" / "api" / "dependencies.py"
    if not dependencies_path.exists():
        return []

    retired_identity_names = (
        "legacy_user_id",
        "legacy_user_role",
        "legacy_tenant_id",
        "legacy_identity",
        "has_legacy_identity",
    )
    violations: list[str] = []
    for line_number, line in enumerate(
        dependencies_path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if any(name in line for name in retired_identity_names):
            violations.append(
                f"{dependencies_path.relative_to(ROOT).as_posix()}:{line_number}: "
                "client header identity must use client_header_* names, not legacy_*"
            )
    return violations


def _api_identity_test_naming_violations() -> list[str]:
    api_test_root = ROOT / "apps" / "api" / "tests" / "unit" / "api"
    if not api_test_root.exists():
        return []

    retired_test_terms = (
        "legacy_header",
        "legacy_headers",
    )
    violations: list[str] = []
    for path in sorted(api_test_root.glob("test_*.py")):
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(term in line for term in retired_test_terms):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "client identity header tests must use client_header naming, not legacy_header"
                )
    return violations


def _api_standard_doc_violations() -> list[str]:
    """Require the API standard document to track the current OpenAPI contract."""

    api_doc_path = ROOT / "apps" / "api" / "API.md"
    if not api_doc_path.exists():
        return [f"{api_doc_path.relative_to(ROOT).as_posix()}: API standard document is missing"]
    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    api_doc = api_doc_path.read_text(encoding="utf-8")
    violations: list[str] = []
    expected_h2_headings = [
        "## 1. 权威来源",
        "## 2. 当前契约快照",
        "## 3. 命名硬规则",
        "## 4. 前端调用标准",
        "## 5. 认证、身份和请求上下文",
        "## 6. 错误响应标准",
        "## 7. 导出接口标准",
        "## 8. 后台任务与刷新运行标准",
        "## 9. API 变更准入",
        "## 10. API 治理完成判定",
        "## 11. 当前接口目录",
        "## 12. 禁止事项",
    ]
    actual_h2_headings = re.findall(r"^##\s+.+$", api_doc, flags=re.MULTILINE)
    if actual_h2_headings != expected_h2_headings:
        violations.append(
            f"{api_doc_path.relative_to(ROOT).as_posix()}: API standard H2 headings "
            f"must be sequential and stable; expected {expected_h2_headings}, got {actual_h2_headings}"
        )
    retired_alias_policy_terms = (
        "兼容窗口",
        "删除时间",
        "临时承接外部迁移",
        "并行旧路径 alias",
        "旧命名 alias",
        "并行旧路径 alias，除非",
        "parallel legacy alias",
    )
    for term in retired_alias_policy_terms:
        if term in api_doc:
            violations.append(
                f"{api_doc_path.relative_to(ROOT).as_posix()}: API standard must not "
                f"allow public retired path aliases via `{term}`"
            )
    for path in sorted(paths):
        if path not in api_doc:
            violations.append(
                f"{api_doc_path.relative_to(ROOT).as_posix()}: missing OpenAPI path {path}"
            )

    method_counts: dict[str, int] = {}
    operation_count = 0
    operation_rows: list[tuple[str, str]] = []
    group_paths: dict[str, set[str]] = {}
    for path, operations in paths.items():
        if path == "/health":
            group = "/health"
        elif path.startswith("/api/"):
            group = path.split("/")[2]
        else:
            group = ""
        if group:
            group_paths.setdefault(group, set()).add(path)
        if not isinstance(operations, dict):
            continue
        for method, operation in operations.items():
            method_upper = method.upper()
            if method_upper not in {"GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"}:
                continue
            operation_count += 1
            method_counts[method_upper] = method_counts.get(method_upper, 0) + 1
            if method in OPENAPI_HTTP_METHODS and isinstance(operation, dict):
                operation_rows.append((method_upper, path))

    required_snippets = [
        f"OpenAPI path 数：{len(paths)}",
        f"HTTP operation 数：{operation_count}",
        "## 10. API 治理完成判定",
        "## 12. 禁止事项",
        "公开 OpenAPI 只保留 `/api/*` 和 `GET /health`",
        "后端配置 `Settings.api_prefix` 固定默认值为 `/api`",
        "FastAPI 只能通过 `app.include_router(api_router, prefix=settings.api_prefix)` 挂载业务路由",
        "后端 `Settings.api_prefix`、FastAPI `include_router` 挂载点、前端 `VITE_API_BASE_URL` 默认值必须共同指向 `/api`",
        "实时通道数：1",
        "`WS /api/query-sessions/{session_id}/events`",
        "前端 WebSocket URL 只能由 `apps/web/src/services/api.ts` 的 `getSessionEventsUrl(sessionId)` 生成",
        "`getSessionEventsUrl(sessionId)` 是当前 WebSocket 事件流 URL 的唯一前端生成入口",
        "### 3.4 Route owner 与 tag 归属",
        "公开 prefix/tag 只在 `apps/api/app/api/router.py` 的 `api_router.include_router()` 中声明",
        "`apps/api/app/api/routes/*.py` 只声明模块内 `router = APIRouter()`",
        "`API_ROUTE_OWNER_TAXONOMY` 是 route module、公开 prefix 和 OpenAPI tag 的结构守卫来源",
        "后端通过 `apps/api/app/main.py` 的 `stable_operation_id(route)` 使用 route 函数名生成 OpenAPI `operationId`",
        "`FastAPI(generate_unique_id_function=stable_operation_id)`",
        "Route decorator 不手写 `operation_id`",
        "当前集合型顶层域：`alerts`、`datasources`、`monitor-rules`、`query-sessions`、`semantic-models`、`tasks`",
        "当前单例/运营型顶层域：`access-control`、`audit`、`auth`、`delivery-center`、`local-llm`、`runtime-feedback`、`system-runtime`、`training-ops`",
        "标准运营导出域：`access-control`、`delivery-center`、`runtime-feedback`、`system-runtime`、`tasks`、`training-ops`",
        "资源实例导出域：`query-sessions/{session_id}`",
        "`apps/web/src/services/api.ts` 覆盖全部 `/api/*` OpenAPI operation",
        "`apps/web/src/types/api.gen.ts` 不是业务导入面；除 `apps/web/src/types/api.ts` 外，生产代码不得直接导入它",
        "`apps/web/src/types/api.ts` 只从生成契约提取 `components` schema，不暴露 `paths` 或 `operations` 作为 feature/service 调用依据",
        "feature/component 只能导入 `services/api.ts` 暴露的业务函数和 `types/api.ts` 暴露的 DTO",
        "`DomainError`、`HTTPException` / `StarletteHTTPException`、`RequestValidationError` 必须统一经 `apps/api/app/main.py` 的 `_build_error_envelope()` 返回错误 envelope",
        "前端错误文案只能经 `apps/web/src/services/httpClient.ts` 的 `extractErrorMessageFromPayload()` 提取",
        "错误 envelope 是当前 API 契约，不是兼容 FastAPI 默认错误格式的过渡层",
        "`*-tasks` 创建接口的 `operationId` 必须使用 `create_*_task`",
        "`*-runs` 创建接口的 `operationId` 必须使用 `create_*_run`",
        "前端 service 函数名称必须跟随 OpenAPI `operationId` 的资源语义",
        "退役公开路径不得出现在 OpenAPI、后端 route、前端 service、evaluation/modeling 可执行代码或开发脚本中",
        "`tools/ci/repository_structure_api.py` 是 API 契约治理守卫 owner",
        "禁止新增 `/api/v1`、`/api/v2`、`api_v1`、`api_v2` 应用 API",
        "禁止新增与现有路径并行的退役命名 alias",
        "禁止前端组件绕过 `services/api.ts` 直接访问业务 API",
        "禁止只改后端 route，不同步 OpenAPI 和前端类型",
    ]
    required_snippets.extend(
        f"`{method}={method_counts[method]}`"
        for method in sorted(method_counts)
    )
    required_snippets.extend(
        f"| `{group}` | {len(group_paths[group])} |"
        for group in sorted(group_paths)
    )
    required_snippets.extend(
        f"| `{module_name}` | `{prefix}` | `{tag}` |"
        for module_name, (prefix, tag) in sorted(API_ROUTE_OWNER_TAXONOMY.items())
    )
    for snippet in required_snippets:
        if snippet not in api_doc:
            violations.append(
                f"{api_doc_path.relative_to(ROOT).as_posix()}: missing current contract snapshot `{snippet}`"
            )
    for method, path in sorted(operation_rows):
        snippet = f"| {method} | `{path}` |"
        if snippet not in api_doc:
            violations.append(
                f"{api_doc_path.relative_to(ROOT).as_posix()}: missing documented operation "
                f"{method} {path}"
            )
    return violations


def _api_websocket_contract_violations() -> list[str]:
    """Require realtime API channels to follow the same owner and frontend rules."""

    api_doc_path = ROOT / "apps" / "api" / "API.md"
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    frontend_src_root = ROOT / "apps" / "web" / "src"
    api_service_path = frontend_src_root / "services" / "api.ts"
    violations: list[str] = []

    api_doc = api_doc_path.read_text(encoding="utf-8") if api_doc_path.exists() else ""
    expected_channels = {
        public_path
        for channel_map in API_WEBSOCKET_ROUTE_TAXONOMY.values()
        for public_path in channel_map.values()
    }
    for public_path in sorted(expected_channels):
        if f"WS {public_path}" not in api_doc:
            violations.append(
                f"{api_doc_path.relative_to(ROOT).as_posix()}: missing WebSocket channel "
                f"standard for WS {public_path}"
            )

    seen_channels: set[str] = set()
    if not routes_root.exists():
        return [f"{routes_root.relative_to(ROOT).as_posix()}: API routes package is missing"]

    for route_path in sorted(routes_root.glob("*.py")):
        if route_path.name == "__init__.py" or route_path.stem.endswith("_builder"):
            continue
        try:
            tree = ast.parse(route_path.read_text(encoding="utf-8"), filename=route_path.as_posix())
        except SyntaxError as exc:
            violations.append(
                f"{route_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
                f"route module is not valid Python: {exc.msg}"
            )
            continue

        module_name = route_path.stem
        allowed_channels = API_WEBSOCKET_ROUTE_TAXONOMY.get(module_name, {})
        route_taxonomy = API_ROUTE_OWNER_TAXONOMY.get(module_name)
        route_prefix = route_taxonomy[0] if route_taxonomy else None
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                func = decorator.func
                if not (
                    isinstance(func, ast.Attribute)
                    and func.attr == "websocket"
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "router"
                ):
                    continue
                raw_path = _literal_string(decorator.args[0] if decorator.args else None)
                if raw_path is None:
                    violations.append(
                        f"{route_path.relative_to(ROOT).as_posix()}:{decorator.lineno}: "
                        "websocket route path must be a string literal"
                    )
                    continue
                if raw_path not in allowed_channels:
                    violations.append(
                        f"{route_path.relative_to(ROOT).as_posix()}:{decorator.lineno}: "
                        f"websocket path {raw_path!r} is not registered in "
                        "API_WEBSOCKET_ROUTE_TAXONOMY"
                    )
                    continue
                if route_prefix is None:
                    violations.append(
                        f"{route_path.relative_to(ROOT).as_posix()}:{decorator.lineno}: "
                        "websocket route module has no API_ROUTE_OWNER_TAXONOMY owner"
                    )
                    continue
                public_path = f"/api{route_prefix}{raw_path}"
                expected_public_path = allowed_channels[raw_path]
                if public_path != expected_public_path:
                    violations.append(
                        f"{route_path.relative_to(ROOT).as_posix()}:{decorator.lineno}: "
                        f"websocket public path must be {expected_public_path}, got {public_path}"
                    )
                    continue
                seen_channels.add(public_path)

    for public_path in sorted(expected_channels - seen_channels):
        violations.append(f"{public_path}: registered WebSocket channel has no route handler")

    if api_service_path.exists():
        api_service = api_service_path.read_text(encoding="utf-8")
        if "export function getSessionEventsUrl(sessionId: string): string" not in api_service:
            violations.append(
                f"{api_service_path.relative_to(ROOT).as_posix()}: "
                "must expose getSessionEventsUrl(sessionId) for the session event stream"
            )
    else:
        violations.append(f"{api_service_path.relative_to(ROOT).as_posix()}: frontend API service is missing")

    if frontend_src_root.exists():
        for path in sorted(frontend_src_root.rglob("*")):
            if path.is_dir() or path.suffix not in {".ts", ".tsx"}:
                continue
            if "node_modules" in path.parts or "api.gen.ts" in path.name:
                continue
            relative = path.relative_to(ROOT).as_posix()
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if "/events" in line and path != api_service_path and path.name != "api.test.ts":
                    violations.append(
                        f"{relative}:{line_number}: WebSocket event paths must be built by "
                        "services/api.ts getSessionEventsUrl()"
                    )
                if "new WebSocket(" in line and "getSessionEventsUrl(" not in line:
                    violations.append(
                        f"{relative}:{line_number}: WebSocket connections must use "
                        "getSessionEventsUrl() from services/api.ts"
                    )
    return violations


def _api_mount_prefix_contract_violations() -> list[str]:
    """Require backend mount and frontend default base URL to share the stable /api prefix."""

    guarded_snippets = {
        ROOT / "apps" / "api" / "app" / "core" / "config.py": {
            'api_prefix: str = "/api"': "Settings.api_prefix must default to /api",
        },
        ROOT / "apps" / "api" / "app" / "main.py": {
            "app.include_router(api_router, prefix=settings.api_prefix)": (
                "FastAPI must mount business routes through settings.api_prefix"
            ),
        },
        ROOT / "apps" / "web" / "src" / "services" / "httpClient.ts": {
            'import.meta.env.VITE_API_BASE_URL ?? "/api"': (
                "frontend HTTP client must default VITE_API_BASE_URL to /api"
            ),
        },
    }

    violations: list[str] = []
    for path, snippets in guarded_snippets.items():
        if not path.exists():
            violations.append(f"{path.relative_to(ROOT).as_posix()}: required API prefix owner is missing")
            continue
        source = path.read_text(encoding="utf-8")
        for snippet, reason in snippets.items():
            if snippet not in source:
                violations.append(f"{path.relative_to(ROOT).as_posix()}: {reason}")
    return violations


def _api_validation_command_contract_violations() -> list[str]:
    """Keep API standard validation commands aligned with executable project scripts."""

    api_doc_path = ROOT / "apps" / "api" / "API.md"
    export_script_path = ROOT / "apps" / "api" / "scripts" / "export_openapi.py"
    web_package_path = ROOT / "apps" / "web" / "package.json"

    violations: list[str] = []
    if not api_doc_path.exists():
        return [f"{api_doc_path.relative_to(ROOT).as_posix()}: API standard document is missing"]
    api_doc = api_doc_path.read_text(encoding="utf-8")

    markdown_commands = set(re.findall(r"`([^`]+)`", api_doc))
    for line in api_doc.splitlines():
        stripped = line.strip()
        if stripped.startswith(("cd ", "make ")):
            markdown_commands.add(stripped)

    required_doc_commands = {
        "cd apps/api && uv run python -m scripts.export_openapi",
        "cd apps/api && uv run python -m scripts.export_openapi --check",
        "cd apps/web && npm run gen:types",
        "cd apps/web && npm run check:types",
        "cd apps/web && npm run lint",
        "make batch0-verify",
    }
    for command in sorted(required_doc_commands - markdown_commands):
        violations.append(
            f"{api_doc_path.relative_to(ROOT).as_posix()}: missing API validation command `{command}`"
        )

    if not export_script_path.exists():
        violations.append(
            f"{export_script_path.relative_to(ROOT).as_posix()}: OpenAPI export module is missing"
        )

    if not web_package_path.exists():
        violations.append(
            f"{web_package_path.relative_to(ROOT).as_posix()}: frontend package.json is missing"
        )
        return violations

    try:
        web_package = json.loads(web_package_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        violations.append(
            f"{web_package_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
            f"package.json is not valid JSON: {exc.msg}"
        )
        return violations

    scripts = web_package.get("scripts", {})
    if not isinstance(scripts, dict):
        violations.append(
            f"{web_package_path.relative_to(ROOT).as_posix()}: package.json scripts must be an object"
        )
        return violations

    required_scripts = {
        "gen:types": "openapi-typescript ../../packages/contracts/openapi/openapi.json -o src/types/api.gen.ts",
        "check:types": "node scripts/check-openapi-types.mjs",
        "lint": "eslint src",
    }
    for script_name, expected_command in required_scripts.items():
        actual_command = scripts.get(script_name)
        if actual_command != expected_command:
            violations.append(
                f"{web_package_path.relative_to(ROOT).as_posix()}: script `{script_name}` "
                f"must be `{expected_command}`, got `{actual_command}`"
            )
    return violations


def _source_segment(source: str, node: ast.AST) -> str:
    if not hasattr(node, "lineno") or not hasattr(node, "end_lineno"):
        return ""
    lines = source.splitlines()
    return "\n".join(lines[node.lineno - 1 : node.end_lineno])


def _exception_handler_decorators(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    handlers: set[str] = set()
    for decorator in node.decorator_list:
        if not (
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr == "exception_handler"
            and isinstance(decorator.func.value, ast.Name)
            and decorator.func.value.id == "app"
            and decorator.args
        ):
            continue
        exception_ref = decorator.args[0]
        if isinstance(exception_ref, ast.Name):
            handlers.add(exception_ref.id)
        elif isinstance(exception_ref, ast.Attribute):
            handlers.add(exception_ref.attr)
    return handlers


def _api_error_envelope_contract_violations() -> list[str]:
    """Require backend handlers and frontend clients to use the current error envelope."""

    main_path = ROOT / "apps" / "api" / "app" / "main.py"
    frontend_client_path = ROOT / "apps" / "web" / "src" / "services" / "httpClient.ts"
    violations: list[str] = []

    if not main_path.exists():
        violations.append(f"{main_path.relative_to(ROOT).as_posix()}: FastAPI app entry is missing")
    else:
        source = main_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=main_path.as_posix())
        except SyntaxError as exc:
            return [
                f"{main_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
                f"main.py is not valid Python: {exc.msg}"
            ]

        function_nodes = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        builder_node = function_nodes.get("_build_error_envelope")
        if builder_node is None:
            violations.append(
                f"{main_path.relative_to(ROOT).as_posix()}: "
                "API errors must be built through _build_error_envelope()"
            )
        else:
            builder_source = _source_segment(source, builder_node)
            for field in ("error", "message", "status", "detail", "path", "method", "request_id"):
                if f'"{field}"' not in builder_source and f"'{field}'" not in builder_source:
                    violations.append(
                        f"{main_path.relative_to(ROOT).as_posix()}:{builder_node.lineno}: "
                        f"error envelope builder must manage `{field}`"
                    )

        handler_by_exception: dict[str, str] = {}
        for node in function_nodes.values():
            for exception_name in _exception_handler_decorators(node):
                handler_by_exception[exception_name] = node.name

        required_handlers = {
            "DomainError": "domain_error_handler",
            "HTTPException": "http_exception_handler",
            "StarletteHTTPException": "http_exception_handler",
            "RequestValidationError": "validation_error_handler",
        }
        for exception_name, expected_handler_name in required_handlers.items():
            handler_name = handler_by_exception.get(exception_name)
            if handler_name != expected_handler_name:
                violations.append(
                    f"{main_path.relative_to(ROOT).as_posix()}: "
                    f"{exception_name} must be handled by {expected_handler_name}()"
                )
                continue
            handler_node = function_nodes.get(handler_name)
            handler_source = _source_segment(source, handler_node) if handler_node else ""
            if "_build_error_envelope(" not in handler_source:
                violations.append(
                    f"{main_path.relative_to(ROOT).as_posix()}:{handler_node.lineno if handler_node else 1}: "
                    f"{handler_name}() must return the standard error envelope"
                )

    if not frontend_client_path.exists():
        violations.append(
            f"{frontend_client_path.relative_to(ROOT).as_posix()}: frontend HTTP client is missing"
        )
    else:
        frontend_source = frontend_client_path.read_text(encoding="utf-8")
        required_snippets = {
            "export function extractErrorMessageFromPayload": (
                "frontend error copy must go through extractErrorMessageFromPayload()"
            ),
            "record.message": "frontend error copy must prefer envelope message",
            '"message" in detail': "frontend error copy must support detail.message",
        }
        for snippet, reason in required_snippets.items():
            if snippet not in frontend_source:
                violations.append(
                    f"{frontend_client_path.relative_to(ROOT).as_posix()}: {reason}"
                )
    return violations


def _literal_string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _literal_string_list(node: ast.AST | None) -> list[str] | None:
    if not isinstance(node, ast.List):
        return None
    values: list[str] = []
    for element in node.elts:
        value = _literal_string(element)
        if value is None:
            return None
        values.append(value)
    return values


def _api_route_owner_taxonomy_violations() -> list[str]:
    """Require route module ownership to match public API prefix and tag taxonomy."""

    router_path = ROOT / "apps" / "api" / "app" / "api" / "router.py"
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    if not router_path.exists():
        return [f"{router_path.relative_to(ROOT).as_posix()}: API router is missing"]
    if not routes_root.exists():
        return [f"{routes_root.relative_to(ROOT).as_posix()}: API routes package is missing"]

    violations: list[str] = []
    route_files = {
        path.stem
        for path in routes_root.glob("*.py")
        if path.name != "__init__.py" and not path.stem.endswith("_builder")
    }
    expected_modules = set(API_ROUTE_OWNER_TAXONOMY)
    for module_name in sorted(route_files - expected_modules):
        violations.append(
            f"{(routes_root / f'{module_name}.py').relative_to(ROOT).as_posix()}: "
            "route module is not registered in API_ROUTE_OWNER_TAXONOMY"
        )
    for module_name in sorted(expected_modules - route_files):
        violations.append(
            f"{(routes_root / f'{module_name}.py').relative_to(ROOT).as_posix()}: "
            "registered route owner module is missing"
        )

    def _depends_on_provider(tree: ast.AST, provider_name: str) -> bool:
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Name) and func.id == "Depends"):
                continue
            if not node.args:
                continue
            dependency = node.args[0]
            if isinstance(dependency, ast.Name) and dependency.id == provider_name:
                return True
        return False

    for module_name in sorted(route_files & expected_modules):
        route_path = routes_root / f"{module_name}.py"
        try:
            route_tree = ast.parse(
                route_path.read_text(encoding="utf-8"), filename=route_path.as_posix()
            )
        except SyntaxError as exc:
            violations.append(
                f"{route_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
                f"route module is not valid Python: {exc.msg}"
            )
            continue

        router_call: ast.Call | None = None
        router_line = 1
        router_assignment_seen = False
        for node in ast.walk(route_tree):
            if isinstance(node, ast.Assign):
                targets = node.targets
                value = node.value
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
                value = node.value
            else:
                continue
            if not any(
                isinstance(target, ast.Name) and target.id == "router" for target in targets
            ):
                continue
            router_assignment_seen = True
            router_line = node.lineno
            if isinstance(value, ast.Call):
                router_call = value
            else:
                violations.append(
                    f"{route_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                    "route module router must be assigned from APIRouter()"
            )
            break

        if not router_assignment_seen:
            violations.append(
                f"{route_path.relative_to(ROOT).as_posix()}: "
                "route module must define router = APIRouter()"
            )
            continue
        if router_call is None:
            continue

        func = router_call.func
        if not (
            (isinstance(func, ast.Name) and func.id == "APIRouter")
            or (isinstance(func, ast.Attribute) and func.attr == "APIRouter")
        ):
            violations.append(
                f"{route_path.relative_to(ROOT).as_posix()}:{router_line}: "
                "route module router must be assigned from APIRouter()"
            )
        keyword_names = {keyword.arg for keyword in router_call.keywords if keyword.arg}
        for keyword_name in sorted(keyword_names & {"prefix", "tags"}):
            violations.append(
                f"{route_path.relative_to(ROOT).as_posix()}:{router_line}: "
                f"route module router must not declare {keyword_name}; public "
                "prefix/tags belong to api_router.include_router()"
            )
        required_providers = API_ROUTE_REQUIRED_SERVICE_PROVIDERS.get(module_name, ())
        function_names = {
            node.name for node in ast.walk(route_tree) if isinstance(node, ast.FunctionDef)
        }
        for provider_name in required_providers:
            if provider_name not in function_names:
                violations.append(
                    f"{route_path.relative_to(ROOT).as_posix()}: "
                    f"route module must expose {provider_name}() for service injection"
                )
            elif not _depends_on_provider(route_tree, provider_name):
                violations.append(
                    f"{route_path.relative_to(ROOT).as_posix()}: "
                    f"route handlers must use Depends({provider_name}) instead of "
                    "directly reading module-level service globals"
                )

    try:
        tree = ast.parse(router_path.read_text(encoding="utf-8"), filename=router_path.as_posix())
    except SyntaxError as exc:
        return [
            f"{router_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
            f"router.py is not valid Python: {exc.msg}"
        ]

    included_modules: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and func.attr == "include_router"
            and isinstance(func.value, ast.Name)
            and func.value.id == "api_router"
        ):
            continue
        if not node.args:
            violations.append(
                f"{router_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                "include_router must pass a route module router"
            )
            continue
        router_ref = node.args[0]
        if not (
            isinstance(router_ref, ast.Attribute)
            and router_ref.attr == "router"
            and isinstance(router_ref.value, ast.Name)
        ):
            violations.append(
                f"{router_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                "include_router must use <route_module>.router"
            )
            continue
        module_name = router_ref.value.id
        included_modules.add(module_name)
        expected = API_ROUTE_OWNER_TAXONOMY.get(module_name)
        if expected is None:
            violations.append(
                f"{router_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                f"route module {module_name!r} is not in API_ROUTE_OWNER_TAXONOMY"
            )
            continue

        keyword_values = {keyword.arg: keyword.value for keyword in node.keywords}
        prefix = _literal_string(keyword_values.get("prefix"))
        tags = _literal_string_list(keyword_values.get("tags"))
        expected_prefix, expected_tag = expected
        if prefix != expected_prefix:
            violations.append(
                f"{router_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                f"{module_name}.router prefix must be {expected_prefix!r}, got {prefix!r}"
            )
        if tags != [expected_tag]:
            violations.append(
                f"{router_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                f"{module_name}.router tags must be [{expected_tag!r}], got {tags!r}"
            )

    for module_name in sorted(expected_modules - included_modules):
        violations.append(
            f"{router_path.relative_to(ROOT).as_posix()}: "
            f"{module_name}.router is not included in api_router"
        )
    return violations


def _api_domain_resource_taxonomy_violations() -> list[str]:
    """Require top-level API domains to be explicit collection or operational domains."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    documented_domains = API_COLLECTION_DOMAINS | API_OPERATIONAL_DOMAINS
    route_domains = {
        prefix.removeprefix("/").split("/", 1)[0]
        for prefix, _ in API_ROUTE_OWNER_TAXONOMY.values()
    }
    violations: list[str] = []
    for domain in sorted(route_domains - documented_domains):
        violations.append(
            f"/api/{domain}: top-level API domain must be registered as collection or operational"
        )
    for domain in sorted(documented_domains - route_domains):
        violations.append(
            f"/api/{domain}: API domain taxonomy entry does not match a route owner"
        )

    for path in sorted(paths):
        if path == "/health":
            continue
        if not path.startswith("/api/"):
            violations.append(f"{path}: application API paths must live under /api or /health")
            continue
        segments = path.strip("/").split("/")
        if len(segments) < 2:
            violations.append(f"{path}: application API path is missing a top-level domain")
            continue
        domain = segments[1]
        if domain not in documented_domains:
            violations.append(f"{path}: top-level API domain `{domain}` is undocumented")
            continue
        if (
            domain in API_OPERATIONAL_DOMAINS
            and len(segments) > 2
            and segments[2].startswith("{")
        ):
            violations.append(
                f"{path}: operational API domain `{domain}` must not become an implicit collection"
            )
    return violations


def _api_attachment_response_boundary_violations() -> list[str]:
    """Keep downloadable API responses behind the shared attachment helper."""

    route_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    helper_path = ROOT / "apps" / "api" / "app" / "api" / "export_responses.py"
    violations: list[str] = []

    if not helper_path.exists():
        violations.append("apps/api/app/api/export_responses.py: attachment response helper is missing")
    else:
        helper_source = helper_path.read_text(encoding="utf-8")
        if "def attachment_response" not in helper_source:
            violations.append(
                "apps/api/app/api/export_responses.py: must expose attachment_response()"
            )
        if "Content-Disposition" not in helper_source:
            violations.append(
                "apps/api/app/api/export_responses.py: attachment_response() must set "
                "Content-Disposition in one place"
            )

    for path in sorted(route_root.glob("*.py")):
        if path.name == "__init__.py":
            continue
        relative = path.relative_to(ROOT).as_posix()
        source = path.read_text(encoding="utf-8")
        if "/export/" in source and "attachment_response(" not in source:
            violations.append(
                f"{relative}: export routes must return app.api.export_responses."
                "attachment_response()"
            )
        for lineno, line in enumerate(source.splitlines(), start=1):
            if "Content-Disposition" in line:
                violations.append(
                    f"{relative}:{lineno}: API routes must not hand-write "
                    "Content-Disposition; use attachment_response()"
                )
            if "StreamingResponse(" in line or "FileResponse(" in line:
                violations.append(
                    f"{relative}:{lineno}: download responses must use attachment_response() "
                    "instead of route-local streaming/file response construction"
                )
    return violations


def _generated_openapi_paths(generated_types: str) -> set[str]:
    paths_section = re.search(
        r"^export interface paths \{(?P<body>.*?)^export type webhooks\b",
        generated_types,
        re.MULTILINE | re.DOTALL,
    )
    if paths_section is None:
        return set()
    return set(
        re.findall(
            r'^\s+"([^"]+)":\s+\{',
            paths_section.group("body"),
            re.MULTILINE,
        )
    )


def _frontend_generated_types_openapi_violations() -> list[str]:
    """Require frontend generated OpenAPI types to track the current contract."""

    generated_types_path = ROOT / "apps" / "web" / "src" / "types" / "api.gen.ts"
    if not generated_types_path.exists():
        return [
            f"{generated_types_path.relative_to(ROOT).as_posix()}: "
            "frontend generated OpenAPI types are missing"
        ]
    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    generated_types = generated_types_path.read_text(encoding="utf-8")
    generated_paths = _generated_openapi_paths(generated_types)
    openapi_paths = set(paths)
    generated_operation_refs = set(re.findall(r'operations\["([^"]+)"\]', generated_types))
    openapi_operation_ids = {
        operation.get("operationId")
        for operations in paths.values()
        if isinstance(operations, dict)
        for method, operation in operations.items()
        if method in OPENAPI_HTTP_METHODS and isinstance(operation, dict)
    }
    openapi_operation_ids = {
        operation_id
        for operation_id in openapi_operation_ids
        if isinstance(operation_id, str) and operation_id
    }

    violations: list[str] = []
    for path in sorted(openapi_paths - generated_paths):
        violations.append(
            f"{generated_types_path.relative_to(ROOT).as_posix()}: "
            f"missing generated path {path}; run npm run gen:types"
        )
    for path in sorted(generated_paths - openapi_paths):
        violations.append(
            f"{generated_types_path.relative_to(ROOT).as_posix()}: "
            f"generated path {path} is not in OpenAPI; rerun npm run gen:types"
        )
    for operation_id in sorted(openapi_operation_ids - generated_operation_refs):
        violations.append(
            f"{generated_types_path.relative_to(ROOT).as_posix()}: "
            f"missing generated operation reference {operation_id}; run npm run gen:types"
        )
    for operation_id in sorted(generated_operation_refs - openapi_operation_ids):
        violations.append(
            f"{generated_types_path.relative_to(ROOT).as_posix()}: "
            f"generated operation reference {operation_id} is not in OpenAPI; "
            "rerun npm run gen:types"
        )
    return violations


def _api_standard_guard_naming_violations() -> list[str]:
    guarded_paths = (
        ROOT / "tools" / "ci" / "repository_structure_api.py",
        ROOT / "tools" / "ci" / "check_repository_structure.py",
    )
    retired_terms = ("legacy " + "path aliases",)
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for term in retired_terms:
                if term in line:
                    violations.append(
                        f"{relative}:{line_number}: API standard diagnostics must use retired path alias naming"
                    )
    return violations


def _api_operation_id_violations() -> list[str]:
    """Keep OpenAPI operation ids stable and independent from route paths."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    operation_ids: dict[str, str] = {}
    violations: list[str] = []
    main_path = ROOT / "apps" / "api" / "app" / "main.py"
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"

    if not main_path.exists():
        violations.append(f"{main_path.relative_to(ROOT).as_posix()}: FastAPI app is missing")
    else:
        try:
            main_tree = ast.parse(
                main_path.read_text(encoding="utf-8"), filename=main_path.as_posix()
            )
        except SyntaxError as exc:
            violations.append(
                f"{main_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
                f"main.py is not valid Python: {exc.msg}"
            )
        else:
            stable_operation_node: ast.FunctionDef | None = None
            fastapi_uses_stable_operation_id = False
            for node in ast.walk(main_tree):
                if isinstance(node, ast.FunctionDef) and node.name == "stable_operation_id":
                    stable_operation_node = node
                    continue
                if not isinstance(node, ast.Call):
                    continue
                if not (isinstance(node.func, ast.Name) and node.func.id == "FastAPI"):
                    continue
                keyword_values = {keyword.arg: keyword.value for keyword in node.keywords}
                generate_unique_id = keyword_values.get("generate_unique_id_function")
                if (
                    isinstance(generate_unique_id, ast.Name)
                    and generate_unique_id.id == "stable_operation_id"
                ):
                    fastapi_uses_stable_operation_id = True

            if stable_operation_node is None:
                violations.append(
                    f"{main_path.relative_to(ROOT).as_posix()}: "
                    "stable_operation_id(route) must define the OpenAPI operationId policy"
                )
            else:
                returns_route_name = any(
                    isinstance(child, ast.Return)
                    and isinstance(child.value, ast.Attribute)
                    and child.value.attr == "name"
                    and isinstance(child.value.value, ast.Name)
                    and child.value.value.id == "route"
                    for child in ast.walk(stable_operation_node)
                )
                if not returns_route_name:
                    violations.append(
                        f"{main_path.relative_to(ROOT).as_posix()}:"
                        f"{stable_operation_node.lineno}: stable_operation_id(route) "
                        "must return route.name"
                    )
            if not fastapi_uses_stable_operation_id:
                violations.append(
                    f"{main_path.relative_to(ROOT).as_posix()}: FastAPI() must set "
                    "generate_unique_id_function=stable_operation_id"
                )

    if not routes_root.exists():
        violations.append(f"{routes_root.relative_to(ROOT).as_posix()}: API routes package is missing")
    else:
        route_decorator_methods = OPENAPI_HTTP_METHODS | {"api_route"}
        for route_path in sorted(routes_root.glob("*.py")):
            if route_path.name == "__init__.py" or route_path.stem.endswith("_builder"):
                continue
            try:
                route_tree = ast.parse(
                    route_path.read_text(encoding="utf-8"), filename=route_path.as_posix()
                )
            except SyntaxError as exc:
                violations.append(
                    f"{route_path.relative_to(ROOT).as_posix()}:{exc.lineno}: "
                    f"route module is not valid Python: {exc.msg}"
                )
                continue
            for node in ast.walk(route_tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in node.decorator_list:
                    if not isinstance(decorator, ast.Call):
                        continue
                    func = decorator.func
                    if not (
                        isinstance(func, ast.Attribute)
                        and func.attr in route_decorator_methods
                        and isinstance(func.value, ast.Name)
                        and func.value.id == "router"
                    ):
                        continue
                    if any(keyword.arg == "operation_id" for keyword in decorator.keywords):
                        violations.append(
                            f"{route_path.relative_to(ROOT).as_posix()}:{decorator.lineno}: "
                            "route decorators must not set operation_id; rename the handler "
                            "and regenerate OpenAPI/types instead"
                        )

    for path, operations in sorted(paths.items()):
        if not isinstance(operations, dict):
            violations.append(f"{path}: OpenAPI path entry must contain operations")
            continue
        for method, operation in sorted(operations.items()):
            if method not in OPENAPI_HTTP_METHODS:
                continue
            operation_id = operation.get("operationId")
            location = f"{method.upper()} {path}"
            if not isinstance(operation_id, str) or not operation_id:
                violations.append(f"{location}: OpenAPI operationId is required")
                continue
            if not re.fullmatch(r"[a-z][a-z0-9_]*", operation_id):
                violations.append(
                    f"{location}: operationId `{operation_id}` must use lower snake_case"
                )
            if re.search(r"_api(?:_|$)", operation_id):
                violations.append(
                    f"{location}: operationId `{operation_id}` must not include route path details"
                )
            if re.search(r"_(get|post|put|patch|delete)$", operation_id):
                violations.append(
                    f"{location}: operationId `{operation_id}` must not include HTTP method suffix"
                )
            previous_location = operation_ids.get(operation_id)
            if previous_location is not None:
                violations.append(
                    f"{location}: operationId `{operation_id}` duplicates {previous_location}"
                )
            operation_ids[operation_id] = location
    return violations


def _api_export_path_taxonomy_violations() -> list[str]:
    """Keep public export endpoints under the documented export taxonomy."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    violations: list[str] = []
    for path, operations in sorted(paths.items()):
        if "/export/" not in path:
            continue
        if not isinstance(operations, dict):
            violations.append(f"{path}: OpenAPI path entry must contain operations")
            continue

        public_methods = {
            method.upper()
            for method in operations
            if method.upper() in {"GET", "POST", "PUT", "DELETE", "PATCH"}
        }
        if public_methods != {"GET"}:
            violations.append(
                f"{path}: export endpoints must expose GET only; found {sorted(public_methods)}"
            )

        segments = path.strip("/").split("/")
        if len(segments) < 4:
            violations.append(f"{path}: export endpoint must include a domain and export leaf")
            continue
        domain = segments[1]
        if domain in API_STANDARD_EXPORT_DOMAINS:
            if len(segments) < 4 or segments[2] != "export":
                violations.append(f"{path}: standard export domains must expose /api/{domain}/export/*")
                continue
            leaf = "/".join(segments[3:])
            allowed_leaves = API_SHARED_EXPORT_LEAVES | API_EXPORT_EXTRA_LEAVES_BY_DOMAIN.get(
                domain, set()
            )
            if leaf not in allowed_leaves:
                violations.append(f"{path}: export leaf is not documented for `{domain}`")
            continue
        if domain in API_RESOURCE_EXPORT_DOMAINS:
            if len(segments) < 5 or not segments[2].startswith("{") or segments[3] != "export":
                violations.append(
                    f"{path}: resource export domains must expose /api/{domain}/{{id}}/export/*"
                )
                continue
            leaf = "/".join(segments[4:])
            allowed_leaves = API_SHARED_EXPORT_LEAVES | API_EXPORT_EXTRA_LEAVES_BY_DOMAIN.get(
                domain, set()
            )
            if leaf not in allowed_leaves:
                violations.append(f"{path}: resource export leaf is not documented for `{domain}`")
            continue
        violations.append(f"{path}: export endpoint belongs to an undocumented export owner")
    return violations


def _api_path_naming_taxonomy_violations() -> list[str]:
    """Block bare action verbs from returning as public API path segments."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    violations: list[str] = []
    for path in sorted(paths):
        if not path.startswith("/api/"):
            continue
        for segment in path.strip("/").split("/")[1:]:
            normalized_segment = segment.lower()
            if normalized_segment.startswith("{"):
                continue
            if normalized_segment in API_ACTION_SEGMENT_ALLOWLIST:
                continue
            tokens = {
                token
                for token in re.split(r"[-_.]", normalized_segment)
                if token
            }
            action_tokens = sorted(tokens & API_ACTION_SEGMENT_TOKENS)
            if action_tokens:
                violations.append(
                    f"{path}: action-like path segment `{segment}` must be expressed as "
                    f"a resourceized segment; action tokens={action_tokens}"
                )
    return violations


def _api_tag_taxonomy_violations() -> list[str]:
    """Require OpenAPI tags to match the public API domain taxonomy."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    public_methods = {"GET", "POST", "PUT", "DELETE", "PATCH"}

    violations: list[str] = []
    for path, operations in sorted(paths.items()):
        if not isinstance(operations, dict):
            violations.append(f"{path}: OpenAPI path entry must contain operations")
            continue
        if path == "/health":
            for method, operation in operations.items():
                if method.upper() in public_methods and operation.get("tags", []) not in (
                    [],
                    ["health"],
                ):
                    violations.append(f"{path}: root health probe must not use a business tag")
            continue

        expected_tag = None
        for prefix, tag in API_TAG_BY_PREFIX.items():
            if path == prefix or path.startswith(f"{prefix}/"):
                expected_tag = tag
                break
        if expected_tag is None:
            violations.append(f"{path}: API path belongs to an undocumented tag domain")
            continue

        for method, operation in operations.items():
            if method.upper() not in public_methods:
                continue
            tags = operation.get("tags", [])
            if tags != [expected_tag]:
                violations.append(
                    f"{path} {method.upper()}: OpenAPI tags must be [{expected_tag!r}], got {tags!r}"
                )
    return violations


def _api_method_taxonomy_violations() -> list[str]:
    """Require resource-event API paths to keep the documented HTTP method semantics."""

    paths, openapi_violations = _read_openapi_paths()
    if openapi_violations:
        return openapi_violations
    assert paths is not None

    post_only_leaves = {
        "approval-decisions",
        "approval-tasks",
        "bootstrap-drafts",
        "clarification-responses",
        "closures",
        "demo-enterprise-bootstrap-runs",
        "demo-sessions",
        "follow-up-sessions",
        "offline-refresh-runs",
        "refresh-runs",
        "resumptions",
        "restorations",
        "run-tasks",
        "schema-sync-runs",
    }
    get_only_derived_leaves = {
        "briefing",
        "correction-repository",
        "dashboard",
        "handoff",
        "logs",
        "profile",
        "result",
        "status",
        "summary",
        "training-pack",
    }
    allowed_root_post_paths = {
        "/api/datasources",
        "/api/monitor-rules",
        "/api/query-sessions",
    }
    methods_by_exact_path = {
        "/api/alerts/{alert_id}/status": {"PUT"},
        "/api/auth/session": {"DELETE", "GET"},
        "/api/local-llm/runtime-config": {"GET", "PUT"},
        "/api/monitor-rules/{rule_id}/runs": {"GET", "POST"},
        "/api/query-sessions/{session_id}/feedback": {"GET", "POST"},
        "/api/semantic-models/{datasource_id}": {"DELETE", "GET", "PUT"},
    }
    public_methods = {"GET", "POST", "PUT", "DELETE", "PATCH"}

    violations: list[str] = []
    for path, operations in sorted(paths.items()):
        if not isinstance(operations, dict):
            violations.append(f"{path}: OpenAPI path entry must contain operations")
            continue
        methods = {
            method.upper()
            for method in operations
            if method.upper() in public_methods
        }
        if not methods:
            continue

        expected_methods = methods_by_exact_path.get(path)
        leaf = path.rsplit("/", 1)[-1]
        if expected_methods is None and leaf in post_only_leaves:
            expected_methods = {"POST"}
        if expected_methods is None and leaf in get_only_derived_leaves:
            expected_methods = {"GET"}
        if (
            expected_methods is None
            and "POST" in methods
            and path.startswith("/api/")
            and path.count("/") == 2
            and path not in allowed_root_post_paths
        ):
            violations.append(
                f"{path}: root collection POST must be explicitly allowed by API taxonomy"
            )

        if expected_methods is not None and methods != expected_methods:
            violations.append(
                f"{path}: expected methods {sorted(expected_methods)}, got {sorted(methods)}"
            )
        post_operation = operations.get("post")
        if isinstance(post_operation, dict):
            operation_id = post_operation.get("operationId")
            if leaf in API_TASK_CREATION_LEAVES and not (
                isinstance(operation_id, str)
                and re.fullmatch(r"create_[a-z0-9_]+_task", operation_id)
            ):
                violations.append(
                    f"{path}: task creation operationId must use create_*_task, "
                    f"got {operation_id!r}"
                )
            if leaf in API_RUN_CREATION_LEAVES and not (
                isinstance(operation_id, str)
                and re.fullmatch(r"create_[a-z0-9_]+_run", operation_id)
            ):
                violations.append(
                    f"{path}: run creation operationId must use create_*_run, "
                    f"got {operation_id!r}"
                )
    return violations
