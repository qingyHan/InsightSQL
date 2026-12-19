from __future__ import annotations

import re
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.models import (  # noqa: E402
    schemas as backend_schemas,  # noqa: E402 - script bootstrap requires sys.path injection before project imports
)

REQUIRED_MODELS = {
    "StructuredQueryRequest": backend_schemas.StructuredQueryRequest,
    "QueryPlan": backend_schemas.QueryPlan,
    "RuntimeBinding": backend_schemas.RuntimeBinding,
    "SqlDraftStep": backend_schemas.SqlDraftStep,
    "ExecutionResult": backend_schemas.ExecutionResult,
    "ChartSpec": backend_schemas.ChartSpec,
    "InsightReport": backend_schemas.InsightReport,
    "QuerySession": backend_schemas.QuerySessionRead,
    "SemanticConfig": backend_schemas.SemanticConfig,
    "DatasourceProfile": backend_schemas.DatasourceProfileRead,
    "SemanticSuggestion": backend_schemas.SemanticSuggestionRead,
}


def parse_typescript_interfaces(path: Path) -> dict[str, set[str]]:
    text = path.read_text(encoding="utf-8")
    interfaces: dict[str, set[str]] = {}
    pattern = re.compile(r"export interface (\w+)\s*\{", flags=re.MULTILINE)
    for match in pattern.finditer(text):
        name = match.group(1)
        start = match.end()
        depth = 1
        position = start
        while position < len(text) and depth > 0:
            if text[position] == "{":
                depth += 1
            elif text[position] == "}":
                depth -= 1
            position += 1
        body = text[start : position - 1]
        fields = set(
            field_match.group(1)
            for field_match in re.finditer(
                r"^\s*([A-Za-z_][A-Za-z0-9_]*)\??\s*:", body, flags=re.MULTILINE
            )
        )
        interfaces[name] = fields
    return interfaces


def check_schema_sync() -> list[str]:
    repo_root = Path(__file__).resolve().parents[3]
    frontend_types: dict[str, set[str]] = {}
    for relative_path in (
        Path("apps") / "web" / "src" / "types" / "api.ts",
        Path("apps") / "web" / "src" / "types" / "querySession.ts",
    ):
        frontend_types.update(parse_typescript_interfaces(repo_root / relative_path))
    errors: list[str] = []
    for frontend_name, backend_model in REQUIRED_MODELS.items():
        if frontend_name not in frontend_types:
            errors.append(f"前端缺少接口 {frontend_name}")
            continue
        backend_fields = set(backend_model.model_fields.keys())
        frontend_fields = frontend_types[frontend_name]
        missing_fields = sorted(field for field in backend_fields if field not in frontend_fields)
        if missing_fields:
            errors.append(f"{frontend_name} 缺少字段: {', '.join(missing_fields)}")
    return errors


def main() -> None:
    errors = check_schema_sync()
    if errors:
        for error in errors:
            print(error)
        raise SystemExit(1)
    print("apps/web/src/types/api.ts 与 apps/api/app/models/schemas.py 核心接口已同步")


if __name__ == "__main__":
    main()
