"""训练 bundle 校验测试。

覆盖 clean splits 报告和嵌套 combined bundle path 支持。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.prepare_nl_ir_training import NLIRTrainingBundlePreparer
from evaluation.training.training_export import TrainingDatasetExporter
from evaluation.training.validate_training_bundle import TrainingBundleValidator


def test_validate_training_bundle_reports_clean_splits(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    export_dir = tmp_path / "exports"
    TrainingDatasetExporter().export(dataset_path, output_dir=export_dir)

    split_root = tmp_path / "splits"
    config_output_dir = tmp_path / "generated-configs"
    NLIRTrainingBundlePreparer().prepare(
        export_dir=export_dir,
        split_root=split_root,
        config_output_dir=config_output_dir,
    )

    report_path = tmp_path / "validation-report.json"
    bundle_manifest_path = config_output_dir / "bundle_manifest.json"
    report = TrainingBundleValidator().validate(bundle_manifest_path, output_path=report_path)

    assert report["valid"] is True
    assert report["variants"]["chat"]["duplicate_id_count"] == 0
    assert report["variants"]["instruction"]["missing_required_payload_count"] == 0
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["valid"] is True


def test_validate_training_bundle_supports_nested_combined_bundle_paths(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    export_dir = tmp_path / "modeling" / "exports" / "combined"
    TrainingDatasetExporter().export(dataset_path, output_dir=export_dir)

    split_root = tmp_path / "modeling" / "splits" / "combined"
    config_output_dir = tmp_path / "modeling" / "configs" / "generated" / "combined"
    preparer = NLIRTrainingBundlePreparer()
    preparer.prepare(
        export_dir=export_dir,
        split_root=split_root,
        config_output_dir=config_output_dir,
    )

    bundle_manifest_path = config_output_dir / "bundle_manifest.json"
    payload = json.loads(bundle_manifest_path.read_text(encoding="utf-8"))
    for variant_payload in payload["variants"].values():
        split_manifest = variant_payload["split_manifest"]
        for key, raw_path in list(split_manifest["files"].items()):
            raw_parts = Path(raw_path)
            split_manifest["files"][key] = str(
                Path("modeling")
                / "splits"
                / raw_parts.parent.parent.name
                / raw_parts.parent.name
                / raw_parts.name
            )
    bundle_manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    validator = TrainingBundleValidator()
    report = validator.validate(bundle_manifest_path)
    assert report["valid"] is True
