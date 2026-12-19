"""评测校准 runner 测试。

覆盖 decomposition、insight evidence、model route 和训练执行报告边界的校准产物。"""

import json
from pathlib import Path
from types import SimpleNamespace

from evaluation.reporting.calibrate import DecompositionCalibrator
from evaluation.reporting.insight_evidence_calibration import InsightEvidenceCalibrationBuilder
from evaluation.reporting.model_route_calibration import ModelRouteCalibrationBuilder
from modeling.training.build_training_execution_report import TrainingExecutionReportBuilder


def test_decomposition_calibrator_generates_threshold_report(tmp_path: Path) -> None:
    dataset_path = tmp_path / "calibration.json"
    output_path = tmp_path / "calibration-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "single_case",
                    "question": "上个月各门店营收怎么样？",
                    "expected_strategy": "single_sql",
                    "metadata": {"category": "single", "complexity": "L1"},
                },
                {
                    "id": "multi_case",
                    "question": "上个月各门店营收为什么有差异？",
                    "expected_strategy": "multi_step",
                    "metadata": {"category": "multi", "complexity": "L3"},
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    calibrator = DecompositionCalibrator()
    report = calibrator.run(dataset_path, output_path=output_path)

    assert output_path.exists()
    assert report["summary"]["case_count"] == 2
    assert "best_threshold" in report["summary"]
    assert report["threshold_reports"]["2"]["accuracy"] >= 0.5


def test_insight_evidence_calibration_generates_statement_support_report(tmp_path: Path) -> None:
    dataset_path = tmp_path / "insight-evidence-calibration.json"
    output_path = tmp_path / "insight-evidence-calibration-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "supported",
                    "result": {
                        "status": "success",
                        "datasets": [
                            {
                                "step_id": "main",
                                "title": "主查询",
                                "columns": ["门店", "营收"],
                                "rows": [{"门店": "海淀店", "营收": 31900.0}],
                                "row_count": 1,
                            }
                        ],
                        "derived_metrics": {},
                    },
                    "report": {
                        "summary": "ok",
                        "current_state": [],
                        "comparison": [],
                        "anomalies": [],
                        "reasons": [
                            {
                                "level": "A",
                                "statement": "海淀店在主查询中排名第一。",
                                "evidence_refs": ["dataset:main:row:0"],
                                "confidence": 0.9,
                                "actionability": True,
                            }
                        ],
                        "suggestions": [],
                    },
                    "expected": {
                        "supported_item_count": 1,
                        "contextual_support_item_count": 0,
                        "downgraded_item_count": 0,
                        "dropped_reference_count": 0,
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report = InsightEvidenceCalibrationBuilder().build(dataset_path=dataset_path, output_path=output_path)

    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    assert report["summary"]["case_count"] == 1
    assert report["summary"]["passed_case_count"] == 1
    assert report["summary"]["pass_rate"] == 1.0


def test_insight_evidence_calibration_builder_generates_report(tmp_path: Path) -> None:
    dataset_path = tmp_path / "insight-evidence-calibration.json"
    output_path = tmp_path / "insight-evidence-calibration-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "supported_row_reason",
                    "result": {
                        "status": "success",
                        "datasets": [
                            {
                                "step_id": "main",
                                "title": "主查询",
                                "columns": ["门店", "营收"],
                                "rows": [{"门店": "海淀店", "营收": 31900.0}],
                                "row_count": 1,
                            }
                        ],
                        "derived_metrics": {},
                    },
                    "report": {
                        "summary": "ok",
                        "current_state": [],
                        "comparison": [],
                        "anomalies": [],
                        "reasons": [
                            {
                                "level": "A",
                                "statement": "海淀店在主查询中排名第一。",
                                "evidence_refs": ["dataset:main:row:0"],
                                "confidence": 0.9,
                                "actionability": True,
                            }
                        ],
                        "suggestions": [],
                    },
                    "expected": {
                        "supported_item_count": 1,
                        "contextual_support_item_count": 0,
                        "downgraded_item_count": 0,
                        "dropped_reference_count": 0,
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report = InsightEvidenceCalibrationBuilder().build(dataset_path=dataset_path, output_path=output_path)

    assert output_path.exists()
    assert report["summary"]["case_count"] == 1
    assert report["summary"]["passed_case_count"] == 1
    assert report["summary"]["pass_rate"] == 1.0
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "行证据支持原因" in markdown
    assert "# 洞察证据校准" in markdown
    assert "## 摘要" in markdown
    assert "## 用例明细" in markdown
    assert "- 用例数: `1`" in markdown
    assert "- 通过用例: `1`" in markdown
    assert "supported_row_reason" not in markdown
    assert "# Insight Evidence Calibration" not in markdown
    assert "## Summary" not in markdown
    assert "## Cases" not in markdown
    assert "Cases:" not in markdown
    assert "Passed:" not in markdown


def test_insight_evidence_calibration_mismatch_markdown_uses_field_labels(
    tmp_path: Path,
) -> None:
    dataset_path = tmp_path / "insight-evidence-calibration.json"
    output_path = tmp_path / "insight-evidence-calibration-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "supported_row_reason",
                    "result": {
                        "status": "success",
                        "datasets": [
                            {
                                "step_id": "main",
                                "title": "主查询",
                                "columns": ["门店", "营收"],
                                "rows": [{"门店": "海淀店", "营收": 31900.0}],
                                "row_count": 1,
                            }
                        ],
                        "derived_metrics": {},
                    },
                    "report": {
                        "summary": "ok",
                        "current_state": [],
                        "comparison": [],
                        "anomalies": [],
                        "reasons": [
                            {
                                "level": "A",
                                "statement": "海淀店在主查询中排名第一。",
                                "evidence_refs": ["dataset:main:row:0"],
                                "confidence": 0.9,
                                "actionability": True,
                            }
                        ],
                        "suggestions": [],
                    },
                    "expected": {
                        "supported_item_count": 2,
                        "contextual_support_item_count": 0,
                        "downgraded_item_count": 0,
                        "dropped_reference_count": 0,
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report = InsightEvidenceCalibrationBuilder().build(dataset_path=dataset_path, output_path=output_path)

    assert report["summary"]["passed_case_count"] == 0
    assert report["cases"][0]["mismatches"] == [
        {"key": "supported_item_count", "expected": 2, "actual": 1}
    ]
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "支持项 期望=`2` 实际=`1`" in markdown
    assert "supported_item_count" not in markdown


def test_model_route_calibration_generates_decision_matrix(tmp_path: Path) -> None:
    dataset_path = tmp_path / "model-route-calibration.json"
    output_path = tmp_path / "model-route-calibration-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "understanding_low_complexity",
                    "stage": "understanding",
                    "route_score": 1,
                    "attempt_no": 0,
                    "expected_tier": "low_complexity_local_eligible",
                },
                {
                    "id": "insight_retry",
                    "stage": "insight",
                    "route_score": 5,
                    "attempt_no": 1,
                    "expected_tier": "retry_fallback",
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    report = ModelRouteCalibrationBuilder().build(dataset_path=dataset_path, output_path=output_path)

    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    assert report["summary"]["case_count"] == 2
    assert "local_llm_route_score_max" in report["thresholds"]
    assert "hybrid_strong_model_threshold" in report["thresholds"]
    assert "local_hybrid_strong_model_threshold" in report["thresholds"]
    assert "suggested_thresholds" in report
    assert "hybrid_strong_model_threshold" in report["suggested_thresholds"]
    assert report["cases"][0]["decision"]["stage"] == "understanding"
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "- 本地模型路由分数上限: `" in markdown
    assert "- 混合模式强模型阈值: `" in markdown
    assert "- 本地混合强模型阈值: `" in markdown
    assert "低复杂度意图理解" in markdown
    assert "洞察重试" in markdown
    assert "回退: 否" in markdown
    assert "# 模型路由校准" in markdown
    assert "## 摘要" in markdown
    assert "## 建议阈值" in markdown
    assert "## 用例明细" in markdown
    assert "- 用例数: `2`" in markdown
    assert "- 当前后端: `" in markdown
    assert "路由分数=`1` 尝试次数=`0`" in markdown
    assert "local_llm_route_score_max" not in markdown
    assert "hybrid_strong_model_threshold" not in markdown
    assert "local_hybrid_strong_model_threshold" not in markdown
    assert "understanding_low_complexity" not in markdown
    assert "insight_retry" not in markdown
    assert "fallback=False" not in markdown
    assert "# Model Route Calibration" not in markdown
    assert "## Summary" not in markdown
    assert "## Suggested Thresholds" not in markdown
    assert "## Cases" not in markdown
    assert "Cases:" not in markdown
    assert "Backend:" not in markdown
    assert "score=`" not in markdown
    assert "attempt=`" not in markdown


def test_model_route_calibration_redacts_concrete_model_from_artifacts(
    tmp_path: Path,
) -> None:
    dataset_path = tmp_path / "model-route-calibration.json"
    output_path = tmp_path / "model-route-calibration-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "insight_high_complexity",
                    "stage": "insight",
                    "route_score": 4,
                    "attempt_no": 0,
                    "expected_tier": "api_preferred",
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    class FakeCalibrationProvider:
        def get_thresholds(self) -> dict[str, int]:
            return {
                "local_llm_route_score_max": 1,
                "hybrid_strong_model_threshold": 4,
                "local_hybrid_strong_model_threshold": 4,
            }

    class FakeSettings:
        def normalized_llm_backend(self) -> str:
            return "api"

    class FakeRouter:
        settings = FakeSettings()
        calibration_provider = FakeCalibrationProvider()

        def choose(
            self, stage: str, route_score: int, attempt_no: int = 0
        ) -> SimpleNamespace:
            return SimpleNamespace(
                stage=stage,
                backend="api",
                provider="api",
                model="provider/model-secret",
                route_score=route_score,
                used_fallback=False,
                reason="当前环境指定统一远程 API 为主模型后端（来源: api）",
                input_cost_per_million_tokens=0.5,
                output_cost_per_million_tokens=1.5,
            )

    builder = ModelRouteCalibrationBuilder()
    builder.router = FakeRouter()
    report = builder.build(dataset_path=dataset_path, output_path=output_path)

    serialized_report = json.dumps(report, ensure_ascii=False)
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    persisted_report = output_path.read_text(encoding="utf-8")

    assert report["cases"][0]["decision"]["model"] == "统一远程 API"
    assert "input_cost_per_million_tokens" not in report["cases"][0]["decision"]
    assert "output_cost_per_million_tokens" not in report["cases"][0]["decision"]
    assert "provider/model-secret" not in serialized_report
    assert "provider/model-secret" not in persisted_report
    assert "provider/model-secret" not in markdown
    assert "统一远程 API/统一远程 API" not in markdown


def test_training_execution_report_keeps_smoke_vs_real_experiment_boundary(tmp_path: Path) -> None:
    pipeline_manifest_path = tmp_path / "pipeline_manifest.json"
    output_path = tmp_path / "training-execution-report.json"
    pipeline_manifest_path.write_text(json.dumps({}, ensure_ascii=False, indent=2), encoding="utf-8")

    report = TrainingExecutionReportBuilder().build(
        pipeline_manifest_path=pipeline_manifest_path,
        output_path=output_path,
        run_label="unit_smoke_boundary",
    )

    assert output_path.exists()
    assert report["summary"]["real_training_experiment_ready"] is False
    assert report["summary"]["experiment_classification"] == "smoke_or_artifact_check"
    assert report["summary"]["min_real_experiment_steps"] == 10
