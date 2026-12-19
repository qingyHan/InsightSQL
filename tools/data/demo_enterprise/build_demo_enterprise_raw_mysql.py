from __future__ import annotations

# ruff: noqa: E402,I001

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.data.demo_enterprise.build_demo_enterprise_mysql import build_mysql_database  # noqa: E402

DEFAULT_SCHEMA = ROOT / "datasets" / "demo_enterprise" / "schema" / "demo_enterprise_raw.sql"
DEFAULT_SEED_DIR = ROOT / "runtime" / "demo_enterprise" / "generated" / "raw" / "csv"


def build_raw_mysql_database(
    *,
    schema_path: Path = DEFAULT_SCHEMA,
    csv_dir: Path = DEFAULT_SEED_DIR,
    host: str = "127.0.0.1",
    port: int = 3307,
    root_user: str = "root",
    root_password: str = "root_password",
    database_name: str = "demo_enterprise_raw",
    readonly_user: str = "readonly_user",
    readonly_password: str = "readonly_password",
    force: bool = False,
) -> dict[str, object]:
    return build_mysql_database(
        schema_path=schema_path,
        csv_dir=csv_dir,
        host=host,
        port=port,
        root_user=root_user,
        root_password=root_password,
        database_name=database_name,
        readonly_user=readonly_user,
        readonly_password=readonly_password,
        force=force,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build demo_enterprise_raw MySQL DB from generated CSV seed data.")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    parser.add_argument("--csv-dir", default=str(DEFAULT_SEED_DIR))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--root-user", default="root")
    parser.add_argument("--root-password", default="root_password")
    parser.add_argument("--database-name", default="demo_enterprise_raw")
    parser.add_argument("--readonly-user", default="readonly_user")
    parser.add_argument("--readonly-password", default="readonly_password")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    payload = build_raw_mysql_database(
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
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
