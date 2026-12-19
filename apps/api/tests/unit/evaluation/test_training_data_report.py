"""训练数据报告测试。

覆盖训练数据 summary 和 Markdown 报告生成契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.training_data_report import (
    TrainingDataReportBuilder,
    _combined_training_record_count,
)


def test_combined_training_record_count_uses_largest_training_variant() -> None:
    manifest = {
        "files": [
            {"name": "nl_ir.jsonl", "row_count": 0},
            {"name": "nl_ir_instruction.jsonl", "row_count": 69},
            {"name": "nl_ir_chat.jsonl", "row_count": 72},
            {"name": "error_repair.jsonl", "row_count": 5},
        ]
    }

    assert _combined_training_record_count(manifest) == 72


def test_training_data_report_builds_summary_and_markdown(tmp_path: Path) -> None:
    exports_dir = tmp_path / "exports"
    session_exports_dir = exports_dir / "sessions"
    runtime_feedback_exports_dir = exports_dir / "runtime_feedback"
    demo_enterprise_exports_dir = exports_dir / "demo_enterprise"
    combined_exports_dir = exports_dir / "combined"
    evaluation_dir = tmp_path / "configs" / "evaluation"
    exports_dir.mkdir(parents=True)
    session_exports_dir.mkdir(parents=True)
    runtime_feedback_exports_dir.mkdir(parents=True)
    demo_enterprise_exports_dir.mkdir(parents=True)
    combined_exports_dir.mkdir(parents=True)
    evaluation_dir.mkdir(parents=True)

    (exports_dir / "manifest.json").write_text(
        json.dumps(
            {
                "dataset_path": "configs/evaluation/sme_suite.json",
                "case_count": 3,
                "files": {
                    "nl_ir": str(exports_dir / "nl_ir.jsonl"),
                    "ir_sql": str(exports_dir / "ir_sql.jsonl"),
                    "error_repair": str(exports_dir / "error_repair.jsonl"),
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (exports_dir / "nl_ir.jsonl").write_text('{"id":"1"}\n{"id":"2"}\n', encoding="utf-8")
    (exports_dir / "nl_ir_instruction.jsonl").write_text('{"id":"1"}\n', encoding="utf-8")
    (exports_dir / "nl_ir_chat.jsonl").write_text('{"id":"1"}\n', encoding="utf-8")
    (exports_dir / "ir_sql.jsonl").write_text('{"id":"1"}\n', encoding="utf-8")
    (exports_dir / "error_repair.jsonl").write_text('{"id":"1"}\n{"id":"2"}\n', encoding="utf-8")
    (exports_dir / "distillation_candidates.jsonl").write_text('{"id":"d1"}\n', encoding="utf-8")

    (session_exports_dir / "session_manifest.json").write_text(
        json.dumps(
            {
                "session_count": 2,
                "insight_sample_count": 1,
                "provider_distribution": {"local_hybrid_api": 2},
                "fallback_session_count": 0,
                "files": {
                    "session_nl_ir": str(session_exports_dir / "session_nl_ir.jsonl"),
                    "session_ir_sql": str(session_exports_dir / "session_ir_sql.jsonl"),
                    "session_result_insight": str(session_exports_dir / "session_result_insight.jsonl"),
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (session_exports_dir / "session_nl_ir.jsonl").write_text('{"id":"s1"}\n{"id":"s2"}\n', encoding="utf-8")
    (session_exports_dir / "session_ir_sql.jsonl").write_text('{"id":"s1"}\n{"id":"s2"}\n', encoding="utf-8")
    (session_exports_dir / "session_result_insight.jsonl").write_text('{"id":"s1"}\n', encoding="utf-8")
    (runtime_feedback_exports_dir / "runtime_feedback_manifest.json").write_text(
        json.dumps(
            {
                "record_count": 3,
                "has_comments": 3,
                "helpful_count": 3,
                "unhelpful_count": 0,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (runtime_feedback_exports_dir / "runtime_feedback.jsonl").write_text(
        '\n'.join(
            [
                json.dumps(
                    {
                        "feedback_type": "result_quality",
                        "trace": {"runtime_backend": "local_hybrid_api", "understanding_trace": {"provider": "local"}},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "feedback_type": "visualization_preference",
                        "trace": {"runtime_backend": "local_hybrid_api", "understanding_trace": {"provider": "local"}},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "feedback_type": "result_quality",
                        "trace": {
                            "runtime_backend": "local_hybrid_api",
                            "understanding_trace": {"provider": "heuristic_fast_path"},
                        },
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (runtime_feedback_exports_dir / "runtime_feedback_preference.jsonl").write_text(
        '{"task":"runtime_feedback_preference"}\n{"task":"runtime_feedback_preference"}\n',
        encoding="utf-8",
    )
    training_pack_dir = runtime_feedback_exports_dir / "training_pack"
    training_pack_dir.mkdir()
    (training_pack_dir / "runtime_feedback_instruction_mix.jsonl").write_text(
        '{"task":"runtime_feedback_preference"}\n',
        encoding="utf-8",
    )
    (training_pack_dir / "runtime_feedback_chat_mix.jsonl").write_text(
        '{"task":"runtime_feedback_preference"}\n',
        encoding="utf-8",
    )
    (training_pack_dir / "runtime_feedback_supervised_mix.jsonl").write_text(
        '{"task":"runtime_feedback_preference"}\n{"task":"runtime_feedback_revision"}\n',
        encoding="utf-8",
    )

    (demo_enterprise_exports_dir / "manifest.json").write_text(
        json.dumps(
            {
                "dataset_path": "configs/evaluation/demo_enterprise_suite.json",
                "case_count": 2,
                "files": {
                    "nl_ir": str(demo_enterprise_exports_dir / "nl_ir.jsonl"),
                    "ir_sql": str(demo_enterprise_exports_dir / "ir_sql.jsonl"),
                    "error_repair": str(demo_enterprise_exports_dir / "error_repair.jsonl"),
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (demo_enterprise_exports_dir / "nl_ir.jsonl").write_text('{"id":"e1"}\n{"id":"e2"}\n', encoding="utf-8")
    (demo_enterprise_exports_dir / "nl_ir_instruction.jsonl").write_text('{"id":"e1"}\n', encoding="utf-8")
    (demo_enterprise_exports_dir / "nl_ir_chat.jsonl").write_text('{"id":"e1"}\n', encoding="utf-8")
    (demo_enterprise_exports_dir / "ir_sql.jsonl").write_text('{"id":"e1"}\n', encoding="utf-8")
    (demo_enterprise_exports_dir / "error_repair.jsonl").write_text('{"id":"e1"}\n', encoding="utf-8")

    (combined_exports_dir / "manifest.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "name": "nl_ir.jsonl",
                        "row_count": 4,
                        "source_counts": {"base": 2, "demo_enterprise": 1, "runtime_feedback": 1},
                        "output_path": str(combined_exports_dir / "nl_ir.jsonl"),
                    },
                    {
                        "name": "ir_sql.jsonl",
                        "row_count": 2,
                        "source_counts": {"base": 1, "runtime_feedback": 1},
                        "output_path": str(combined_exports_dir / "ir_sql.jsonl"),
                    },
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (combined_exports_dir / "nl_ir.jsonl").write_text('{"id":"c1"}\n{"id":"c2"}\n{"id":"c3"}\n{"id":"c4"}\n', encoding="utf-8")
    (combined_exports_dir / "ir_sql.jsonl").write_text('{"id":"c1"}\n{"id":"c2"}\n', encoding="utf-8")

    (evaluation_dir / "real_holdout_candidates.json").write_text('{"candidates":[{"id":"r1"}]}', encoding="utf-8")
    (evaluation_dir / "real_holdout_candidates.reviewed.json").write_text('{"candidates":[{"id":"r1"}]}', encoding="utf-8")
    (evaluation_dir / "real_shadow_holdout.json").write_text("[]", encoding="utf-8")
    (evaluation_dir / "demo_enterprise_holdout_candidates.json").write_text('{"candidates":[{"id":"d1"}]}', encoding="utf-8")
    (evaluation_dir / "demo_enterprise_holdout_candidates.reviewed.json").write_text('{"candidates":[{"id":"d1"}]}', encoding="utf-8")
    (evaluation_dir / "demo_enterprise_shadow_holdout.json").write_text(
        json.dumps(
            {
                "environment": {"datasource": {"name": "demo-enterprise-analytics"}},
                "cases": [{"id": "d1"}, {"id": "d2"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_path = tmp_path / "report.json"
    report = TrainingDataReportBuilder().build(
        exports_dir=exports_dir,
        session_exports_dir=session_exports_dir,
        runtime_feedback_exports_dir=runtime_feedback_exports_dir,
        demo_enterprise_exports_dir=demo_enterprise_exports_dir,
        combined_exports_dir=combined_exports_dir,
        evaluation_dir=evaluation_dir,
        output_path=output_path,
    )

    assert report["summary"]["synthetic_record_count"] == 3
    assert report["summary"]["session_record_count"] == 2
    assert report["summary"]["runtime_feedback_record_count"] == 3
    assert report["summary"]["runtime_feedback_model_backed_record_count"] == 2
    assert report["summary"]["runtime_feedback_model_backed_provider_count"] == 1
    assert report["summary"]["runtime_feedback_preference_count"] == 2
    assert report["summary"]["runtime_feedback_instruction_mix_count"] == 1
    assert report["summary"]["runtime_feedback_chat_mix_count"] == 1
    assert report["summary"]["runtime_feedback_supervised_mix_count"] == 2
    assert report["summary"]["demo_enterprise_record_count"] == 2
    assert report["summary"]["combined_record_count"] == 4
    assert report["summary"]["distillation_candidate_count"] == 1
    assert report["datasets"]["session_exports"]["provider_distribution"]["local_hybrid_api"] == 2
    assert report["datasets"]["runtime_feedback_exports"]["feedback_type_distribution"]["result_quality"] == 2
    assert report["datasets"]["runtime_feedback_exports"]["feedback_type_distribution"]["visualization_preference"] == 1
    assert report["datasets"]["runtime_feedback_exports"]["model_backed_record_count"] == 2
    assert report["datasets"]["demo_enterprise_exports"]["case_count"] == 2
    assert report["datasets"]["combined_exports"]["file_count"] == 2
    assert (
        report["datasets"]["combined_exports"]["files"][0]["source_counts"]["runtime_feedback"]
        == 1
    )
    assert report["datasets"]["demo_enterprise_holdout_assets"]["candidate_count"] == 1
    assert report["datasets"]["demo_enterprise_holdout_assets"]["approved_count"] == 2
    assert report["summary"]["demo_enterprise_holdout_approved_count"] == 2
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 训练数据报告" in markdown
    assert "## 摘要" in markdown
    assert "合成导出记录: `3`" in markdown
    assert "真实会话导出记录: `2`" in markdown
    assert "运行反馈记录: `3`" in markdown
    assert "Demo 企业导出记录: `2`" in markdown
    assert "合并导出记录: `4`" in markdown
    assert "蒸馏候选: `1`" in markdown
    assert "蒸馏 NL->IR 样本: `0`" in markdown
    assert "运行反馈偏好样本: `2`" in markdown
    assert "运行反馈修订样本: `0`" in markdown
    assert "运行反馈指令混合样本: `1`" in markdown
    assert "运行反馈对话混合样本: `1`" in markdown
    assert "运行反馈监督混合样本: `2`" in markdown
    assert "错误修复记录: `2`" in markdown
    assert "## 合成导出" in markdown
    assert "源数据集: `configs/evaluation/sme_suite.json`" in markdown
    assert "用例数: `3`" in markdown
    assert "## 会话导出" in markdown
    assert "完成会话数: `2`" in markdown
    assert "洞察样本数: `1`" in markdown
    assert "### 供应商分布" in markdown
    assert "- 本地混合 API: 2" in markdown
    assert "模型驱动反馈记录: `2`" in markdown
    assert "- 结果质量: 2" in markdown
    assert "- 图表偏好: 1" in markdown
    assert "运行反馈:1" in markdown
    assert "## Demo 企业导出" in markdown
    assert "## 合并导出" in markdown
    assert "去重文件数: `2`" in markdown
    assert "## 派生产物" in markdown
    assert "`runtime_feedback_instruction_mix.jsonl`: 1 行" in markdown
    assert "`runtime_feedback_chat_mix.jsonl`: 1 行" in markdown
    assert "## 真实留出集进展" in markdown
    assert "候选数: `1`" in markdown
    assert "已复核记录: `1`" in markdown
    assert "已批准留出用例: `0`" in markdown
    assert "## Demo 企业留出集进展" in markdown
    assert "Demo 企业 analytics" in markdown
    assert "# Training Data Report" not in markdown
    assert "## Summary" not in markdown
    assert "Synthetic export records" not in markdown
    assert "Real session export records" not in markdown
    assert "Demo enterprise export records" not in markdown
    assert "Combined export records" not in markdown
    assert "Distillation candidates" not in markdown
    assert "Distilled NL->IR samples" not in markdown
    assert "运行反馈 instruction 混合样本" not in markdown
    assert "运行反馈 chat 混合样本" not in markdown
    assert "Error repair records" not in markdown
    assert "## Synthetic Exports" not in markdown
    assert "Source dataset" not in markdown
    assert "Case count" not in markdown
    assert "## Session Exports" not in markdown
    assert "Completed session count" not in markdown
    assert "Insight sample count" not in markdown
    assert "Provider Distribution" not in markdown
    assert "Model-backed 反馈记录" not in markdown
    assert "## Demo Enterprise Exports" not in markdown
    assert "## Combined Exports" not in markdown
    assert "Deduplicated files" not in markdown
    assert "## Derived Assets" not in markdown
    assert " rows" not in markdown
    assert "## Real Holdout Progress" not in markdown
    assert "## Demo Enterprise Holdout Progress" not in markdown
    assert "Candidates:" not in markdown
    assert "Reviewed entries" not in markdown
    assert "Approved holdout cases" not in markdown
    assert "Instruction 风格" not in markdown
    assert "Chat 风格" not in markdown
    assert "Grounding" not in markdown
    assert "Error -> Repair" not in markdown
    assert "`local_hybrid_api`" not in markdown
    assert "`result_quality`" not in markdown
    assert "`visualization_preference`" not in markdown
    assert "Runtime feedback records" not in markdown
    assert "Runtime feedback preference samples" not in markdown
    assert "runtime_feedback:1" not in markdown
    assert "demo_enterprise " not in markdown
