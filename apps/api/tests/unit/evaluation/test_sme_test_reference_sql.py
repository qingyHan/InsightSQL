"""SME 评测数据集 reference SQL 与期望策略回归测试。

覆盖范围：守住 configs/evaluation/sme_test.json 中当前合成评测 oracle
与真实 query-session 运行口径的一致性，避免时间窗口、环比对比和主 step
reference 再次漂移。
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
SME_DATASET = ROOT / "configs" / "evaluation" / "sme_test.json"


def _cases_by_id() -> dict[str, dict]:
    payload = json.loads(SME_DATASET.read_text(encoding="utf-8"))
    return {str(item["id"]): item for item in payload}


def _reference_sql(case_id: str) -> str:
    return " ".join(str(_cases_by_id()[case_id].get("reference_sql") or "").split())


def test_recent_30_day_reference_sql_uses_bounded_reference_date_window() -> None:
    for case_id in [
        "category_overview",
        "repair_metric_column_typo",
        "repair_dimension_column_typo",
        "customer_segment_overview",
        "category_trend",
        "store_ranking",
    ]:
        sql = _reference_sql(case_id)

        assert "t0.order_date >= '2026-03-14'" in sql
        assert "t0.order_date < '2026-04-14'" in sql


def test_profit_clarification_reference_sql_follows_clarified_time_range() -> None:
    sql = _reference_sql("profit_clarification")

    assert "t0.order_date >= '2026-03-01'" in sql
    assert "t0.order_date < '2026-04-01'" in sql


def test_profit_clarification_expected_strategy_matches_comparison_execution() -> None:
    case = _cases_by_id()["profit_clarification"]

    assert case["expected"]["strategy"] == "multi_step"


def test_store_decline_reference_sql_compares_current_and_previous_periods() -> None:
    sql = _reference_sql("sales_store_comparison")

    assert "2026-03-01" in sql
    assert "2026-04-01" in sql
    assert "2026-02-01" in sql
    assert "上月营收" in sql
    assert "营收变化" in sql
    assert "营收 < 上月营收" in sql
    assert "ORDER BY 营收变化 ASC" in sql
    assert "LIMIT 1" in sql


def test_channel_reason_reference_sql_covers_main_step_result() -> None:
    case = _cases_by_id()["channel_reason"]
    sql = _reference_sql("channel_reason")

    assert case.get("reference_step_id") == "main"
    assert "SUM(t0.order_amount) AS 营收" in sql
    assert "t0.order_date >= '2026-03-01'" in sql
    assert "t0.order_date < '2026-04-01'" in sql
    assert "GROUP BY t0.store_name" in sql
