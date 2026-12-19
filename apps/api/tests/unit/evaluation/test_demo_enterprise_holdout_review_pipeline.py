"""Demo enterprise holdout 审核流水线测试。

覆盖候选生成、review workbook、审核回写和验证流程的端到端产物契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.datasets.build_demo_enterprise_holdout import DemoEnterpriseHoldoutBuilder
from evaluation.holdout.init_demo_enterprise_holdout_review import (
    DemoEnterpriseHoldoutReviewInitializer,
)
from evaluation.holdout.merge_demo_enterprise_holdout_reviewed import (
    ReviewedDemoEnterpriseHoldoutMerger,
)


def test_demo_enterprise_holdout_review_pipeline(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "demo_enterprise_suite.json"
    candidates_path = tmp_path / "demo_enterprise_holdout_candidates.json"
    reviewed_path = tmp_path / "demo_enterprise_holdout_candidates.reviewed.json"
    output_dataset_path = tmp_path / "demo_enterprise_shadow_holdout.json"
    output_manifest_path = tmp_path / "demo_enterprise_shadow_holdout_manifest.json"

    DemoEnterpriseHoldoutBuilder().build(dataset_path=dataset_path, output_path=candidates_path, limit=2)
    init_summary = DemoEnterpriseHoldoutReviewInitializer().initialize(
        candidates_path=candidates_path, output_path=reviewed_path
    )
    assert not Path(init_summary["output_path"]).is_absolute()
    assert "\\" not in init_summary["output_path"]
    initialized_payload = json.loads(reviewed_path.read_text(encoding="utf-8"))
    assert not Path(initialized_payload["review_contract_path"]).is_absolute()
    assert "\\" not in initialized_payload["review_contract_path"]
    assert not Path(initialized_payload["source_candidates_path"]).is_absolute()
    assert "\\" not in initialized_payload["source_candidates_path"]

    reviewed_payload = json.loads(reviewed_path.read_text(encoding="utf-8"))
    reviewed_payload["candidates"][0]["review_template"]["approved"] = True
    reviewed_payload["candidates"][0]["review_template"]["question_ok"] = True
    reviewed_payload["candidates"][0]["review_template"]["expected_ir_ok"] = True
    reviewed_payload["candidates"][0]["review_template"]["reviewer"] = "tester"
    reviewed_payload["candidates"][0]["review_template"]["reviewed_at"] = "2026-03-15T12:00:00"
    reviewed_path.write_text(json.dumps(reviewed_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = ReviewedDemoEnterpriseHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset_path,
        output_manifest_path=output_manifest_path,
    )

    assert manifest["approved_count"] == 1
    assert manifest["invalid_approved_count"] == 0
    approved_payload = json.loads(output_dataset_path.read_text(encoding="utf-8"))
    assert approved_payload["environment"]["datasource"]["name"] == "demo-enterprise-analytics"
    assert approved_payload["environment"]["semantic_config_path"] == "../semantic/demo-enterprise-analytics.json"
    approved_cases = approved_payload["cases"]
    assert approved_cases[0]["metadata"]["category"] == "demo_enterprise_holdout"
    assert approved_cases[0]["execute"] is True
    assert approved_cases[0]["reference_sql"].startswith(
        "SELECT t0.region_name AS 区域, SUM(t0.item_net_sales_amount) AS 营收"
    )
    persisted_manifest = json.loads(output_manifest_path.read_text(encoding="utf-8"))
    for key in ("reviewed_candidates_path", "output_dataset_path"):
        assert not Path(persisted_manifest[key]).is_absolute()
        assert "\\" not in persisted_manifest[key]


def test_demo_enterprise_holdout_merger_preserves_result_compare_flags(tmp_path: Path) -> None:
    source_dataset = tmp_path / "source_suite.json"
    source_dataset.write_text(
        json.dumps(
            {
                "environment": {
                    "datasource": {"name": "demo-enterprise-analytics"},
                    "semantic_config_path": "../semantic/demo-enterprise-analytics.json",
                },
                "cases": [
                    {
                        "id": "source_case_001",
                        "question": "上个月各门店营收和毛利对比如何？",
                        "expected": {
                            "intent_type": "comparison",
                            "metrics": ["营收", "毛利"],
                            "dimensions": ["门店"],
                            "strategy": "single_sql",
                        },
                        "reference_sql": "SELECT store_name AS 门店, revenue AS 营收 FROM t",
                        "l2_compare_reference_columns_only": True,
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed_path = tmp_path / "reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "demo_enterprise_holdout_101",
                        "source_case_id": "source_case_001",
                        "source_dataset": str(source_dataset),
                        "question": "上个月各门店营收和毛利对比如何？",
                        "expected_ir_stub": {
                            "intent_type": "comparison",
                            "metrics": ["营收", "毛利"],
                            "dimensions": ["门店"],
                            "strategy": "single_sql",
                        },
                        "metadata": {"complexity": "L3", "source_layer": "analytics"},
                        "review_template": {
                            "approved": True,
                            "question_ok": True,
                            "expected_ir_ok": True,
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-13T12:00:00",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset_path = tmp_path / "demo_enterprise_shadow_holdout.json"
    ReviewedDemoEnterpriseHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset_path,
    )

    approved_payload = json.loads(output_dataset_path.read_text(encoding="utf-8"))
    assert approved_payload["cases"][0]["l2_compare_reference_columns_only"] is True
