from __future__ import annotations

# ruff: noqa: E402,I001

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.data.demo_enterprise.build_demo_enterprise_sqlite import build_sqlite_database  # noqa: E402

DEFAULT_SCHEMA = ROOT / "datasets" / "demo_enterprise" / "schema" / "demo_enterprise_raw.sql"
DEFAULT_SEED_DIR = ROOT / "runtime" / "demo_enterprise" / "generated" / "raw" / "csv"
DEFAULT_OUTPUT_DB = ROOT / "runtime" / "demo_enterprise" / "generated" / "demo_enterprise_raw.sqlite"


def build_raw_sqlite_database(
    *,
    schema_path: Path = DEFAULT_SCHEMA,
    csv_dir: Path = DEFAULT_SEED_DIR,
    output_db: Path = DEFAULT_OUTPUT_DB,
    force: bool = False,
) -> dict[str, object]:
    return build_sqlite_database(
        schema_path=schema_path,
        csv_dir=csv_dir,
        output_db=output_db,
        force=force,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Build demo_enterprise_raw SQLite DB from generated CSV seed data.")
    parser.add_argument("--schema", default=str(DEFAULT_SCHEMA))
    parser.add_argument("--csv-dir", default=str(DEFAULT_SEED_DIR))
    parser.add_argument("--output-db", default=str(DEFAULT_OUTPUT_DB))
    parser.add_argument("--force", action="store_true", help="Overwrite existing sqlite database.")
    args = parser.parse_args()

    try:
        payload = build_raw_sqlite_database(
            schema_path=Path(args.schema),
            csv_dir=Path(args.csv_dir),
            output_db=Path(args.output_db),
            force=args.force,
        )
    except FileExistsError as exc:
        raise SystemExit(f"{exc}。如需覆盖请加 --force。") from exc

    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
