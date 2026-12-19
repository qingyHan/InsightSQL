from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.db import DatasourceModel
from evaluation.datasets.enterprise_demo_environment import (
    ensure_demo_enterprise_sqlite,
    load_demo_enterprise_semantic_config,
)
from evaluation.training.training_export import TrainingDatasetExporter


def _build_enterprise_repair_datasource(runtime_dir: Path) -> DatasourceModel:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=False)
    return DatasourceModel(
        name="demo-enterprise-training-export",
        db_type="sqlite",
        database_name=str(sqlite_path),
        options_json={"bootstrap": "demo_enterprise"},
    )


def export_demo_enterprise_training(
    *,
    dataset_path: Path,
    output_dir: Path,
) -> dict[str, object]:
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=False)
    datasource = DatasourceModel(
        name="demo-enterprise-analytics",
        db_type="sqlite",
        database_name=str(sqlite_path),
        options_json={"bootstrap": "demo_enterprise"},
    )
    schema_snapshot = ExternalDatabaseService().inspect_schema(datasource)
    semantic_config = load_demo_enterprise_semantic_config()
    exporter = TrainingDatasetExporter(
        schema_snapshot=schema_snapshot,
        base_semantic_config=semantic_config,
        repair_datasource_factory=_build_enterprise_repair_datasource,
    )
    manifest = exporter.export(dataset_path, output_dir=output_dir)
    manifest["schema_source"] = str(sqlite_path)
    manifest["semantic_source"] = "configs/semantic/demo-enterprise-analytics.json"
    manifest["dataset_family"] = "demo_enterprise_analytics"
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export NL->IR / IR->SQL / repair training data from demo_enterprise suite."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_suite.json"
        ),
        help="Path to demo enterprise evaluation dataset JSON.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(
            Path(__file__).resolve().parents[2] / "modeling" / "exports" / "demo_enterprise"
        ),
        help="Directory for exported JSONL files.",
    )
    args = parser.parse_args()

    manifest = export_demo_enterprise_training(
        dataset_path=Path(args.dataset),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
