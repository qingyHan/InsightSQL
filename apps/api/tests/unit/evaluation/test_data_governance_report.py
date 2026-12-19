"""数据治理报告测试。

覆盖治理 summary、输入资产统计和报告 JSON/Markdown 契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.reporting.data_governance_report import DataGovernanceReportBuilder


def test_data_governance_report_builds_summary(tmp_path: Path) -> None:
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir(parents=True)
    evaluation_dir = tmp_path / "configs" / "evaluation"
    evaluation_dir.mkdir(parents=True)
    contracts_dir = tmp_path / "data" / "manifests" / "contracts"
    contracts_dir.mkdir(parents=True)

    training_report_path = reports_dir / "training-data-report.json"
    training_report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "synthetic_record_count": 9,
                    "session_record_count": 5,
                    "runtime_feedback_record_count": 2,
                    "demo_enterprise_record_count": 9,
                    "combined_record_count": 17,
                    "real_holdout_candidate_count": 5,
                    "real_holdout_reviewed_count": 5,
                    "real_holdout_approved_count": 1,
                    "demo_enterprise_holdout_candidate_count": 9,
                    "demo_enterprise_holdout_reviewed_count": 9,
                    "demo_enterprise_holdout_approved_count": 2,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    mapping_report_path = reports_dir / "mapping.json"
    mapping_report_path.write_text(
        json.dumps(
            {
                "summary": {
                    "raw_coverage_rate": 1.0,
                    "analytics_coverage_rate": 1.0,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    (contracts_dir / "sample_contract_nl_ir.json").write_text(
        json.dumps({"title": "NL IR Contract", "version": "1.0"}, ensure_ascii=False),
        encoding="utf-8",
    )

    real_manifest_path = evaluation_dir / "real_shadow_holdout_manifest.json"
    real_manifest_path.write_text(
        json.dumps({"approved_count": 1, "pending_count": 2}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_review_validation_path = reports_dir / "real-holdout-review-validation.json"
    real_review_validation_path.write_text(
        json.dumps({"summary": {"invalid_approved_count": 1}}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_dataset_path = evaluation_dir / "real_shadow_holdout.json"
    real_dataset_path.write_text(json.dumps([{"id": "r1"}], ensure_ascii=False), encoding="utf-8")

    demo_manifest_path = evaluation_dir / "demo_enterprise_shadow_holdout_manifest.json"
    demo_manifest_path.write_text(
        json.dumps({"approved_count": 2, "pending_count": 7}, ensure_ascii=False),
        encoding="utf-8",
    )
    demo_review_validation_path = reports_dir / "demo-holdout-review-validation.json"
    demo_review_validation_path.write_text(
        json.dumps({"summary": {"invalid_approved_count": 2}}, ensure_ascii=False),
        encoding="utf-8",
    )
    demo_dataset_path = evaluation_dir / "demo_enterprise_shadow_holdout.json"
    demo_dataset_path.write_text(
        json.dumps(
            {
                "environment": {"datasource": {"name": "demo-enterprise-analytics"}},
                "cases": [{"id": "d1"}, {"id": "d2"}],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_path = reports_dir / "data-governance-report.json"
    payload = DataGovernanceReportBuilder().build(
        training_data_report_path=training_report_path,
        mapping_validation_report_path=mapping_report_path,
        real_holdout_review_validation_path=real_review_validation_path,
        demo_holdout_review_validation_path=demo_review_validation_path,
        real_holdout_manifest_path=real_manifest_path,
        real_holdout_dataset_path=real_dataset_path,
        demo_holdout_manifest_path=demo_manifest_path,
        demo_holdout_dataset_path=demo_dataset_path,
        contracts_dir=contracts_dir,
        output_path=output_path,
    )

    assert payload["summary"]["combined_record_count"] == 17
    assert payload["summary"]["runtime_feedback_record_count"] == 2
    assert payload["summary"]["contract_count"] == 1
    assert payload["summary"]["real_holdout_approved_count"] == 1
    assert payload["summary"]["real_holdout_invalid_approved_count"] == 1
    assert payload["summary"]["demo_holdout_approved_count"] == 2
    assert payload["summary"]["demo_holdout_invalid_approved_count"] == 2
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "# 数据治理报告" in markdown
    assert "## 摘要" in markdown
    assert "## 契约清单" in markdown
    assert "## 留出集状态" in markdown
    assert "- 契约数量: `1`" in markdown
    assert "- 合成导出: `9`" in markdown
    assert "- 真实会话导出: `5`" in markdown
    assert "运行反馈导出: `2`" in markdown
    assert "- Demo 企业导出: `9`" in markdown
    assert "- 合并导出: `17`" in markdown
    assert "- 真实留出集已批准: `1`" in markdown
    assert "- 真实留出集异常批准: `1`" in markdown
    assert "- Demo 留出集已批准: `2`" in markdown
    assert "- Demo 留出集异常批准: `2`" in markdown
    assert "- 原始映射覆盖率: `1.0`" in markdown
    assert "- 分析层映射覆盖率: `1.0`" in markdown
    assert "# Data Governance Report" not in markdown
    assert "## Summary" not in markdown
    assert "## Contracts" not in markdown
    assert "## Holdout Status" not in markdown
    assert "Contracts:" not in markdown
    assert "Synthetic exports" not in markdown
    assert "Real session exports" not in markdown
    assert "Runtime feedback exports" not in markdown
    assert "Demo enterprise exports" not in markdown
    assert "Combined exports" not in markdown
    assert "Real holdout approved" not in markdown
    assert "Raw mapping coverage" not in markdown
