"""Demo enterprise holdout 构建测试。

覆盖 demo enterprise 候选样本写入和 holdout manifest 契约。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from evaluation.datasets.build_demo_enterprise_holdout import DemoEnterpriseHoldoutBuilder
from evaluation.datasets.enterprise_demo_environment import ensure_demo_enterprise_sqlite
from evaluation.datasets.rebuild_demo_enterprise_reference_sql import reference_sql_rebuild_locked


def test_demo_enterprise_holdout_builder_writes_candidates(tmp_path: Path) -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "demo_enterprise_suite.json"
    output_path = tmp_path / "demo_enterprise_holdout_candidates.json"

    payload = DemoEnterpriseHoldoutBuilder().build(dataset_path=dataset_path, output_path=output_path)

    assert payload["candidate_count"] >= 1
    assert output_path.exists()
    assert payload["candidates"][0]["metadata"]["source_layer"] == "analytics"


def test_demo_enterprise_reference_sql_uses_evaluation_reference_date_windows() -> None:
    dataset_path = Path(__file__).resolve().parents[5] / "configs" / "evaluation" / "demo_enterprise_suite.json"
    payload = json.loads(dataset_path.read_text(encoding="utf-8"))
    cases = {str(item["id"]): item for item in payload["cases"]}

    recent_30_sql = " ".join(
        str(cases["enterprise_region_revenue_overview"].get("reference_sql") or "").split()
    )
    previous_month_sql = " ".join(
        str(cases["enterprise_channel_refund_ranking"].get("reference_sql") or "").split()
    )

    assert "t0.order_date >= '2026-03-14'" in recent_30_sql
    assert "t0.order_date < '2026-04-14'" in recent_30_sql
    assert cases["enterprise_channel_refund_ranking"]["reference_sql_locked"] is True
    assert "t0.refund_date >= '2026-01-22'" in previous_month_sql
    assert "t0.refund_date < '2026-04-01'" in previous_month_sql
    assert "2025-12-09" not in previous_month_sql


def test_demo_enterprise_reference_rebuild_can_skip_locked_oracles() -> None:
    assert reference_sql_rebuild_locked({"reference_sql_locked": True}) is True
    assert reference_sql_rebuild_locked({"reference_sql_locked": False}) is False
    assert reference_sql_rebuild_locked({}) is False


def test_demo_enterprise_complaint_metric_counts_text_boolean_values() -> None:
    semantic_path = Path(__file__).resolve().parents[5] / "configs" / "semantic" / "demo-enterprise-analytics.json"
    semantic = json.loads(semantic_path.read_text(encoding="utf-8"))
    metric = next(item for item in semantic["metrics"] if item["name"] == "投诉工单数")
    sqlite_path = ensure_demo_enterprise_sqlite(force_rebuild=False)

    with sqlite3.connect(sqlite_path) as conn:
        actual = conn.execute(
            f"SELECT {metric['expression']} AS complaint_count FROM vw_service_ticket_enriched"
        ).fetchone()[0]
        ticket_count = conn.execute("SELECT COUNT(*) FROM vw_service_ticket_enriched").fetchone()[0]

    assert actual == ticket_count
    assert actual > 0
