"""导出 FastAPI 应用的 OpenAPI schema 到 JSON 文件。

用途
----
作为 **后端 schema 到前端 ts 类型的单一同步源**：

1. 后端 `Pydantic schemas` 是事实来源；
2. 该脚本把 `app.openapi()` 序列化到 ``packages/contracts/openapi/openapi.json``（git tracked，
   排序稳定，diff 友好）；
3. 前端用 ``openapi-typescript`` 从该文件生成 ``src/types/api.gen.ts``；
4. CI 对比"重新导出"与"git tracked"两份 JSON，检测到 drift 即 fail。

用法
----
::

    .venv/bin/python -m scripts.export_openapi
    # 或 (CI 校验模式，diff 不一致退出码 != 0)
    .venv/bin/python -m scripts.export_openapi --check

"""

from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
from pathlib import Path
from typing import Any

# 必须在 import app 之前设置避免运行时连真实 PostgreSQL/Redis；导出 schema 不依赖 DB。
os.environ.setdefault(
    "INSIGHTSQL_SYSTEM_DATABASE_URL", "sqlite:///tests/.runtime/openapi-export.db"
)
os.environ.setdefault("INSIGHTSQL_APP_ENV", "test")
os.environ.setdefault("INSIGHTSQL_SCHEDULER_ENABLED", "false")
os.environ.setdefault("INSIGHTSQL_LLM_BACKEND", "heuristic")

DEFAULT_OUTPUT = (
    Path(__file__).resolve().parents[3] / "packages" / "contracts" / "openapi" / "openapi.json"
)


def _build_schema() -> dict[str, Any]:
    """惰性导入 app，避免脚本被 collect 时触发副作用。"""
    from app.main import app  # noqa: PLC0415

    schema = app.openapi()
    if not isinstance(schema, dict):
        raise RuntimeError(f"app.openapi() returned non-dict: {type(schema)!r}")
    return schema


def _serialize(schema: dict[str, Any]) -> str:
    # ensure_ascii=False 让中文 description 可读；sort_keys 让 diff 稳定；
    # indent=2 与 prettier 默认一致便于人类比对。结尾一个换行符，跨平台 diff 友好。
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def export(output_path: Path) -> str:
    payload = _serialize(_build_schema())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(payload, encoding="utf-8")
    return payload


def check(expected_path: Path) -> int:
    """对比 ``expected_path`` 与即时构建结果，返回 exit code。"""
    if not expected_path.exists():
        sys.stderr.write(
            f"ERROR: {expected_path} 不存在；请先运行 `python -m scripts.export_openapi` 提交。\n"
        )
        return 2
    rendered = _serialize(_build_schema())
    tracked = expected_path.read_text(encoding="utf-8")
    if rendered == tracked:
        return 0
    diff = "".join(
        difflib.unified_diff(
            tracked.splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile=str(expected_path) + " (tracked)",
            tofile="(re-exported)",
            n=3,
        )
    )
    sys.stderr.write(
        "ERROR: openapi.json 与代码当前 schema drift。\n"
        "请运行 `python -m scripts.export_openapi` 并提交差异。\n\n"
        f"{diff}\n"
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="导出 / 校验 InsightSQL 后端 OpenAPI schema",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="输出 JSON 路径（默认 packages/contracts/openapi/openapi.json）",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="校验模式：对比磁盘上的 JSON 与即时构建是否一致；不一致返回 1。",
    )
    args = parser.parse_args(argv)

    if args.check:
        return check(args.output)

    payload = export(args.output)
    line_count = payload.count("\n")
    sys.stdout.write(f"wrote {args.output} ({line_count} lines, {len(payload)} bytes)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
