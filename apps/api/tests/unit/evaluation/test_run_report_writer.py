"""评测运行报告写入测试，覆盖正式报告生成时清理过期 partial 快照。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.reporting.run_report_writer import EvaluationRunReportWriter


def test_write_report_removes_stale_partial_snapshot(tmp_path: Path) -> None:
    writer = EvaluationRunReportWriter()
    output_path = tmp_path / "demo-eval-latest.json"

    writer.write_partial_snapshot(
        output_path,
        cases=[{"id": "case_1", "completed": True}],
        dataset_path=tmp_path / "dataset.json",
        mode="full",
        dataset_meta={"suite": "demo"},
    )
    partial_path = output_path.with_suffix(".partial.json")

    assert partial_path.exists()

    writer.write_report(output_path, {"case_count": 1, "cases": []})

    assert output_path.exists()
    assert json.loads(output_path.read_text(encoding="utf-8"))["case_count"] == 1
    assert not partial_path.exists()
