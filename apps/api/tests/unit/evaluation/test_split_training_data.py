"""训练数据 split 测试。

覆盖 train/valid/test 文件生成和 split manifest 契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.split_training_data import TrainingDataSplitter
from evaluation.training.training_export import TrainingDatasetExporter


def test_split_training_data_generates_train_valid_test_files(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    exports_dir = tmp_path / "exports"
    TrainingDatasetExporter().export(dataset_path, output_dir=exports_dir)

    split_dir = tmp_path / "splits"
    manifest = TrainingDataSplitter().split_jsonl(
        exports_dir / "nl_ir.jsonl",
        output_dir=split_dir,
        train_ratio=0.6,
        valid_ratio=0.2,
        seed=7,
    )

    assert manifest["counts"]["total"] > 0
    assert (split_dir / "train.jsonl").exists()
    assert (split_dir / "valid.jsonl").exists()
    assert (split_dir / "test.jsonl").exists()
    train_rows = [json.loads(line) for line in (split_dir / "train.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(train_rows) == manifest["counts"]["train"]
