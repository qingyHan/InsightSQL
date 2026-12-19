"""semantic-models revision API 测试。

覆盖语义模型修订列表、修订详情、回滚和角色权限边界。
不覆盖语义建议生成算法本身。
"""

from __future__ import annotations

from app.main import app
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS, ANALYST_HEADERS, build_profile_fixture


def build_semantic_config(
    *, include_profit_metric: bool = False, store_synonyms: list[str] | None = None
) -> dict:
    metrics = [
        {
            "name": "营收",
            "expression": "SUM(order_amount)",
            "source_table": "sales_orders",
            "display_name": "营收",
            "synonyms": ["销售额"],
            "default_time_column": "order_date",
            "priority": 10,
        }
    ]
    if include_profit_metric:
        metrics.append(
            {
                "name": "毛利",
                "expression": "SUM(gross_profit)",
                "source_table": "sales_orders",
                "display_name": "毛利",
                "synonyms": ["毛利润"],
                "default_time_column": "order_date",
                "priority": 20,
            }
        )
    return {
        "metrics": metrics,
        "dimensions": [
            {
                "name": "门店",
                "source_table": "sales_orders",
                "column": "store_name",
                "display_name": "门店",
                "synonyms": store_synonyms or ["店铺"],
                "drilldown_to": [],
            }
        ],
        "business_terms": [],
        "time_rules": [],
        "sensitive_fields": [],
        "drilldown_rules": [],
        "role_policies": [],
        "default_entity_table": "sales_orders",
    }


def test_semantic_model_records_revision_history_and_diff_summary() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)

        create_response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={"config": build_semantic_config()},
            headers=ADMIN_HEADERS,
        )
        assert create_response.status_code == 200
        assert create_response.json()["current_revision"] == 1

        update_response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={
                "config": build_semantic_config(
                    include_profit_metric=True, store_synonyms=["店铺", "分店"]
                ),
            },
            headers=ADMIN_HEADERS,
        )
        assert update_response.status_code == 200
        assert update_response.json()["current_revision"] == 2

        revisions_response = client.get(
            f"/api/semantic-models/{datasource['id']}/revisions",
            headers=ANALYST_HEADERS,
        )
        assert revisions_response.status_code == 200
        payload = revisions_response.json()

        assert payload["current_revision"] == 2
        assert len(payload["revisions"]) == 2

        latest_revision = payload["revisions"][0]
        first_revision = payload["revisions"][1]
        assert latest_revision["revision_number"] == 2
        assert latest_revision["created_by_user_id"] == "admin-user"
        assert latest_revision["created_by_role"] == "admin"
        assert "毛利" in latest_revision["diff_summary"]["metrics"]["added"]
        assert "门店" in latest_revision["diff_summary"]["dimensions"]["updated"]
        assert first_revision["revision_number"] == 1
        assert "营收" in first_revision["diff_summary"]["metrics"]["added"]

        detail_response = client.get(
            f"/api/semantic-models/{datasource['id']}/revisions/{latest_revision['id']}",
            headers=ANALYST_HEADERS,
        )
        assert detail_response.status_code == 200
        detail = detail_response.json()
        assert detail["revision_number"] == 2
        assert detail["operation"] == "upsert"
        assert len(detail["config"]["metrics"]) == 2
        assert detail["diff_summary"]["change_count"] >= 2


def test_semantic_model_can_restore_previous_revision() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)

        create_response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={"config": build_semantic_config()},
            headers=ADMIN_HEADERS,
        )
        assert create_response.status_code == 200
        first_revision_number = create_response.json()["current_revision"]
        assert first_revision_number == 1

        update_response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={
                "config": build_semantic_config(include_profit_metric=True),
            },
            headers=ADMIN_HEADERS,
        )
        assert update_response.status_code == 200
        assert update_response.json()["current_revision"] == 2

        revisions_response = client.get(
            f"/api/semantic-models/{datasource['id']}/revisions",
            headers=ANALYST_HEADERS,
        )
        assert revisions_response.status_code == 200
        revision_payload = revisions_response.json()
        target_revision = next(
            item for item in revision_payload["revisions"] if item["revision_number"] == 1
        )

        restoration_response = client.post(
            f"/api/semantic-models/{datasource['id']}/revisions/{target_revision['id']}/restorations",
            headers=ADMIN_HEADERS,
        )
        assert restoration_response.status_code == 200
        restoration_payload = restoration_response.json()

        assert restoration_payload["current_revision"] == 3
        assert len(restoration_payload["config"]["metrics"]) == 1
        assert restoration_payload["config"]["metrics"][0]["name"] == "营收"

        current_response = client.get(
            f"/api/semantic-models/{datasource['id']}",
            headers=ANALYST_HEADERS,
        )
        assert current_response.status_code == 200
        current_payload = current_response.json()
        assert current_payload["current_revision"] == 3
        assert len(current_payload["config"]["metrics"]) == 1

        revisions_after_response = client.get(
            f"/api/semantic-models/{datasource['id']}/revisions",
            headers=ANALYST_HEADERS,
        )
        assert revisions_after_response.status_code == 200
        revisions_after = revisions_after_response.json()["revisions"]
        latest_revision = revisions_after[0]
        assert latest_revision["operation"] == "rollback"
        assert latest_revision["based_on_revision_id"] == target_revision["id"]
        assert "毛利" in latest_revision["diff_summary"]["metrics"]["removed"]


def test_semantic_revision_openapi_uses_restoration_resource_without_rollback_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/semantic-models/{datasource_id}/revisions/{revision_id}/restorations" in paths
        assert "/api/semantic-models/{datasource_id}/revisions/{revision_id}/rollback" not in paths


def test_semantic_model_rejects_missing_fields_with_issue_list() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)
        invalid_config = build_semantic_config()
        invalid_config["dimensions"][0]["column"] = "store_name_missing"
        invalid_config["role_policies"] = [
            {
                "role": "business_user",
                "user_ids": ["biz-chaoyang"],
                "filters": [{"dimension_name": "不存在维度", "operator": "=", "value": "朝阳店"}],
            }
        ]

        response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={"config": invalid_config},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 400
        payload = response.json()["detail"]
        assert payload["message"] == "语义配置校验失败"
        assert payload["issue_count"] >= 2
        issue_codes = {item["code"] for item in payload["issues"]}
        issue_paths = {item["path"] for item in payload["issues"]}
        assert "missing_column" in issue_codes
        assert "missing_filter_dimension" in issue_codes
        assert "dimensions[0].column" in issue_paths

        revisions_response = client.get(
            f"/api/semantic-models/{datasource['id']}/revisions",
            headers=ANALYST_HEADERS,
        )
        assert revisions_response.status_code == 200
        assert revisions_response.json()["revisions"] == []


def test_semantic_model_rejects_drilldown_cycle() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)
        invalid_config = build_semantic_config()
        invalid_config["dimensions"] = [
            {
                "name": "门店",
                "source_table": "sales_orders",
                "column": "store_name",
                "display_name": "门店",
                "synonyms": ["店铺"],
                "drilldown_to": ["品类"],
            },
            {
                "name": "品类",
                "source_table": "sales_orders",
                "column": "category_name",
                "display_name": "品类",
                "synonyms": ["分类"],
                "drilldown_to": ["门店"],
            },
        ]

        response = client.put(
            f"/api/semantic-models/{datasource['id']}",
            json={"config": invalid_config},
            headers=ADMIN_HEADERS,
        )
        assert response.status_code == 400
        payload = response.json()["detail"]
        assert payload["issue_count"] >= 1
        cycle_issue = next(item for item in payload["issues"] if item["code"] == "drilldown_cycle")
        assert cycle_issue["path"] == "dimensions.drilldown_to"
        assert "门店 -> 品类 -> 门店" in cycle_issue["message"]
