"""NL-IR 多 backend 对比测试。

覆盖多 backend report 生成和比较结果输出契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.adapters.nl_ir_compare import NLIRCompareRunner
from evaluation.training.training_export import TrainingDatasetExporter

from tests.utils.fake_llm import FakeLocalUnderstandingLLMService


def test_nl_ir_compare_generates_multi_backend_report(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    exports_dir = tmp_path / "exports"
    TrainingDatasetExporter().export(dataset_path, output_dir=exports_dir)

    output_path = tmp_path / "compare-report.json"
    runner = NLIRCompareRunner()
    original_llm_service = runner.runner.understanding_service.llm_service
    fake_llm_service = FakeLocalUnderstandingLLMService()
    fake_llm_service.settings = original_llm_service.settings
    fake_llm_service.model_router = original_llm_service.model_router
    fake_llm_service.provider_service = original_llm_service.provider_service
    runner.runner.understanding_service.llm_service = fake_llm_service
    report = runner.run(
        exports_dir / "nl_ir.jsonl",
        backends=["heuristic", "local_hybrid_api"],
        output_path=output_path,
        limit=3,
    )

    assert report["baseline_backend"] == "heuristic"
    assert "heuristic" in report["backends"]
    assert "local_hybrid_api" in report["backends"]
    assert "delta_vs_baseline" in report["comparisons"]["local_hybrid_api"]
    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert payload["baseline_backend"] == "heuristic"
