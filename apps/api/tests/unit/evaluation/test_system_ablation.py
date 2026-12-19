"""系统 ablation 报告测试。

覆盖 ablation report 生成和配置开关指标输出。"""

from __future__ import annotations

from pathlib import Path

from evaluation.runners.system_ablation import SystemAblationRunner

from app.application.query_service_registry import query_service_registry
from tests.utils.fake_llm import FakeBenchmarkInsightLLMService, FakeLocalUnderstandingLLMService

query_service = query_service_registry.query_service


def test_system_ablation_generates_report(tmp_path: Path) -> None:
    runner = SystemAblationRunner()
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    original_understanding = query_service.understanding_service.llm_service
    original_insight = query_service.insight_service.llm_service
    try:
        query_service.understanding_service.llm_service = FakeLocalUnderstandingLLMService()
        query_service.insight_service.llm_service = FakeBenchmarkInsightLLMService()
        report = runner.run(
            dataset_path,
            output_path=tmp_path / "system-ablation.json",
            scenarios=["full", "no_local_model", "no_api_fallback", "no_ir_compiler", "no_repair"],
            full_backend="heuristic",
            no_local_backend="heuristic",
            no_api_fallback_backend="heuristic",
            limit=1,
        )
    finally:
        query_service.understanding_service.llm_service = original_understanding
        query_service.insight_service.llm_service = original_insight

    assert "full" in report["scenarios"]
    assert "no_ir_compiler" in report["scenarios"]
    assert "no_repair" in report["scenarios"]
    assert "delta_vs_full" in report["comparisons"]["no_repair"]
    assert (tmp_path / "system-ablation.md").exists()
