"""后端 benchmark 运行测试。

覆盖 heuristic/local hybrid backend 运行和不可用 API backend 默认跳过策略。"""

from __future__ import annotations

from pathlib import Path

from evaluation.runners.backend_benchmark import BackendBenchmarkRunner

from app.application.query_service_registry import query_service_registry
from tests.utils.fake_llm import (
    FakeBenchmarkInsightLLMService,
    FakeLocalPlanningLLMService,
    FakeLocalUnderstandingLLMService,
)

query_service = query_service_registry.query_service


def test_backend_benchmark_runs_heuristic_and_local_hybrid(tmp_path: Path) -> None:
    runner = BackendBenchmarkRunner()
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    original_understanding_llm_service = query_service.understanding_service.llm_service
    original_planning_llm_service = query_service.planning_service.llm_service
    original_insight_llm_service = query_service.insight_service.llm_service
    try:
        query_service.understanding_service.llm_service = FakeLocalUnderstandingLLMService()
        query_service.planning_service.llm_service = FakeLocalPlanningLLMService()
        query_service.insight_service.llm_service = FakeBenchmarkInsightLLMService()

        report = runner.run(
            dataset_path,
            backends=["heuristic", "local_hybrid_api"],
            output_path=tmp_path / "benchmark.json",
            limit=1,
        )
    finally:
        query_service.understanding_service.llm_service = original_understanding_llm_service
        query_service.planning_service.llm_service = original_planning_llm_service
        query_service.insight_service.llm_service = original_insight_llm_service

    assert "heuristic" in report["backends"]
    assert "local_hybrid_api" in report["backends"]
    assert "summary" in report["backends"]["heuristic"]
    assert "provider_distribution" in report["backends"]["local_hybrid_api"]["summary"]
    assert report["backends"]["local_hybrid_api"]["summary"]["provider_distribution"]["local"] >= 1
    assert report["backends"]["local_hybrid_api"]["summary"]["model_distribution"]["xiyan_sql_qwencoder_7b"] >= 1
    assert report["backends"]["local_hybrid_api"]["summary"]["fallback_case_count"] == 0
    assert "dataset_overlap_audit" in report["backends"]["heuristic"]
    assert "exact_overlap_count" in report["backends"]["heuristic"]["dataset_overlap_audit"]
    assert (tmp_path / "benchmark.md").exists()
    assert "Dataset Overlap Audit" in (tmp_path / "benchmark.md").read_text(encoding="utf-8")


def test_backend_benchmark_skips_unavailable_api_backends_by_default(tmp_path: Path) -> None:
    runner = BackendBenchmarkRunner()
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "sme_test.json"
    report = runner.run(
        dataset_path,
        backends=["heuristic", "openai", "deepseek", "compatible_api"],
        output_path=tmp_path / "benchmark-skipped.json",
        limit=1,
    )

    assert "heuristic" in report["backends"]
    assert report["skipped_backends"]["openai"] == "缺少 OpenAI API Key"
    assert report["skipped_backends"]["deepseek"] == "缺少 DeepSeek API Key"
    assert report["skipped_backends"]["compatible_api"] == "缺少第三方远程 API provider 配置"
