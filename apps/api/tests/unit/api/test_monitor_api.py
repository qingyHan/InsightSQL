"""monitor-rules API 测试。

覆盖监控规则 CRUD、同步运行、后台运行任务、告警生成和 OpenAPI 命名守卫。
不覆盖调度器周期触发的长时间运行行为。
"""

import time
from uuid import uuid4

from app.main import app
from tests.utils.client import TestClient
from tests.utils.demo_db import seed_sqlite_demo
from tests.utils.runtime_paths import TEST_RUNTIME_DIR


def prepare_monitoring_fixture(client: TestClient, *, rule_overrides: dict | None = None) -> tuple[dict, dict]:
    temp_dir = TEST_RUNTIME_DIR
    business_db_path = seed_sqlite_demo(temp_dir / f"retail-demo-{uuid4().hex}.sqlite")

    datasource = client.post(
        "/api/datasources",
        json={
            "name": f"monitor-test-{uuid4().hex[:8]}",
            "db_type": "sqlite",
            "database_name": str(business_db_path),
        },
    ).json()

    client.put(
        f"/api/semantic-models/{datasource['id']}",
        json={
            "config": {
                "metrics": [
                    {
                        "name": "营收",
                        "expression": "SUM(order_amount)",
                        "source_table": "sales_orders",
                        "display_name": "营收",
                        "synonyms": ["销售额"],
                        "default_time_column": "order_date",
                        "priority": 10,
                    }
                ],
                "dimensions": [
                    {
                        "name": "门店",
                        "source_table": "sales_orders",
                        "column": "store_name",
                        "display_name": "门店",
                        "synonyms": ["店铺"],
                        "drilldown_to": [],
                    }
                ],
                "business_terms": [],
                "time_rules": [],
                "sensitive_fields": [],
                "drilldown_rules": [],
                "default_entity_table": "sales_orders",
            },
        },
    )

    rule_payload = {
        "datasource_id": datasource["id"],
        "name": "门店营收异常监控",
        "metric_name": "营收",
        "dimension_name": "门店",
        "comparison_basis": "period_over_period",
        "period_days": 30,
        "threshold_ratio": 0.01,
        "top_n": 5,
        "schedule_minutes": 60,
        "dedup_window_minutes": 180,
        "min_consecutive_runs": 1,
        "forecast_window_count": 3,
        "status": "active",
        "config": {},
    }
    if rule_overrides:
        rule_payload.update(rule_overrides)

    rule = client.post(
        "/api/monitor-rules",
        json=rule_payload,
    ).json()

    return datasource, rule


def _monitor_rule_payload(datasource_id: str, **overrides: object) -> dict:
    payload = {
        "datasource_id": datasource_id,
        "name": "门店营收异常监控",
        "metric_name": "营收",
        "dimension_name": "门店",
        "comparison_basis": "period_over_period",
        "period_days": 30,
        "threshold_ratio": 0.01,
        "top_n": 5,
        "schedule_minutes": 60,
        "dedup_window_minutes": 180,
        "min_consecutive_runs": 1,
        "forecast_window_count": 3,
        "status": "active",
        "config": {},
    }
    payload.update(overrides)
    return payload


def test_monitor_rule_creation_rejects_unknown_semantic_entities() -> None:
    with TestClient(app) as client:
        datasource, _ = prepare_monitoring_fixture(client)

        missing_metric = client.post(
            "/api/monitor-rules",
            json=_monitor_rule_payload(datasource["id"], metric_name="不存在指标"),
        )
        assert missing_metric.status_code == 400, missing_metric.text
        assert "未找到该规则配置的指标" in missing_metric.json()["detail"]

        missing_dimension = client.post(
            "/api/monitor-rules",
            json=_monitor_rule_payload(datasource["id"], dimension_name="不存在维度"),
        )
        assert missing_dimension.status_code == 400, missing_dimension.text
        assert "未找到该规则配置的维度" in missing_dimension.json()["detail"]


def test_monitor_rule_update_revalidates_semantics_and_can_clear_dimension() -> None:
    with TestClient(app) as client:
        _, rule = prepare_monitoring_fixture(client)

        missing_metric = client.put(
            f"/api/monitor-rules/{rule['id']}",
            json={"metric_name": "不存在指标"},
        )
        assert missing_metric.status_code == 400, missing_metric.text
        assert "未找到该规则配置的指标" in missing_metric.json()["detail"]

        missing_dimension = client.put(
            f"/api/monitor-rules/{rule['id']}",
            json={"dimension_name": "不存在维度"},
        )
        assert missing_dimension.status_code == 400, missing_dimension.text
        assert "未找到该规则配置的维度" in missing_dimension.json()["detail"]

        cleared_dimension = client.put(
            f"/api/monitor-rules/{rule['id']}",
            json={"dimension_name": None},
        )
        assert cleared_dimension.status_code == 200, cleared_dimension.text
        assert cleared_dimension.json()["dimension_name"] is None


def test_source_datasource_rejects_semantic_updates_and_monitor_rules() -> None:
    with TestClient(app) as client:
        datasource, rule = prepare_monitoring_fixture(client)
        semantic = client.get(f"/api/semantic-models/{datasource['id']}").json()["config"]
        role_response = client.put(
            f"/api/datasources/{datasource['id']}",
            json={"options": {"data_role": "source"}},
        )
        assert role_response.status_code == 200, role_response.text

        semantic_response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={"config": semantic},
        )
        assert semantic_response.status_code == 400, semantic_response.text
        assert "原始输入源仅用于数据准备" in semantic_response.json()["detail"]

        monitor_response = client.post(
            "/api/monitor-rules",
            json=_monitor_rule_payload(datasource["id"]),
        )
        assert monitor_response.status_code == 400, monitor_response.text
        assert "原始输入源仅用于数据准备" in monitor_response.json()["detail"]

        update_response = client.put(
            f"/api/monitor-rules/{rule['id']}",
            json={"name": "不应允许更新"},
        )
        assert update_response.status_code == 400, update_response.text
        assert "原始输入源仅用于数据准备" in update_response.json()["detail"]

        pause_response = client.put(
            f"/api/monitor-rules/{rule['id']}",
            json={"status": "paused"},
        )
        assert pause_response.status_code == 200, pause_response.text
        assert pause_response.json()["status"] == "paused"


def test_monitor_rule_run_generates_alert() -> None:
    with TestClient(app) as client:
        _, rule = prepare_monitoring_fixture(client)
        response = client.post(f"/api/monitor-rules/{rule['id']}/runs")
        assert response.status_code == 200
        payload = response.json()
        assert payload["rule"]["name"] == "门店营收异常监控"
        assert payload["run_record"]["status"] == "succeeded"
        assert isinstance(payload["generated_alerts"], list)

        runs_response = client.get(f"/api/monitor-rules/{rule['id']}/runs")
        assert runs_response.status_code == 200
        assert runs_response.json()[0]["status"] == "succeeded"


def test_alert_actions_are_audited() -> None:
    with TestClient(app) as client:
        datasource, rule = prepare_monitoring_fixture(client)
        run_response = client.post(f"/api/monitor-rules/{rule['id']}/runs")
        assert run_response.status_code == 200
        generated_alerts = run_response.json()["generated_alerts"]
        assert generated_alerts
        alert = generated_alerts[0]

        acknowledge_response = client.put(
            f"/api/alerts/{alert['id']}/status",
            json={"status": "acknowledged", "note": "已通知区域经理核查"},
        )
        assert acknowledge_response.status_code == 200
        assert acknowledge_response.json()["status"] == "acknowledged"

        close_response = client.put(
            f"/api/alerts/{alert['id']}/status",
            json={"status": "closed", "note": "确认促销投放导致波动"},
        )
        assert close_response.status_code == 200
        closed_alert = close_response.json()
        assert closed_alert["status"] == "closed"
        assert closed_alert["closed_by"] == "demo-admin"

        audit_response = client.get(f"/api/audit/logs?datasource_id={datasource['id']}")
        assert audit_response.status_code == 200
        actions = [item["action"] for item in audit_response.json()]
        assert "monitor_run.completed" in actions
        assert "alert.acknowledged" in actions
        assert "alert.closed" in actions


def test_monitor_rule_deduplicates_and_merges_consecutive_alerts() -> None:
    with TestClient(app) as client:
        _, rule = prepare_monitoring_fixture(
            client,
            rule_overrides={
                "min_consecutive_runs": 2,
                "dedup_window_minutes": 180,
            },
        )

        first_run = client.post(f"/api/monitor-rules/{rule['id']}/runs")
        assert first_run.status_code == 200
        assert first_run.json()["generated_alerts"] == []
        assert first_run.json()["run_record"]["summary"]["generated_alert_count"] == 0

        second_run = client.post(f"/api/monitor-rules/{rule['id']}/runs")
        assert second_run.status_code == 200
        generated_alerts = second_run.json()["generated_alerts"]
        assert generated_alerts
        alert_id = generated_alerts[0]["id"]
        assert generated_alerts[0]["occurrence_count"] == 2

        alerts_after_second_response = client.get("/api/alerts")
        assert alerts_after_second_response.status_code == 200
        alerts_after_second = [item for item in alerts_after_second_response.json() if item["rule_id"] == rule["id"]]

        third_run = client.post(f"/api/monitor-rules/{rule['id']}/runs")
        assert third_run.status_code == 200
        merged_alert = third_run.json()["generated_alerts"][0]
        assert merged_alert["id"] == alert_id
        assert merged_alert["occurrence_count"] >= 3

        alerts_response = client.get("/api/alerts")
        assert alerts_response.status_code == 200
        alerts = [item for item in alerts_response.json() if item["rule_id"] == rule["id"]]
        assert len(alerts) == len(alerts_after_second)


def test_monitor_rule_forecast_degrades_when_history_is_insufficient() -> None:
    with TestClient(app) as client:
        _, rule = prepare_monitoring_fixture(
            client,
            rule_overrides={
                "comparison_basis": "forecast",
                "forecast_window_count": 6,
            },
        )

        response = client.post(f"/api/monitor-rules/{rule['id']}/runs")
        assert response.status_code == 200
        payload = response.json()
        assert payload["run_record"]["summary"]["effective_comparison_basis"] == "period_over_period"
        assert "降级" in payload["run_record"]["summary"]["degradation_reason"]
        if payload["generated_alerts"]:
            alert = payload["generated_alerts"][0]
            assert alert["evidence"]["effective_comparison_basis"] == "period_over_period"
            assert "降级" in alert["evidence"]["degradation_reason"]


def test_monitor_rule_can_run_async() -> None:
    with TestClient(app) as client:
        _, rule = prepare_monitoring_fixture(client)
        response = client.post(f"/api/monitor-rules/{rule['id']}/run-tasks")
        assert response.status_code == 200
        task_id = response.json()["task"]["id"]

        final_task = None
        for _ in range(40):
            task_response = client.get(f"/api/tasks/{task_id}")
            assert task_response.status_code == 200
            final_task = task_response.json()
            if final_task["status"] in {"succeeded", "failed"}:
                break
            time.sleep(0.05)

        assert final_task is not None
        assert final_task["status"] == "succeeded"
        assert final_task["result"]["rule_id"] == rule["id"]

        alerts_response = client.get("/api/alerts")
        assert alerts_response.status_code == 200


def test_monitor_rule_openapi_uses_run_task_path_without_async_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/monitor-rules/{rule_id}/runs" in paths
        assert "/api/monitor-rules/{rule_id}/run" not in paths
        assert "/api/monitor-rules/{rule_id}/run-tasks" in paths
        assert "/api/monitor-rules/{rule_id}/run-async" not in paths


def test_alert_openapi_uses_status_resource_without_action_aliases() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/alerts/{alert_id}/status" in paths
        assert "/api/alerts/{alert_id}/acknowledge" not in paths
        assert "/api/alerts/{alert_id}/close" not in paths
