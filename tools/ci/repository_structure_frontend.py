"""Frontend governance checks for repository structure validation."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _frontend_feature_boundary_violations() -> list[str]:
    violations: list[str] = []
    forbidden_paths = (
        ROOT / "apps" / "web" / "src" / "components" / "query-workbench",
        ROOT / "apps" / "web" / "src" / "components" / "QueryWorkbench.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "QueryWorkbenchComposeBar.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "QueryWorkbenchEmptyState.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "QueryWorkbenchHistoryCard.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "QueryWorkbenchHistoryRail.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "AuditCenter.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "DeliveryCenterPanel.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "SemanticPanel.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "TaskCenterPanel.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "AccessControlPanel",
        ROOT / "apps" / "web" / "src" / "components" / "AlertCenter",
        ROOT / "apps" / "web" / "src" / "components" / "DatasourcePanel",
        ROOT / "apps" / "web" / "src" / "components" / "DatasourcePanel.tsx",
        ROOT / "apps" / "web" / "src" / "components" / "LocalLLMPanel",
        ROOT / "apps" / "web" / "src" / "components" / "RuntimeFeedbackPanel",
        ROOT / "apps" / "web" / "src" / "components" / "TrainingOpsPanel",
        ROOT / "apps" / "web" / "src" / "components" / "TrainingOpsPanel.tsx",
        ROOT / "apps" / "web" / "src" / "hooks" / "useQueryWorkbenchSessionActions.ts",
        ROOT / "apps" / "web" / "src" / "hooks" / "useQueryWorkbenchFeedbackFormState.ts",
    )
    for path in forbidden_paths:
        if path.exists():
            violations.append(
                f"{path.relative_to(ROOT).as_posix()} should live under apps/web/src/features"
            )

    retired_query_workbench_hooks = {
        ROOT / "apps" / "web" / "src" / "hooks" / "useHistoryFilterState.ts": (
            "history filter state must use useQueryChartHistoryState() directly"
        ),
    }
    for path, reason in retired_query_workbench_hooks.items():
        if path.exists():
            violations.append(f"{path.relative_to(ROOT).as_posix()}: {reason}")

    query_workbench_hook = ROOT / "apps" / "web" / "src" / "hooks" / "useQueryWorkbenchState.ts"
    if query_workbench_hook.exists():
        for line_number, line in enumerate(
            query_workbench_hook.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if "function useQueryWorkbenchState" in line:
                violations.append(
                    f"{query_workbench_hook.relative_to(ROOT).as_posix()}:{line_number}: "
                    "query workbench state must be consumed through fine-grained slice hooks"
                )
            if "@deprecated" in line or "向后兼容 Hook" in line:
                violations.append(
                    f"{query_workbench_hook.relative_to(ROOT).as_posix()}:{line_number}: "
                    "retired compatibility hook comments must not return"
                )

    workspace_navigation_paths = (
        ROOT / "apps" / "web" / "src" / "utils" / "workspaceNavigation.ts",
        ROOT / "apps" / "web" / "src" / "utils" / "workspaceNavigation.test.ts",
    )
    workspace_legacy_pattern = re.compile(r"legacy[^\n]*(workspace|target|alias)", re.I)
    for path in workspace_navigation_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "LEGACY_WORKSPACE_ALIASES" in line or workspace_legacy_pattern.search(line):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: workspace navigation "
                    "aliases must use current target terminology, not legacy naming"
                )

    local_llm_section_paths = (
        ROOT / "apps" / "web" / "src" / "features" / "local-llm" / "localLLMSectionState.ts",
        ROOT / "apps" / "web" / "src" / "features" / "local-llm" / "localLLMSectionState.test.ts",
    )
    local_llm_legacy_section_pattern = re.compile(r"legacy[^\n]*(runbook|section)", re.I)
    for path in local_llm_section_paths:
        if not path.exists():
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if "StoredLocalLLMSection" in line or local_llm_legacy_section_pattern.search(line):
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{line_number}: local LLM "
                    "section persistence must use current terminology"
                )

    styles_path = ROOT / "apps" / "web" / "src" / "styles.css"
    if styles_path.exists():
        retired_sidebar_terms = (
            ".wb-sidebar",
            "旧 sidebar",
            "sidebar 保留向下兼容",
        )
        for line_number, line in enumerate(
            styles_path.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            if any(term in line for term in retired_sidebar_terms):
                violations.append(
                    f"{styles_path.relative_to(ROOT).as_posix()}:{line_number}: "
                    "query workbench sidebar styles were retired; use wb-history and "
                    "current feature-owned layout classes"
                )

    required_paths = (
        ROOT / "apps" / "web" / "src" / "features" / "query-workbench" / "QueryWorkbench.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "query-workbench" / "shared",
        ROOT / "apps" / "web" / "src" / "features" / "query-workbench" / "canvas",
        ROOT / "apps" / "web" / "src" / "features" / "query-workbench" / "operations",
        ROOT / "apps" / "web" / "src" / "features" / "query-workbench" / "feedback",
        ROOT / "apps" / "web" / "src" / "features" / "query-workbench" / "overview",
        ROOT / "apps" / "web" / "src" / "features" / "audit" / "AuditCenter.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "delivery-center" / "DeliveryCenterPanel.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "semantic" / "SemanticPanel.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "task-center" / "TaskCenterPanel.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "access-control" / "index.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "alerts" / "index.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "datasource" / "DatasourcePanel.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "local-llm" / "index.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "runtime-feedback" / "index.tsx",
        ROOT / "apps" / "web" / "src" / "features" / "training-ops" / "TrainingOpsPanel.tsx",
    )
    for path in required_paths:
        if not path.exists():
            violations.append(
                f"{path.relative_to(ROOT).as_posix()} is required for the QueryWorkbench feature boundary"
            )

    features_root = ROOT / "apps" / "web" / "src" / "features"
    generic_feature_module_names = {
        "helpers.ts",
        "helpers.tsx",
        "helper.ts",
        "helper.tsx",
        "manager.ts",
        "manager.tsx",
        "utils.ts",
        "utils.tsx",
    }
    if features_root.exists():
        for path in sorted(features_root.rglob("*")):
            if path.name in generic_feature_module_names:
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}: feature modules must use "
                    "capability names instead of generic helpers/utils/manager files"
                )

    operations_section = (
        ROOT
        / "apps"
        / "web"
        / "src"
        / "features"
        / "query-workbench"
        / "operations"
        / "QueryWorkbenchOperationsSection.tsx"
    )
    if operations_section.exists():
        forbidden_snippets = {
            "function pipelineStageMatches": "operations pipeline filtering belongs in operationsViewModel.ts",
            "function pipelineStageSearchText": "operations pipeline search text belongs in operationsViewModel.ts",
            "function pipelineStageSortScore": "operations pipeline sorting belongs in operationsViewModel.ts",
            "function liveEventMatches": "operations live event filtering belongs in operationsViewModel.ts",
            "function liveEventSearchText": "operations live event search text belongs in operationsViewModel.ts",
            "function liveEventSortScore": "operations live event sorting belongs in operationsViewModel.ts",
            "function liveEventColor": "operations live event color view-model belongs in operationsViewModel.ts",
            "function compactRecordEntries": "operations compact record view-model belongs in operationsViewModel.ts",
            "function repairTaxonomyEntries": "operations repair taxonomy view-model belongs in operationsViewModel.ts",
            "event.guardFlags.map": "operations pipeline guard-code view-model belongs in operationsViewModel.ts",
            "event.repairHints": "operations pipeline repair-hint view-model belongs in operationsViewModel.ts",
        }
        for line_number, line in enumerate(
            operations_section.read_text(encoding="utf-8").splitlines(),
            start=1,
        ):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{operations_section.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    return violations


def _frontend_api_call_boundary_violations() -> list[str]:
    """Keep frontend API access centralized in services/httpClient.ts and services/api.ts."""

    src_root = ROOT / "apps" / "web" / "src"
    if not src_root.exists():
        return []

    allowed_fetch_files = {
        "apps/web/src/services/httpClient.ts",
    }
    allowed_low_level_api_files = {
        "apps/web/src/services/api.ts",
        "apps/web/src/services/httpClient.ts",
    }
    hardcoded_api_path_allowlist = {
        "apps/web/src/services/api.test.ts",
        "apps/web/src/services/httpClient.ts",
        "apps/web/src/services/httpClient.test.ts",
        "apps/web/src/types/api.gen.ts",
    }

    fetch_pattern = re.compile(r"\bfetch\s*\(")
    low_level_api_pattern = re.compile(r"\b(apiRequest|apiDownloadBlob)\s*(?:<[^>]+>)?\(")
    http_client_import_pattern = re.compile(r"""from\s+["'][^"']*httpClient["']""")
    api_path_pattern = re.compile(r"""["'`](?:https?://[^"'`]*)?/api(?:/|["'`])""")

    violations: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file() or path.suffix not in {".ts", ".tsx"}:
            continue
        if "node_modules" in path.parts:
            continue
        relative = path.relative_to(ROOT).as_posix()
        is_test = path.name.endswith((".test.ts", ".test.tsx"))
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if relative == "apps/web/src/services/api.ts" and "downloadApiArtifact" in line:
                violations.append(
                    f"{relative}:{line_number}: generic API artifact download helpers are not allowed; "
                    "expose domain-specific download functions instead"
                )
            if (
                relative == "apps/web/src/services/api.ts"
                and "apiDownloadBlob(" in line
                and not re.search(r"""apiDownloadBlob\(\s*(["'`]|normalizeApiDownloadPath\()""", line)
            ):
                violations.append(
                    f"{relative}:{line_number}: dynamic downloads must pass through normalizeApiDownloadPath()"
                )
            if fetch_pattern.search(line) and relative not in allowed_fetch_files and not is_test:
                violations.append(
                    f"{relative}:{line_number}: frontend fetch calls must stay in services/httpClient.ts"
                )
            if (
                low_level_api_pattern.search(line)
                and relative not in allowed_low_level_api_files
                and not is_test
            ):
                violations.append(
                    f"{relative}:{line_number}: frontend features must call services/api.ts "
                    "business functions instead of low-level apiRequest/apiDownloadBlob"
                )
            if (
                http_client_import_pattern.search(line)
                and relative not in allowed_low_level_api_files
                and not is_test
            ):
                violations.append(
                    f"{relative}:{line_number}: frontend modules must import business API "
                    "functions from services/api.ts, not services/httpClient.ts"
                )
            if api_path_pattern.search(line) and relative not in hardcoded_api_path_allowlist:
                violations.append(
                    f"{relative}:{line_number}: frontend business API paths must omit the /api prefix"
                )
    return violations


def _frontend_generated_type_boundary_violations() -> list[str]:
    """Keep generated OpenAPI path maps out of frontend feature and service code."""

    src_root = ROOT / "apps" / "web" / "src"
    if not src_root.exists():
        return []

    api_type_facade = "apps/web/src/types/api.ts"
    generated_type_file = "apps/web/src/types/api.gen.ts"
    generated_import_pattern = re.compile(
        r"""import\s+type\s+\{(?P<names>[^}]+)\}\s+from\s+["'][^"']*api\.gen["']""",
        re.DOTALL,
    )
    dynamic_import_pattern = re.compile(r"""import\s*\(\s*["'][^"']*api\.gen["']\s*\)""")

    violations: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file() or path.suffix not in {".ts", ".tsx"}:
            continue
        if "node_modules" in path.parts:
            continue
        relative = path.relative_to(ROOT).as_posix()
        if relative == generated_type_file:
            continue

        source = path.read_text(encoding="utf-8")
        if dynamic_import_pattern.search(source):
            violations.append(
                f"{relative}: generated OpenAPI types must be consumed through "
                "apps/web/src/types/api.ts, not dynamic api.gen imports"
            )

        for match in generated_import_pattern.finditer(source):
            line_number = source.count("\n", 0, match.start()) + 1
            imported_names = {
                name.strip().split(" as ", 1)[0].strip()
                for name in match.group("names").split(",")
                if name.strip()
            }
            if relative != api_type_facade:
                violations.append(
                    f"{relative}:{line_number}: frontend modules must import DTO types "
                    "from apps/web/src/types/api.ts, not api.gen.ts"
                )
                continue
            forbidden_names = imported_names - {"components"}
            if forbidden_names:
                names = ", ".join(sorted(forbidden_names))
                violations.append(
                    f"{relative}:{line_number}: api.ts may derive DTOs from generated "
                    f"components only; do not expose generated path/operation maps: {names}"
                )
    return violations


def _frontend_identity_naming_violations() -> list[str]:
    """Keep current client-header identity wording out of legacy terminology."""

    src_root = ROOT / "apps" / "web" / "src"
    if not src_root.exists():
        return []

    legacy_identity_pattern = re.compile(r"legacy[^\n]*(identity|header)|(?:identity|header)[^\n]*legacy", re.I)
    violations: list[str] = []
    for path in sorted(src_root.rglob("*")):
        if not path.is_file() or path.suffix not in {".ts", ".tsx"}:
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if legacy_identity_pattern.search(line):
                violations.append(
                    f"{relative}:{line_number}: client header identity is current "
                    "terminology and must not be described as legacy"
                )
    return violations
