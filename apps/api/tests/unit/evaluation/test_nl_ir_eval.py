"""NL-IR 评测运行测试。

覆盖导出数据集上的 NL-IR eval 执行和指标输出契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.adapters.nl_ir_eval import NLIREvaluationRunner
from evaluation.training.training_export import TrainingDatasetExporter


def test_nl_ir_eval_runs_on_exported_dataset(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    exports_dir = tmp_path / "exports"
    TrainingDatasetExporter().export(dataset_path, output_dir=exports_dir)

    runner = NLIREvaluationRunner()
    output_path = tmp_path / "nl-ir-report.json"
    report = runner.run(
        exports_dir / "nl_ir.jsonl",
        backend="heuristic",
        output_path=output_path,
        limit=5,
    )

    assert report["case_count"] == 5
    assert report["summary"]["exact_match_rate"] >= 0.6
    assert "slot_accuracy" in report["summary"]
    assert "top_k_oracle_hit" in report["summary"]
    assert "clarification_precision" in report["summary"]
    assert "clarification_recall" in report["summary"]
    assert "clarification_f1" in report["summary"]
    assert "clarification_false_positive_rate" in report["summary"]
    assert "clarification_false_negative_rate" in report["summary"]
    assert "clarification_mismatch_rate" in report["summary"]
    assert "over_clarification_rate" in report["summary"]
    assert "mis_clarification_rate" in report["summary"]
    assert "grounding_failure_rate" in report["summary"]
    assert report["summary"]["intent_accuracy"] == 1.0
    assert report["summary"]["metric_accuracy"] == 1.0
    assert report["summary"]["provider_distribution"]["heuristic"] == 5
    assert output_path.exists()
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["backend"] == "heuristic"
    assert str(tmp_path) not in json.dumps(payload, ensure_ascii=False)
    assert not Path(payload["dataset_path"]).is_absolute()
    assert payload["dataset_path"].endswith("exports/nl_ir.jsonl")
