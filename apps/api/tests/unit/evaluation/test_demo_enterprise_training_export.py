"""Demo enterprise 训练导出测试。

覆盖多格式训练资产写入和导出清单契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.export_demo_enterprise_training import export_demo_enterprise_training


def test_demo_enterprise_training_export_writes_multiformat_assets(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "demo_enterprise_suite.json"
    output_dir = tmp_path / "demo_enterprise_exports"

    manifest = export_demo_enterprise_training(dataset_path=dataset_path, output_dir=output_dir)

    assert manifest["case_count"] >= 1
    assert manifest["dataset_family"] == "demo_enterprise_analytics"
    assert (output_dir / "nl_ir.jsonl").exists()
    assert (output_dir / "nl_ir_instruction.jsonl").exists()
    assert (output_dir / "nl_ir_chat.jsonl").exists()
    assert (output_dir / "ir_sql.jsonl").exists()
    assert (output_dir / "error_repair.jsonl").exists()

    first_row = json.loads((output_dir / "nl_ir.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert first_row["target_ir"]["ir_version"] == "1.0"
