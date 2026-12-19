from __future__ import annotations

import argparse
import csv
import sqlite3
from pathlib import Path
from time import sleep

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SCHEMA = ROOT / "datasets" / "demo_enterprise" / "schema" / "demo_enterprise_analytics.sql"
DEFAULT_SEED_DIR = ROOT / "runtime" / "demo_enterprise" / "generated" / "csv"
DEFAULT_OUTPUT_DB = (
    ROOT / "runtime" / "demo_enterprise" / "generated" / "demo_enterprise_analytics.sqlite"
)


def load_schema(connection: sqlite3.Connection, schema_path: Path) -> None:
    sql = schema_path.read_text(encoding="utf-8")
    connection.executescript(sql)


def import_csv(connection: sqlite3.Connection, csv_dir: Path) -> dict[str, int]:
    table_counts: dict[str, int] = {}
    for csv_path in sorted(csv_dir.glob("*.csv")):
        table_name = csv_path.stem
        with csv_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = list(reader)
        if not rows:
            table_counts[table_name] = 0
            continue
        columns = list(rows[0].keys())
        placeholders = ", ".join(["?"] * len(columns))
        quoted_columns = ", ".join(columns)
        insert_sql = f"INSERT INTO {table_name} ({quoted_columns}) VALUES ({placeholders})"
        payload = [tuple(row[column] for column in columns) for row in rows]
        connection.executemany(insert_sql, payload)
        table_counts[table_name] = len(payload)
    connection.commit()
    return table_counts


def build_sqlite_database(
    *,
    schema_path: Path = DEFAULT_SCHEMA,
    csv_dir: Path = DEFAULT_SEED_DIR,
    output_db: Path = DEFAULT_OUTPUT_DB,
    force: bool = False,
) -> dict[str, object]:
    output_db.parent.mkdir(parents=True, exist_ok=True)

    if output_db.exists():
        if not force:
            raise FileExistsError(f"输出数据库已存在：{output_db}")
        last_error: PermissionError | None = None
        for _ in range(5):
            try:
                output_db.unlink()
                last_error = None
                break
            except PermissionError as exc:
                last_error = exc
                sleep(0.4)
        if last_error is not None:
            raise last_error

    connection = sqlite3.connect(output_db)
    try:
        load_schema(connection, schema_path)
        table_counts = import_csv(connection, csv_dir)
    finally:
        connection.close()

    return {
        "schema": str(schema_path),
        "csv_dir": str(csv_dir),
        "output_db": str(output_db),
        "table_counts": table_counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build demo_enterprise_analytics SQLite DB from generated CSV seed data.")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    parser.add_argument("--csv-dir", default=str(DEFAULT_SEED_DIR))
    parser.add_argument("--output-db", default=str(DEFAULT_OUTPUT_DB))
    parser.add_argument("--force", action="store_true", help="Overwrite existing sqlite database.")
    args = parser.parse_args()

    try:
        payload = build_sqlite_database(
            schema_path=Path(args.schema),
            csv_dir=Path(args.csv_dir),
            output_db=Path(args.output_db),
            force=args.force,
        )
    except FileExistsError as exc:
        raise SystemExit(f"{exc}。如需覆盖请加 --force。") from exc

    print(
        payload
    )


if __name__ == "__main__":
    main()
