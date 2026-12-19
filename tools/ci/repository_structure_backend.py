"""治理后端层间依赖、API 路由边界和退役 service 目录回流。"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _runtime_app_service_imports(path: Path) -> list[str]:
    return _runtime_forbidden_imports(path, ("app.services",))


def _runtime_forbidden_imports(path: Path, forbidden_prefixes: tuple[str, ...]) -> list[str]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=path.as_posix())
    except SyntaxError:
        return [
            f"{path.relative_to(ROOT).as_posix()}:{violation}"
            for violation in _line_scanned_forbidden_imports(lines, forbidden_prefixes)
        ]

    violations: list[str] = []

    def visit_nodes(nodes: list[ast.stmt], *, in_type_checking: bool = False) -> None:
        for node in nodes:
            if isinstance(node, ast.If) and _is_type_checking_guard(node.test):
                visit_nodes(node.body, in_type_checking=True)
                visit_nodes(node.orelse, in_type_checking=in_type_checking)
                continue
            if isinstance(node, ast.Import | ast.ImportFrom):
                if not in_type_checking and _imports_any_module_prefix(
                    node, forbidden_prefixes
                ):
                    line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                    violations.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line}")
                continue
            child_statements = [
                child
                for child in ast.iter_child_nodes(node)
                if isinstance(child, ast.stmt)
            ]
            visit_nodes(child_statements, in_type_checking=in_type_checking)

    visit_nodes(tree.body)
    return violations


def _line_scanned_app_service_imports(lines: list[str]) -> list[str]:
    return _line_scanned_forbidden_imports(lines, ("app.services",))


def _line_scanned_forbidden_imports(
    lines: list[str], forbidden_prefixes: tuple[str, ...]
) -> list[str]:
    violations: list[str] = []
    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if _line_imports_any_module_prefix(stripped, forbidden_prefixes):
            violations.append(f"{line_number}: {stripped}")
    return violations


def _is_type_checking_guard(test: ast.expr) -> bool:
    if isinstance(test, ast.Name):
        return test.id == "TYPE_CHECKING"
    if isinstance(test, ast.Attribute):
        return test.attr == "TYPE_CHECKING"
    return False


def _imports_app_services(node: ast.Import | ast.ImportFrom) -> bool:
    return _imports_any_module_prefix(node, ("app.services",))


def _imports_any_module_prefix(
    node: ast.Import | ast.ImportFrom, forbidden_prefixes: tuple[str, ...]
) -> bool:
    def is_forbidden_module(module_name: str) -> bool:
        return any(
            module_name == prefix or module_name.startswith(f"{prefix}.")
            for prefix in forbidden_prefixes
        )

    if isinstance(node, ast.ImportFrom):
        return bool(node.module) and is_forbidden_module(node.module)
    return any(is_forbidden_module(alias.name) for alias in node.names)


def _line_imports_app_services(stripped: str) -> bool:
    return _line_imports_any_module_prefix(stripped, ("app.services",))


def _line_imports_any_module_prefix(stripped: str, forbidden_prefixes: tuple[str, ...]) -> bool:
    return any(
        stripped.startswith(f"from {prefix} import ")
        or stripped.startswith(f"from {prefix}.")
        or stripped.startswith(f"import {prefix}")
        for prefix in forbidden_prefixes
    )


def _layer_service_import_violations() -> list[str]:
    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
    )
    violations: list[str] = []
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            violations.extend(_runtime_app_service_imports(path))
    return violations


def _domain_forbidden_layer_import_violations() -> list[str]:
    domain_root = ROOT / "apps" / "api" / "app" / "domain"
    violations: list[str] = []
    if not domain_root.exists():
        return violations
    forbidden_prefixes = ("app.api", "app.application", "app.infrastructure")
    for path in sorted(domain_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for violation in _runtime_forbidden_imports(path, forbidden_prefixes):
            violations.append(f"{violation} violates domain layer dependency direction")
    return violations


def _infrastructure_forbidden_layer_import_violations() -> list[str]:
    infrastructure_root = ROOT / "apps" / "api" / "app" / "infrastructure"
    violations: list[str] = []
    if not infrastructure_root.exists():
        return violations
    forbidden_prefixes = ("app.api", "app.application", "app.domain")
    for path in sorted(infrastructure_root.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        for violation in _runtime_forbidden_imports(path, forbidden_prefixes):
            violations.append(f"{violation} violates infrastructure layer dependency direction")
    return violations


def _application_service_import_violations() -> list[str]:
    application_root = ROOT / "apps" / "api" / "app" / "application"
    violations: list[str] = []
    if not application_root.exists():
        return violations
    for path in sorted(application_root.rglob("*.py")):
        violations.extend(_runtime_app_service_imports(path))
    return violations


def _offline_service_import_violations() -> list[str]:
    guarded_roots = (
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    violations: list[str] = []
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            violations.extend(_runtime_app_service_imports(path))
    return violations


def _backend_generic_module_naming_violations() -> list[str]:
    """Block ownerless generic backend module names from carrying runtime logic."""

    app_root = ROOT / "apps" / "api" / "app"
    if not app_root.exists():
        return []

    generic_module_names = {
        "helper.py",
        "helpers.py",
        "manager.py",
        "utils.py",
    }
    pruned_parts = {"__pycache__"}
    violations: list[str] = []
    for path in sorted(app_root.rglob("*.py")):
        if any(part in pruned_parts for part in path.parts):
            continue
        if path.name not in generic_module_names:
            continue
        violations.append(
            f"{path.relative_to(ROOT).as_posix()}: backend runtime modules must use "
            "capability names, not generic helper/utils/manager files"
        )
    return violations


OPERATION_SCHEMA_NAMES = {
    "AccessControlBriefingRead",
    "AccessControlHandoffRead",
    "AccessControlSummaryRead",
    "DeliveryCenterBriefingRead",
    "DeliveryCenterHandoffRead",
    "DeliveryCenterSummaryRead",
    "RuntimeFeedbackBriefingRead",
    "RuntimeFeedbackDashboardRead",
    "RuntimeFeedbackHandoffRead",
    "RuntimeFeedbackTrainingPackRead",
    "SystemRuntimeBriefingRead",
    "SystemRuntimeHandoffRead",
    "TaskCenterBriefingRead",
    "TaskCenterHandoffRead",
    "TaskCenterSummaryRead",
    "TrainingOpsBriefingRead",
    "TrainingOpsHandoffRead",
    "TrainingOpsSummaryRead",
}


DATASOURCE_SCHEMA_NAMES = {
    "ColumnProfileRead",
    "DatasourceBase",
    "DatasourceCreate",
    "DatasourceProfileRead",
    "DatasourceRead",
    "DatasourceUpdate",
    "DemoBootstrapItemRead",
    "DemoBootstrapRequest",
    "DemoBootstrapResponseRead",
    "ProfileValueStat",
    "SchemaSnapshotRead",
    "TableProfileRead",
}


QUERY_CONTRACT_NAMES = {
    "ClarificationQuestion",
    "FilterCondition",
    "FilterOperator",
    "LogicalPlan",
    "LogicalPlanNode",
    "LogicalPlanNodeType",
    "MetricFilterCondition",
    "PlanStep",
    "QueryPlan",
    "RuntimeBinding",
    "SqlDraft",
    "SqlDraftStep",
    "StructuredQueryRequest",
}


SEMANTIC_SCHEMA_NAMES = {
    "BusinessTermDefinition",
    "DrilldownRuleDefinition",
    "JoinColumnMapping",
    "JoinRelationDefinition",
    "RolePolicyDefinition",
    "RoleScopeFilterDefinition",
    "SemanticAnalysisTemplateRead",
    "SemanticBootstrapRead",
    "SemanticBootstrapRequest",
    "SemanticConfig",
    "SemanticConfigDiffRead",
    "SemanticDiffBucketRead",
    "SemanticDimensionDefinition",
    "SemanticDimensionSuggestion",
    "SemanticMetricDefinition",
    "SemanticMetricSuggestion",
    "SemanticModelRead",
    "SemanticModelUpdate",
    "SemanticRecommendedActionRead",
    "SemanticRevisionDetailRead",
    "SemanticRevisionListRead",
    "SemanticRevisionSummaryRead",
    "SemanticSuggestionRead",
    "SensitiveFieldDefinition",
    "TimeRuleDefinition",
}


RESULT_SCHEMA_NAMES = {
    "ChartSpec",
    "ExecutionDataset",
    "ExecutionResult",
    "InsightItem",
    "InsightReport",
}


QUERY_SESSION_SCHEMA_NAMES = {
    "QuerySessionApprove",
    "QuerySessionBriefingRead",
    "QuerySessionClarify",
    "QuerySessionClose",
    "QuerySessionCreate",
    "QuerySessionEvidencePackRead",
    "QuerySessionFeedbackCreate",
    "QuerySessionFeedbackRead",
    "QuerySessionFollowUpCreate",
    "QuerySessionHandoffRead",
    "QuerySessionRead",
    "QuerySessionResult",
    "QuerySessionSummaryRead",
    "QuerySuggestionItemRead",
    "QuerySuggestionRead",
}


TASK_SCHEMA_NAMES = {
    "BackgroundTaskRead",
    "MonitorRunTaskResponse",
    "QuerySessionApprovalTaskResponse",
}


MONITORING_SCHEMA_NAMES = {
    "AlertRecordRead",
    "AlertStatusUpdateRequest",
    "MonitorRuleBase",
    "MonitorRuleCreate",
    "MonitorRuleRead",
    "MonitorRuleUpdate",
    "MonitorRunRecordRead",
    "MonitorRunResponse",
}


COMMON_SCHEMA_NAMES = {
    "APIResponse",
    "HealthResponse",
    "RequestActor",
}


AUTH_SCHEMA_NAMES = {
    "AuthSessionCreate",
    "AuthSessionRead",
}


CORRECTION_SCHEMA_NAMES = {
    "CorrectionRepositoryEntryRead",
    "CorrectionRepositoryListRead",
}


LLM_SCHEMA_NAMES = {
    "LLMProviderAvailabilityRead",
    "LLMRuntimeConfigRead",
    "LLMRuntimeConfigUpdate",
    "LocalLLMStatusRead",
}


AUDIT_SCHEMA_NAMES = {
    "AuditLogRead",
}


def _operation_schema_owner_violations() -> list[str]:
    """Keep operation-center DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    operation_schemas_path = ROOT / "apps" / "api" / "app" / "models" / "operation_schemas.py"
    if not operation_schemas_path.exists():
        violations.append(
            "apps/api/app/models/operation_schemas.py: operation-center DTO owner is missing"
        )

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in OPERATION_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.operation_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                operation_imports = sorted(imported & OPERATION_SCHEMA_NAMES)
                if not operation_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import operation DTOs from app.models.operation_schemas"
                )
    return violations


def _query_contract_owner_violations() -> list[str]:
    """Keep query/IR contracts in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    query_contracts_path = ROOT / "apps" / "api" / "app" / "models" / "query_contracts.py"
    if not query_contracts_path.exists():
        violations.append(
            "apps/api/app/models/query_contracts.py: query/IR contract owner is missing"
        )

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                defined_name: str | None = None
                if isinstance(node, ast.ClassDef):
                    defined_name = node.name
                elif isinstance(node, ast.Assign):
                    for target in node.targets:
                        if isinstance(target, ast.Name) and target.id in QUERY_CONTRACT_NAMES:
                            defined_name = target.id
                            break
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    defined_name = node.target.id
                if defined_name in QUERY_CONTRACT_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{defined_name} belongs in app.models.query_contracts"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                query_imports = sorted(imported & QUERY_CONTRACT_NAMES)
                if not query_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import query/IR contracts from app.models.query_contracts"
                )
    return violations


def _semantic_schema_owner_violations() -> list[str]:
    """Keep semantic-layer DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    semantic_schemas_path = ROOT / "apps" / "api" / "app" / "models" / "semantic_schemas.py"
    if not semantic_schemas_path.exists():
        violations.append(
            "apps/api/app/models/semantic_schemas.py: semantic DTO owner is missing"
        )

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in SEMANTIC_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.semantic_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
        ROOT / "apps" / "api" / "app" / "security",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                semantic_imports = sorted(imported & SEMANTIC_SCHEMA_NAMES)
                if not semantic_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import semantic DTOs from app.models.semantic_schemas"
                )
    return violations


def _result_schema_owner_violations() -> list[str]:
    """Keep result and insight DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    result_schemas_path = ROOT / "apps" / "api" / "app" / "models" / "result_schemas.py"
    if not result_schemas_path.exists():
        violations.append("apps/api/app/models/result_schemas.py: result DTO owner is missing")

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in RESULT_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.result_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
        ROOT / "apps" / "api" / "app" / "security",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                result_imports = sorted(imported & RESULT_SCHEMA_NAMES)
                if not result_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import result DTOs from app.models.result_schemas"
                )
    return violations


def _query_session_schema_owner_violations() -> list[str]:
    """Keep query-session DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    query_session_schemas_path = (
        ROOT / "apps" / "api" / "app" / "models" / "query_session_schemas.py"
    )
    if not query_session_schemas_path.exists():
        violations.append(
            "apps/api/app/models/query_session_schemas.py: query-session DTO owner is missing"
        )

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in QUERY_SESSION_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.query_session_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
        ROOT / "apps" / "api" / "app" / "security",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                query_session_imports = sorted(imported & QUERY_SESSION_SCHEMA_NAMES)
                if not query_session_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import query-session DTOs from app.models.query_session_schemas"
                )
    return violations


def _task_schema_owner_violations() -> list[str]:
    """Keep background task DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    task_schemas_path = ROOT / "apps" / "api" / "app" / "models" / "task_schemas.py"
    if not task_schemas_path.exists():
        violations.append("apps/api/app/models/task_schemas.py: task DTO owner is missing")

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in TASK_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.task_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
        ROOT / "apps" / "api" / "app" / "security",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                task_imports = sorted(imported & TASK_SCHEMA_NAMES)
                if not task_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import task DTOs from app.models.task_schemas"
                )
    return violations


def _monitoring_schema_owner_violations() -> list[str]:
    """Keep monitoring and alert DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    monitoring_schemas_path = (
        ROOT / "apps" / "api" / "app" / "models" / "monitoring_schemas.py"
    )
    if not monitoring_schemas_path.exists():
        violations.append(
            "apps/api/app/models/monitoring_schemas.py: monitoring DTO owner is missing"
        )

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in MONITORING_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.monitoring_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
        ROOT / "apps" / "api" / "app" / "security",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                monitoring_imports = sorted(imported & MONITORING_SCHEMA_NAMES)
                if not monitoring_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import monitoring DTOs from app.models.monitoring_schemas"
                )
    return violations


def _remaining_schema_owner_violations() -> list[str]:
    """Keep remaining small DTO families out of the compatibility aggregate."""

    owner_rules = {
        "app.models.audit_schemas": (
            ROOT / "apps" / "api" / "app" / "models" / "audit_schemas.py",
            AUDIT_SCHEMA_NAMES,
        ),
        "app.models.auth_schemas": (
            ROOT / "apps" / "api" / "app" / "models" / "auth_schemas.py",
            AUTH_SCHEMA_NAMES,
        ),
        "app.models.common_schemas": (
            ROOT / "apps" / "api" / "app" / "models" / "common_schemas.py",
            COMMON_SCHEMA_NAMES,
        ),
        "app.models.correction_schemas": (
            ROOT / "apps" / "api" / "app" / "models" / "correction_schemas.py",
            CORRECTION_SCHEMA_NAMES,
        ),
        "app.models.llm_schemas": (
            ROOT / "apps" / "api" / "app" / "models" / "llm_schemas.py",
            LLM_SCHEMA_NAMES,
        ),
    }
    owner_by_name = {
        name: owner_module
        for owner_module, (_, names) in owner_rules.items()
        for name in names
    }
    residual_names = set(owner_by_name)

    violations: list[str] = []
    for owner_module, (owner_path, _names) in owner_rules.items():
        if not owner_path.exists():
            violations.append(
                f"{owner_path.relative_to(ROOT).as_posix()}: {owner_module} DTO owner is missing"
            )

    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                owner_module = owner_by_name.get(node.name)
                if owner_module is not None:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in {owner_module}"
                    )
                    continue
                violations.append(
                    f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                    f"{node.name} must not be defined in the compatibility aggregate; "
                    "define it in a dedicated app.models.*_schemas owner"
                )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "app" / "domain",
        ROOT / "apps" / "api" / "app" / "infrastructure",
        ROOT / "apps" / "api" / "app" / "security",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    guarded_paths: list[Path] = []
    main_path = ROOT / "apps" / "api" / "app" / "main.py"
    if main_path.exists():
        guarded_paths.append(main_path)
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            guarded_paths.append(path)
    for path in guarded_paths:
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=path.as_posix())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            if node.module != "app.models.schemas":
                continue
            imported = {alias.name for alias in node.names}
            residual_imports = sorted(imported & residual_names)
            if not residual_imports:
                continue
            expected_owners = sorted({owner_by_name[name] for name in residual_imports})
            line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                "must import DTOs from explicit owner modules: "
                + ", ".join(expected_owners)
            )
    return violations


def _datasource_schema_owner_violations() -> list[str]:
    """Keep datasource and profiling DTOs in their dedicated schema owner."""

    violations: list[str] = []
    schemas_path = ROOT / "apps" / "api" / "app" / "models" / "schemas.py"
    datasource_schemas_path = ROOT / "apps" / "api" / "app" / "models" / "datasource_schemas.py"
    if not datasource_schemas_path.exists():
        violations.append(
            "apps/api/app/models/datasource_schemas.py: datasource DTO owner is missing"
        )

    if schemas_path.exists():
        source = schemas_path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=schemas_path.as_posix())
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef) and node.name in DATASOURCE_SCHEMA_NAMES:
                    violations.append(
                        f"{schemas_path.relative_to(ROOT).as_posix()}:{node.lineno}: "
                        f"{node.name} belongs in app.models.datasource_schemas"
                    )

    guarded_roots = (
        ROOT / "apps" / "api" / "app" / "api",
        ROOT / "apps" / "api" / "app" / "application",
        ROOT / "apps" / "api" / "scripts",
        ROOT / "apps" / "api" / "tests",
    )
    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            lines = source.splitlines()
            try:
                tree = ast.parse(source, filename=path.as_posix())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom):
                    continue
                if node.module != "app.models.schemas":
                    continue
                imported = {alias.name for alias in node.names}
                datasource_imports = sorted(imported & DATASOURCE_SCHEMA_NAMES)
                if not datasource_imports:
                    continue
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(
                    f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line} "
                    "must import datasource DTOs from app.models.datasource_schemas"
                )
    return violations


def _application_api_import_violations() -> list[str]:
    application_root = ROOT / "apps" / "api" / "app" / "application"
    violations: list[str] = []
    if not application_root.exists():
        return violations
    for path in sorted(application_root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        try:
            tree = ast.parse(source, filename=path.as_posix())
        except SyntaxError:
            for line_number, line in enumerate(lines, start=1):
                stripped = line.strip()
                if stripped.startswith("from app.api") or stripped.startswith("import app.api"):
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {stripped}"
                    )
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Import | ast.ImportFrom):
                continue
            if isinstance(node, ast.ImportFrom):
                imports_api = bool(node.module) and (
                    node.module == "app.api" or node.module.startswith("app.api.")
                )
            else:
                imports_api = any(
                    alias.name == "app.api" or alias.name.startswith("app.api.")
                    for alias in node.names
                )
            if imports_api:
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                violations.append(f"{path.relative_to(ROOT).as_posix()}:{node.lineno}: {line}")
    return violations


def _api_service_import_violations() -> list[str]:
    guarded_paths = [ROOT / "apps" / "api" / "app" / "api" / "dependencies.py"]
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    if routes_root.exists():
        guarded_paths.extend(sorted(routes_root.glob("*.py")))

    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists() or path.name == "__init__.py":
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in _app_service_imports(path):
            violations.append(
                f"{relative}:{line_number}: {line} "
                "is a retired app.services dependency; route handlers must depend on "
                "application use cases"
            )
    return violations


def _app_service_imports(path: Path) -> list[tuple[int, str]]:
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=path.as_posix())
    except SyntaxError:
        imports: list[tuple[int, str]] = []
        for line_number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("from app.services."):
                imports.append((line_number, stripped))
            elif stripped.startswith("import app.services."):
                imports.append((line_number, stripped))
        return imports

    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module and node.module.startswith("app.services."):
                line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                imports.append((node.lineno, line))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("app.services."):
                    line = lines[node.lineno - 1].strip() if node.lineno <= len(lines) else ""
                    imports.append((node.lineno, line))
    return imports


def _api_route_cross_import_violations() -> list[str]:
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    violations: list[str] = []
    if not routes_root.exists():
        return violations
    for path in sorted(routes_root.glob("*.py")):
        if path.name == "__init__.py":
            continue
        source_stem = path.stem
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            stripped = line.strip()
            if _is_allowed_route_builder_import(source_stem, stripped):
                continue
            if stripped.startswith("from app.api.routes import ") or stripped.startswith(
                "from app.api.routes."
            ):
                violations.append(f"{relative}:{line_number}: {stripped}")
    return violations


def _is_allowed_route_builder_import(source_stem: str, stripped_import: str) -> bool:
    if source_stem.endswith("_builder"):
        parent = source_stem.removesuffix("_builder")
        return (
            stripped_import.startswith(f"from app.api.routes import {parent}")
            or stripped_import.startswith(f"from app.api.routes.{parent} import ")
        )
    builder = f"{source_stem}_builder"
    return (
        stripped_import.startswith(f"from app.api.routes import {builder}")
        or stripped_import.startswith(f"from app.api.routes.{builder} import ")
    )


def _api_route_infrastructure_import_violations() -> list[str]:
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    violations: list[str] = []
    if not routes_root.exists():
        return violations

    for path in sorted(routes_root.glob("*.py")):
        if path.name == "__init__.py":
            continue
        for violation in _runtime_forbidden_imports(path, ("app.infrastructure",)):
            violations.append(
                f"{violation} routes must receive infrastructure through "
                "application providers"
            )
    return violations


def _retired_route_builder_violations() -> list[str]:
    retired_builders = {
        "access_control_builder.py": "app.application.access_control",
        "delivery_center_builder.py": "app.application.delivery_center",
        "training_ops_builder.py": "app.application.training_ops",
    }
    return [
        f"{path.relative_to(ROOT).as_posix()} has moved to {target_module}"
        for filename, target_module in retired_builders.items()
        if (path := ROOT / "apps" / "api" / "app" / "api" / "routes" / filename).exists()
    ]


def _service_facade_violations() -> list[str]:
    services_root = ROOT / "apps" / "api" / "app" / "services"
    violations: list[str] = []
    if not services_root.exists():
        return violations
    retired_facades = {
        "audit_service.py",
        "auth_session_service.py",
        "approval_queue_review_service.py",
        "background_task_forensics_service.py",
        "background_task_service.py",
        "chart_quality_service.py",
        "chart_service.py",
        "datasource_service.py",
        "execution_service.py",
        "external_database_service.py",
        "feedback_impact_service.py",
        "few_shot_service.py",
        "grounding_service.py",
        "grounding_evidence_service.py",
        "insight_quality_service.py",
        "insight_service.py",
        "join_path_policy.py",
        "llm_data_policy_service.py",
        "llm_provider_service.py",
        "llm_retry_strategy.py",
        "llm_runtime_service.py",
        "llm_service.py",
        "local_llm_service.py",
        "logical_plan_guard_flag_builder.py",
        "logical_plan_sql_ir_builder.py",
        "logical_plan_validator.py",
        "model_router_service.py",
        "metadata_profile_service.py",
        "monitor_service.py",
        "multi_source_sql_compiler.py",
        "operational_archive_manifest_builder.py",
        "operational_export_formatters.py",
        "operational_export_service.py",
        "operational_markdown_renderer.py",
        "plan_contract_service.py",
        "planning_service.py",
        "planning_risk_flag_builder.py",
        "prompt_service.py",
        "query_analysis_orchestrator.py",
        "query_event_service.py",
        "query_execution_orchestrator.py",
        "query_feedback_service.py",
        "query_runtime_recovery_service.py",
        "query_service.py",
        "query_service_registry.py",
        "query_session_service.py",
        "query_suggestion_service.py",
        "correction_repository_service.py",
        "report_export_service.py",
        "result_service.py",
        "result_quality_service.py",
        "routing_calibration_provider.py",
        "role_scope_service.py",
        "runtime_clarification_service.py",
        "runtime_execution_service.py",
        "scheduler_service.py",
        "security_baseline_service.py",
        "semantic_bootstrap_service.py",
        "semantic_evidence_service.py",
        "semantic_service.py",
        "semantic_suggestion_service.py",
        "session_briefing_service.py",
        "session_diagnostics_service.py",
        "session_lifecycle_service.py",
        "session_projection_service.py",
        "session_repair_attempt_service.py",
        "session_result_dataset_service.py",
        "session_state_history_service.py",
        "sql_ir.py",
        "sql_ir_compiler.py",
        "sql_ir_preview_service.py",
        "sql_builder_utils.py",
        "sql_generator_service.py",
        "sql_repair_service.py",
        "sql_repair_taxonomy_service.py",
        "system_runtime_metrics_service.py",
        "task_center_metrics_service.py",
        "training_artifact_store.py",
        "understanding_service.py",
        "understanding_arbitration_contract_service.py",
        "understanding_arbitration_specs.py",
        "understanding_clarification_policy.py",
        "understanding_condition_arbitration_service.py",
        "understanding_contracts.py",
        "understanding_decision_service.py",
        "understanding_evidence_resolver.py",
        "understanding_feedback_adapter.py",
        "understanding_normalizer.py",
        "understanding_scalar_arbitration_service.py",
        "understanding_semantic_arbitration_service.py",
        "understanding_semantic_signal_resolver.py",
        "understanding_slot_candidate_service.py",
        "understanding_time_resolver.py",
        "visualization_preference_service.py",
        "visualization_recommendation_service.py",
    }
    for filename in sorted(retired_facades):
        if (services_root / filename).exists():
            violations.append(
                f"{(services_root / filename).relative_to(ROOT).as_posix()}: retired service facade must not be recreated"
            )
    for path in sorted(services_root.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "import *" not in text:
            continue
        nonempty = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        if len(nonempty) != 1 or not nonempty[0].startswith("from app."):
            violations.append(
                f"{path.relative_to(ROOT).as_posix()}: retired service facades may only re-export moved modules"
            )
    return violations


def _service_facade_current_naming_violations() -> list[str]:
    guarded_paths = (
        ROOT / "tools" / "ci" / "repository_structure_backend.py",
        ROOT / "tools" / "ci" / "check_repository_structure.py",
    )
    retired_terms = (
        "compatibility " + "facades",
        "Service " + "compatibility " + "facades",
        "migration " + "adapter",
        "migration " + "adapters",
        "registered " + "migration " + "adapter",
        "APPLICATION_SERVICE_IMPORT_" + "ALLOWLIST",
        "API_SERVICE_IMPORT_" + "ALLOWLIST",
        "unreviewed API -> " + "app.services",
        "unreviewed " + "app.services",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for term in retired_terms:
                if term in line:
                    violations.append(
                        f"{relative}:{line_number}: retired app.services boundaries must use current owner naming"
                    )
    return violations


def _service_inventory_violations() -> list[str]:
    services_root = ROOT / "apps" / "api" / "app" / "services"
    if not services_root.exists():
        return []
    return [
        "apps/api/app/services: app.services has retired; runtime owners must live under "
        "app.application, app.domain, app.infrastructure, app.security, or app.query_runtime"
    ]


def _query_service_facade_boundary_violations() -> list[str]:
    service_path = ROOT / "apps" / "api" / "app" / "application" / "query" / "service.py"
    if not service_path.exists():
        return []

    retired_facade_methods = {
        "def __getattr__": "QueryService must expose support services explicitly",
        "def _serialize(": "session serialization belongs in SessionProjectionService",
        "def _build_timing_summary(": "session timing belongs in SessionDiagnosticsService",
        "def _build_session_diagnostics(": "session diagnostics belong in SessionDiagnosticsService",
        "def load_repair_attempt_map(": "repair attempt loading belongs in SessionRepairAttemptService",
        "def load_state_history_map(": "state history loading belongs in SessionStateHistoryService",
        "def load_session_event_map(": "audit event loading belongs in AuditService",
        "def build_timing_summary_from_values(": (
            "runtime timing summaries belong in SessionDiagnosticsService"
        ),
        "def build_approval_diagnostics_from_sql_draft_payload(": (
            "approval diagnostics belong in SessionDiagnosticsService"
        ),
        "def list_correction_repository_entries(": (
            "correction repository reads belong in CorrectionRepositoryService"
        ),
    }
    violations: list[str] = []
    for line_number, line in enumerate(service_path.read_text(encoding="utf-8").splitlines(), 1):
        for snippet, reason in retired_facade_methods.items():
            if snippet in line:
                violations.append(
                    f"{service_path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                )
    return violations


def _api_route_facade_alias_violations() -> list[str]:
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    if not routes_root.exists():
        return []

    forbidden_snippets = {
        "service = query_service_registry.query_service": (
            "route modules must expose use-case entry points, not the QueryService facade"
        ),
    }
    violations: list[str] = []
    for path in sorted(routes_root.glob("*.py")):
        if path.name == "__init__.py":
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    return violations


def _api_route_archive_packaging_violations() -> list[str]:
    routes_root = ROOT / "apps" / "api" / "app" / "api" / "routes"
    if not routes_root.exists():
        return []

    forbidden_snippets = {
        "import io": "archive byte assembly belongs in application operations",
        "import zipfile": "archive ZIP assembly belongs in application operations",
        "from zipfile import": "archive ZIP assembly belongs in application operations",
        "io.BytesIO": "archive byte assembly belongs in application operations",
        "zipfile.": "archive ZIP assembly belongs in application operations",
        ".writestr(": "archive file entry assembly belongs in application operations",
    }
    violations: list[str] = []
    for path in sorted(routes_root.glob("*.py")):
        if path.name == "__init__.py":
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for snippet, reason in forbidden_snippets.items():
                if snippet in line:
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                    )
    return violations


def _runtime_feedback_route_boundary_violations() -> list[str]:
    route_path = ROOT / "apps" / "api" / "app" / "api" / "routes" / "runtime_feedback.py"
    if not route_path.exists():
        return []

    required_snippet = "from app.application.runtime_feedback import RuntimeFeedbackService"
    source = route_path.read_text(encoding="utf-8")
    violations: list[str] = []
    if required_snippet not in source:
        violations.append(
            "apps/api/app/api/routes/runtime_feedback.py: runtime feedback route must "
            "delegate to app.application.runtime_feedback.RuntimeFeedbackService"
        )

    forbidden_snippets = {
        "from evaluation.": "offline feedback builders belong in application.runtime_feedback",
        "from modeling.": "training-pack builders belong in application.runtime_feedback",
        "from app.application.audit.service import AuditService": (
            "refresh audit belongs in application.runtime_feedback"
        ),
        "from app.application.operations.": (
            "operational export dependencies belong in application.runtime_feedback"
        ),
        "from app.core.project_paths import resolve_project_root": (
            "artifact path resolution belongs in application.runtime_feedback"
        ),
        "RUNTIME_FEEDBACK_ARTIFACTS": (
            "runtime-feedback artifact registry belongs in application.runtime_feedback"
        ),
        "def _artifact_path": "artifact path resolution belongs in application.runtime_feedback",
        "def _build_dashboard_payload": (
            "runtime-feedback dashboard payloads belong in application.runtime_feedback"
        ),
        "def _build_training_pack_payload": (
            "runtime-feedback training-pack payloads belong in application.runtime_feedback"
        ),
        "def _build_briefing": (
            "runtime-feedback briefing assembly belongs in application.runtime_feedback"
        ),
        "def _build_handoff": (
            "runtime-feedback handoff assembly belongs in application.runtime_feedback"
        ),
    }
    for line_number, line in enumerate(source.splitlines(), 1):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(f"{route_path.relative_to(ROOT).as_posix()}:{line_number}: {reason}")
    return violations


def _system_runtime_route_boundary_violations() -> list[str]:
    route_path = ROOT / "apps" / "api" / "app" / "api" / "routes" / "system_runtime.py"
    if not route_path.exists():
        return []

    required_snippet = "from app.application.system_runtime import SystemRuntimeService"
    source = route_path.read_text(encoding="utf-8")
    violations: list[str] = []
    if required_snippet not in source:
        violations.append(
            "apps/api/app/api/routes/system_runtime.py: system runtime route must "
            "delegate to app.application.system_runtime.SystemRuntimeService"
        )

    forbidden_snippets = {
        "from pathlib import Path": (
            "system-runtime artifact paths belong in application.system_runtime"
        ),
        "from app.application.monitoring.scheduler import scheduler_service": (
            "system-runtime metrics dependencies belong in application.system_runtime"
        ),
        "from app.application.operations.": (
            "operational export dependencies belong in application.system_runtime"
        ),
        "from app.application.query_service_registry import query_service_registry": (
            "system-runtime use-case wiring belongs in application.system_runtime"
        ),
        "from app.application.system_runtime.approval_queue_review import": (
            "system-runtime metrics dependencies belong in application.system_runtime"
        ),
        "from app.application.system_runtime.metrics_service import": (
            "system-runtime metrics wiring belongs in application.system_runtime"
        ),
        "from app.core.config import get_settings": (
            "system-runtime service settings belong in application.system_runtime"
        ),
        "from app.core.project_paths import resolve_project_root": (
            "system-runtime artifact paths belong in application.system_runtime"
        ),
        "from app.infrastructure.": (
            "infrastructure wiring for system-runtime belongs in application.system_runtime"
        ),
        "SYSTEM_RUNTIME_ARTIFACTS": (
            "system-runtime artifact registry belongs in application.system_runtime"
        ),
        "def _artifact_path": "artifact path resolution belongs in application.system_runtime",
        "system_runtime_metrics_service": (
            "route modules must call SystemRuntimeService, not metrics service internals"
        ),
        "correction_repository_service": (
            "correction repository reads must flow through SystemRuntimeService"
        ),
        "training_artifact_store": (
            "artifact reads belong in application.system_runtime"
        ),
        "operational_export_service": (
            "markdown and manifest rendering belongs in application.system_runtime"
        ),
        "operational_archive_package_builder": (
            "archive packaging belongs in application.system_runtime"
        ),
    }
    for line_number, line in enumerate(source.splitlines(), 1):
        for snippet, reason in forbidden_snippets.items():
            if snippet in line:
                violations.append(
                    f"{route_path.relative_to(ROOT).as_posix()}:{line_number}: {reason}"
                )
    return violations


def _offline_api_route_import_violations() -> list[str]:
    route_specs = {
        ROOT / "apps" / "api" / "app" / "api" / "routes" / "training_ops.py": {
            "required": "TrainingOpsService",
            "required_reason": "training-ops route must delegate to TrainingOpsService",
            "forbidden": {
                "from evaluation.": "offline training workflows belong in application.training_ops",
                "from modeling.": "modeling artifacts belong behind application services",
                "from app.application.audit.service import AuditService": (
                    "training-ops refresh audit belongs in application.training_ops"
                ),
                "from app.application.operations.": (
                    "training-ops operational dependencies belong in application.training_ops"
                ),
                "TrainingOpsBuilderDependencies": (
                    "training-ops builder wiring belongs in application.training_ops"
                ),
                "TRAINING_OPS_PATHS": "training-ops artifact paths belong in application.training_ops",
                "REPORT_PATHS": "training-ops report registry belongs in application.training_ops",
                "persist_training_ops_refresh": (
                    "training-ops refresh persistence belongs in application.training_ops"
                ),
                "refresh_training_ops_assets": (
                    "offline training refresh belongs in application.training_ops"
                ),
            },
        },
        ROOT / "apps" / "api" / "app" / "api" / "routes" / "delivery_center.py": {
            "required": "DeliveryCenterService",
            "required_reason": "delivery-center route must delegate to DeliveryCenterService",
            "forbidden": {
                "from evaluation.": "offline delivery refresh belongs in application.delivery_center",
                "from modeling.": "modeling artifacts belong behind application services",
                "from app.application.audit.service import AuditService": (
                    "delivery-center refresh audit belongs in application.delivery_center"
                ),
                "from app.application.operations.": (
                    "delivery-center operational dependencies belong in application.delivery_center"
                ),
                "DeliveryCenterBuilderDependencies": (
                    "delivery-center builder wiring belongs in application.delivery_center"
                ),
                "DELIVERY_CENTER_PATHS": (
                    "delivery-center artifact paths belong in application.delivery_center"
                ),
                "refresh_runtime_feedback_assets": (
                    "offline feedback refresh belongs in application.delivery_center"
                ),
                "resolve_git_revision": (
                    "delivery-center report metadata wiring belongs in application.delivery_center"
                ),
                "get_cached_delivery_summary": (
                    "delivery-center summary caching belongs in application.delivery_center"
                ),
                "summary_cache": "delivery-center cache belongs in application.delivery_center",
            },
        },
    }
    guarded_roots = (
        ROOT / "evaluation",
        ROOT / "modeling",
    )
    violations: list[str] = []
    for path, spec in route_specs.items():
        if not path.exists():
            continue
        source = path.read_text(encoding="utf-8")
        if spec["required"] not in source:
            violations.append(f"{path.relative_to(ROOT).as_posix()}: {spec['required_reason']}")
        for line_number, line in enumerate(source.splitlines(), 1):
            for snippet, reason in spec["forbidden"].items():
                if snippet in line:
                    violations.append(f"{path.relative_to(ROOT).as_posix()}:{line_number}: {reason}")

    for root in guarded_roots:
        if not root.exists():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                stripped = line.strip()
                if stripped.startswith("from app.api.routes") or stripped.startswith(
                    "import app.api.routes"
                ):
                    violations.append(
                        f"{path.relative_to(ROOT).as_posix()}:{line_number}: "
                        "offline evaluation/modeling code must depend on application services, "
                        "not HTTP route modules"
                    )
    return violations


def _application_offline_artifact_boundary_violations() -> list[str]:
    """Keep application artifact contracts independent from offline implementation packages."""

    violations: list[str] = []
    application_root = ROOT / "apps" / "api" / "app" / "application"
    if application_root.exists():
        for path in sorted(application_root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            for violation in _runtime_forbidden_imports(path, ("evaluation", "modeling")):
                violations.append(
                    f"{violation} application modules must use application contracts "
                    "or infrastructure adapters for offline packages"
                )
    return violations


def _llm_settings_alias_naming_violations() -> list[str]:
    """Keep LLM provider env aliases described as current aliases, not legacy APIs."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "core" / "config.py",
        ROOT / "apps" / "api" / "app" / "application" / "llm" / "runtime_config.py",
        ROOT / "apps" / "api" / "app" / "infrastructure" / "llm" / "provider.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "core" / "test_settings_env_simplification.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "infrastructure" / "llm" / "test_llm_service.py",
    )
    retired_patterns = (
        "legacy compatible api",
        "legacy values accepted",
        "legacy-compatible",
        "legacy provider-specific",
        "backward compatibility",
        "旧的 openai",
        "旧的 openai / deepseek / compatible_api",
        "旧配置键",
        "旧环境变量",
        "旧 trace",
        "旧调用方",
        "历史配置",
        "历史 provider",
        "旧的\"每次创建\"路径",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            normalized_line = line.lower()
            if any(pattern in normalized_line for pattern in retired_patterns):
                violations.append(
                    f"{relative}:{line_number}: LLM provider-specific env aliases "
                    "must not be described as legacy compatible API"
                )
    return violations


def _llm_data_policy_current_contract_naming_violations() -> list[str]:
    """Keep LLM data policy labels described as current contracts, not versioned APIs."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "infrastructure" / "llm" / "data_policy.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "api" / "test_access_control_api.py",
        ROOT / "apps" / "web" / "src" / "features" / "access-control" / "AccessControlLLMPolicyCard.tsx",
    )
    retired_terms = (
        "llm_minimal_egress_v1",
        "策略版本",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(term in line for term in retired_terms):
                violations.append(
                    f"{relative}:{line_number}: LLM data policy must use current contract labels"
                )
    return violations


def _error_envelope_contract_naming_violations() -> list[str]:
    """Keep the API error envelope described as the current contract."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "main.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "core" / "test_app_error_envelope.py",
    )
    retired_terms = (
        "向后兼容",
        "backward compatibility",
        "FastAPI 默认风格",
        "FastAPI 默认行为",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "detail" not in line and "envelope" not in line:
                continue
            if any(term in line for term in retired_terms):
                violations.append(
                    f"{relative}:{line_number}: error envelope detail is a current API "
                    "contract and must not be described as backward compatibility"
                )
    return violations


def _understanding_trace_contract_naming_violations() -> list[str]:
    """Keep understanding trace sidecars described as current canonical contracts."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "domain" / "understanding",
        ROOT / "apps" / "api" / "tests" / "unit" / "domain" / "understanding",
        ROOT / "apps" / "api" / "tests" / "unit" / "evaluation" / "test_slot_level_evaluator.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "evaluation" / "test_evaluation_runner.py",
        ROOT / "evaluation" / "metrics" / "slot_level.py",
    )
    retired_terms = (
        "legacy_final_value",
        "legacy_slot_decisions",
        "legacy_by_slot",
        "build_clarification_reason_trace_legacy",
        "test_legacy_reason_trace_preserves_slot_metadata",
        "legacy trace",
        "legacy slot",
        "旧 slot list",
        "legacy-compatible",
        "native-vs-legacy",
        "旧 reason trace",
    )
    violations: list[str] = []
    for guarded_path in guarded_paths:
        if guarded_path.is_dir():
            paths = sorted(guarded_path.rglob("*.py"))
        elif guarded_path.exists():
            paths = [guarded_path]
        else:
            paths = []
        for path in paths:
            relative = path.relative_to(ROOT).as_posix()
            for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                normalized_line = line.lower()
                if any(term in normalized_line for term in retired_terms):
                    violations.append(
                        f"{relative}:{line_number}: understanding trace sidecars must use "
                        "current canonical naming, not legacy terminology"
                    )
    return violations


def _backend_current_support_policy_naming_violations() -> list[str]:
    """Keep current backend support policies from being described as compatibility layers."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "core" / "config.py",
        ROOT / "apps" / "api" / "app" / "core" / "logging_config.py",
        ROOT / "apps" / "api" / "app" / "core" / "database.py",
        ROOT / "apps" / "api" / "app" / "utils" / "time_parser.py",
        ROOT / "apps" / "api" / "app" / "infrastructure" / "llm" / "local.py",
        ROOT / "apps" / "api" / "app" / "infrastructure" / "llm" / "provider.py",
        ROOT / "apps" / "api" / "app" / "infrastructure" / "llm" / "routing.py",
        ROOT / "apps" / "api" / "app" / "application" / "monitoring" / "service.py",
        ROOT / "apps" / "api" / "migrations" / "versions" / "0002_add_audit_log_request_id.py",
        ROOT / "apps" / "api" / "scripts" / "run_llm_api_suite_parallel.py",
    )
    retired_terms = {
        "兼容 JSON 数组": "comma-separated list parsing is a current settings input policy",
        "兼容现有 logger.info": "request context logging is a current stdlib logger policy",
        "原有行为": "database engine settings should be described as the current policy",
        "依旧": "database engine settings should be described as the current policy",
        "L3 封版优化": "LLM timeout settings are current stage policies, not release notes",
        "封版优化": "LLM timeout settings are current stage policies, not release notes",
        "某次远程 LLM": "LLM timeout settings must describe the current timeout policy",
        "已经 SME": "LLM timeout settings must not depend on past scorecard wording",
        "原来 min": "local LLM probes must describe the current timeout policy",
        "实测": "local LLM probes must describe the current timeout policy",
        "兼容已归一 provider 字符串": "normalized provider routing is a current LLM routing policy",
        "临时回退到本地模型": "LLM local fallback is the current degradation policy",
        "以兼容中文语义层": "monitoring SQL identifier validation currently supports Unicode identifiers",
        "兼容内部调度路径": "monitoring service actor=None is the current scheduler entrypoint policy",
        "对英文/中文场景兼容": "time parser half-year formats are current supported syntax",
        "兼容 SQLite 与 Postgres / MySQL": "audit migration batch mode adapts supported databases",
        "清理旧的 report / log 文件": "parallel LLM suite cleanup targets the current shard outputs",
    }
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for term, reason in retired_terms.items():
                if term in line:
                    violations.append(f"{relative}:{line_number}: {reason}")
    return violations


def _system_schema_current_contract_naming_violations() -> list[str]:
    """Keep system schema integrity described as the current runtime contract."""

    guarded_paths = (
        ROOT / "apps" / "api" / "app" / "core" / "system_schema.py",
        ROOT / "apps" / "api" / "app" / "main.py",
        ROOT / "apps" / "api" / "app" / "models" / "db.py",
        ROOT / "apps" / "api" / "scripts" / "ensure_system_schema.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "core" / "test_system_schema.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "core" / "test_observability.py",
        ROOT / "apps" / "api" / "tests" / "unit" / "infrastructure" / "migrations" / (
            "test_alembic_incremental_migration.py"
        ),
    )
    api_test_root = ROOT / "apps" / "api" / "tests" / "unit" / "api"
    if api_test_root.exists():
        guarded_paths = (*guarded_paths, *sorted(api_test_root.glob("test_*.py")))
    retired_terms = (
        "ensure_system_schema_compatibility",
        "COMPATIBILITY_TABLES",
        "COMPATIBILITY_COLUMNS",
        "schema 兼容",
        "兼容逻辑",
        "兼容补丁",
        "兼容表",
        "兼容列",
        "旧 schema",
    )
    violations: list[str] = []
    for path in guarded_paths:
        if not path.exists():
            continue
        relative = path.relative_to(ROOT).as_posix()
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if any(term in line for term in retired_terms):
                violations.append(
                    f"{relative}:{line_number}: system schema integrity is a current "
                    "runtime contract, not a compatibility patch"
                )
    return violations
