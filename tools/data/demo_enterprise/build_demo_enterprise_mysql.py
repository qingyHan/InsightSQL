from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCHEMA = ROOT / "datasets" / "demo_enterprise" / "schema" / "demo_enterprise_analytics.sql"
DEFAULT_SEED_DIR = ROOT / "runtime" / "demo_enterprise" / "generated" / "csv"


def _split_sql_statements(raw_sql: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for line in raw_sql.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        current.append(line)
        if stripped.endswith(";"):
            statement = "\n".join(current).strip().rstrip(";").strip()
            if statement:
                statements.append(statement)
            current = []
    tail = "\n".join(current).strip().rstrip(";").strip()
    if tail:
        statements.append(tail)
    return statements


def _normalize_statement_for_mysql(statement: str) -> str:
    normalized = statement
    if normalized.upper().startswith("CREATE VIEW IF NOT EXISTS "):
        normalized = normalized.replace("CREATE VIEW IF NOT EXISTS", "CREATE OR REPLACE VIEW", 1)
    return normalized


def _root_engine(*, host: str, port: int, root_user: str, root_password: str) -> Engine:
    # 用户名/密码中若包含 @ : / 等保留字符，必须按 URL 规则转义，否则会被解析器切成别的字段。
    quoted_user = quote_plus(root_user)
    quoted_password = quote_plus(root_password)
    return create_engine(
        f"mysql+pymysql://{quoted_user}:{quoted_password}@{host}:{port}/mysql?charset=utf8mb4",
        future=True,
    )


def _database_engine(*, host: str, port: int, database_name: str, user: str, password: str) -> Engine:
    quoted_user = quote_plus(user)
    quoted_password = quote_plus(password)
    return create_engine(
        f"mysql+pymysql://{quoted_user}:{quoted_password}@{host}:{port}/{database_name}?charset=utf8mb4",
        future=True,
    )


def _prepare_database(
    *,
    host: str,
    port: int,
    root_user: str,
    root_password: str,
    database_name: str,
    readonly_user: str,
    readonly_password: str,
    force: bool,
) -> None:
    engine = _root_engine(host=host, port=port, root_user=root_user, root_password=root_password)
    with engine.begin() as connection:
        if force:
            connection.execute(text(f"DROP DATABASE IF EXISTS `{database_name}`"))
        connection.execute(text(f"CREATE DATABASE IF NOT EXISTS `{database_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"))
        safe_user = readonly_user.replace("`", "")
        safe_password = readonly_password.replace("'", "''")
        connection.execute(text(f"CREATE USER IF NOT EXISTS '{safe_user}'@'%' IDENTIFIED BY '{safe_password}'"))
        connection.execute(text(f"GRANT SELECT, SHOW VIEW ON `{database_name}`.* TO '{safe_user}'@'%'"))
        connection.execute(text("FLUSH PRIVILEGES"))


def _load_schema(engine: Engine, schema_path: Path) -> int:
    statements = _split_sql_statements(schema_path.read_text(encoding="utf-8"))
    with engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for statement in statements:
            connection.execute(text(_normalize_statement_for_mysql(statement)))
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    return len(statements)


def _clear_existing_objects(engine: Engine) -> None:
    inspector = inspect(engine)
    tables = inspector.get_table_names()
    views = []
    try:
        views = inspector.get_view_names()
    except NotImplementedError:
        views = []

    with engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for view_name in views:
            connection.execute(text(f"DROP VIEW IF EXISTS `{view_name}`"))
        for table_name in tables:
            connection.execute(text(f"DROP TABLE IF EXISTS `{table_name}`"))
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


def _normalize_cell(value: Any) -> Any:
    if value == "":
        return None
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered == "true":
            return 1
        if lowered == "false":
            return 0
    return value


def _import_csv(engine: Engine, csv_dir: Path) -> dict[str, int]:
    table_counts: dict[str, int] = {}
    with engine.begin() as connection:
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for csv_path in sorted(csv_dir.glob("*.csv")):
            table_name = csv_path.stem
            with csv_path.open("r", encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                rows = list(reader)
            if not rows:
                table_counts[table_name] = 0
                continue
            columns = list(rows[0].keys())
            placeholders = ", ".join(f":{column}" for column in columns)
            quoted_columns = ", ".join(f"`{column}`" for column in columns)
            insert_sql = text(f"INSERT INTO `{table_name}` ({quoted_columns}) VALUES ({placeholders})")
            normalized_rows: list[dict[str, Any]] = []
            for row in rows:
                normalized_rows.append({column: _normalize_cell(value) for column, value in row.items()})
            connection.execute(insert_sql, normalized_rows)
            table_counts[table_name] = len(normalized_rows)
        connection.execute(text("SET FOREIGN_KEY_CHECKS = 1"))
    return table_counts


def build_mysql_database(
    *,
    schema_path: Path = DEFAULT_SCHEMA,
    csv_dir: Path = DEFAULT_SEED_DIR,
    host: str = "127.0.0.1",
    port: int = 3307,
    root_user: str = "root",
    root_password: str = "root_password",
    database_name: str = "demo_enterprise_analytics",
    readonly_user: str = "readonly_user",
    readonly_password: str = "readonly_password",
    force: bool = False,
) -> dict[str, object]:
    _prepare_database(
        host=host,
        port=port,
        root_user=root_user,
        root_password=root_password,
        database_name=database_name,
        readonly_user=readonly_user,
        readonly_password=readonly_password,
        force=force,
    )
    engine = _database_engine(
        host=host,
        port=port,
        database_name=database_name,
        user=root_user,
        password=root_password,
    )
    _clear_existing_objects(engine)
    statement_count = _load_schema(engine, schema_path)
    table_counts = _import_csv(engine, csv_dir)
    return {
        "schema": str(schema_path),
        "csv_dir": str(csv_dir),
        "host": host,
        "port": port,
        "database_name": database_name,
        "readonly_user": readonly_user,
        "statement_count": statement_count,
        "table_counts": table_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build demo_enterprise_analytics MySQL DB from generated CSV seed data.")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    parser.add_argument("--csv-dir", default=str(DEFAULT_SEED_DIR))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--root-user", default="root")
    parser.add_argument("--root-password", default="root_password")
    parser.add_argument("--database-name", default="demo_enterprise_analytics")
    parser.add_argument("--readonly-user", default="readonly_user")
    parser.add_argument("--readonly-password", default="readonly_password")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    payload = build_mysql_database(
        schema_path=Path(args.schema),
        csv_dir=Path(args.csv_dir),
        host=args.host,
        port=args.port,
        root_user=args.root_user,
        root_password=args.root_password,
        database_name=args.database_name,
        readonly_user=args.readonly_user,
        readonly_password=args.readonly_password,
        force=args.force,
    )
    print(payload)


if __name__ == "__main__":
    main()
