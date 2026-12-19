"""蒸馏样本流水线测试。

覆盖高价值 NL-IR 样本选择和 reviewed row 对 target IR 的覆盖合并。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.distillation_candidates import DistillationCandidateBuilder
from evaluation.training.merge_distilled_samples import DistilledSampleMerger
from evaluation.training.training_export import TrainingDatasetExporter


def test_distillation_candidates_select_high_value_nl_ir_rows(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    export_dir = tmp_path / "exports"
    TrainingDatasetExporter().export(dataset_path, output_dir=export_dir)

    output_path = tmp_path / "distillation" / "distillation_candidates.jsonl"
    manifest = DistillationCandidateBuilder().build(export_dir / "nl_ir.jsonl", output_path=output_path)

    assert manifest["candidate_count"] >= 1
    rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert rows
    assert rows[0]["task"] == "nl_to_ir_distillation_candidate"
    assert rows[0]["review_status"] == "pending"
    assert rows[0]["selection_reasons"]


def test_distilled_sample_merger_overrides_target_ir_for_reviewed_rows(tmp_path: Path) -> None:
    base_dataset = tmp_path / "nl_ir.jsonl"
    base_dataset.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "case_1",
                        "question": "为什么利润下降了",
                        "target_ir": {"intent_type": "reason", "metrics": ["毛利"]},
                        "label_source": "baseline",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "case_2",
                        "question": "上个月各门店营收如何",
                        "target_ir": {"intent_type": "overview", "metrics": ["营收"]},
                        "label_source": "baseline",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    reviewed_dataset = tmp_path / "distillation_candidates.reviewed.jsonl"
    reviewed_dataset.write_text(
        json.dumps(
            {
                "id": "case_1",
                "review_status": "approved",
                "selection_reasons": ["高价值意图类型：reason"],
                "teacher_ir": {"intent_type": "reason", "metrics": ["净利润"], "clarified_slots": ["metric"]},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    output_path = tmp_path / "nl_ir_distilled.jsonl"
    manifest = DistilledSampleMerger().merge(base_dataset, reviewed_dataset, output_path=output_path)

    assert manifest["updated_count"] == 1
    merged_rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert merged_rows[0]["target_ir"]["metrics"] == ["净利润"]
    assert merged_rows[0]["label_source"] == "teacher_distilled_review"
    assert "distillation_trace" in merged_rows[0]
    assert merged_rows[1]["target_ir"]["metrics"] == ["营收"]
