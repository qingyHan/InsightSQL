"""datasource profile API 测试。

覆盖数据源字段画像端点在 demo 数据库上的 profile 生成和返回结构。
不覆盖所有数据库方言的 profile 采样细节。
"""

from app.main import app
from tests.utils.client import TestClient
from tests.utils.demo_db import ADMIN_HEADERS, ANALYST_HEADERS, build_profile_fixture


def test_datasource_profile_identifies_time_dimension_and_measure() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)
        response = client.get(f"/api/datasources/{datasource['id']}/profile", headers=ANALYST_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        assert payload["datasource_id"] == datasource["id"]
        assert payload["table_profiles"][0]["row_count"] == 16
        columns = {
            item["column_name"]: item
            for item in payload["table_profiles"][0]["column_profiles"]
        }
        assert columns["order_date"]["inferred_role"] == "time"
        assert columns["store_name"]["inferred_role"] == "dimension"
        assert columns["order_amount"]["inferred_role"] == "measure"
        assert columns["store_name"]["top_values"]


def test_semantic_suggestions_skip_existing_metric_and_dimension() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)
        save_response = client.put(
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
                    "role_policies": [],
                    "default_entity_table": "sales_orders",
                },
            },
            headers=ADMIN_HEADERS,
        )
        assert save_response.status_code == 200

        response = client.get(f"/api/semantic-models/{datasource['id']}/suggestions", headers=ANALYST_HEADERS)
        assert response.status_code == 200
        payload = response.json()

        metric_names = {item["name"] for item in payload["metric_suggestions"]}
        dimension_names = {item["name"] for item in payload["dimension_suggestions"]}

        assert "营收" not in metric_names
        assert "门店" not in dimension_names
        assert "毛利" in metric_names
        assert "品类" in dimension_names
        assert payload["suggested_config"]["default_entity_table"] == "sales_orders"
        assert payload["profile_summary"]["metric_suggestion_count"] >= 1


def test_semantic_bootstrap_draft_merges_template_and_dictionary_hints() -> None:
    with TestClient(app) as client:
        datasource = build_profile_fixture(client)
        response = client.post(
            f"/api/semantic-models/{datasource['id']}/bootstrap-drafts",
            json={
                "industry_template": "ecommerce",
                "dictionary_text": "\n".join(
                    [
                        "table,column,label,role,synonyms",
                        "sales_orders,customer_level,客户分层,dimension,会员等级|客户等级",
                        "sales_orders,order_amount,支付金额,metric,成交额|实付金额",
                    ]
                ),
            },
            headers=ANALYST_HEADERS,
        )
        assert response.status_code == 200
        payload = response.json()

        metric_names = {item["name"] for item in payload["suggested_config"]["metrics"]}
        dimension_names = {item["name"] for item in payload["suggested_config"]["dimensions"]}

        assert payload["industry_template"] == "ecommerce"
        assert payload["industry_template_label"] == "电商"
        assert "支付金额" in metric_names or "GMV" in metric_names
        assert "客户分层" in dimension_names
        assert len(payload["starter_questions"]) >= 2
        assert any(item["title"] == "渠道投放复盘" for item in payload["analysis_templates"])
        assert any(item["target"] == "workbench" for item in payload["recommended_actions"])
        assert payload["readiness_summary"]["industry_template_applied"] is True
        assert payload["readiness_summary"]["dictionary_entry_count"] >= 2
        assert payload["readiness_summary"]["starter_question_count"] >= 2
        assert payload["readiness_summary"]["ready_for_first_query"] is True


def test_semantic_bootstrap_draft_openapi_uses_draft_resource_without_bootstrap_alias() -> None:
    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200
        paths = set(response.json().get("paths", {}))
        assert "/api/semantic-models/{datasource_id}/bootstrap-drafts" in paths
        assert "/api/semantic-models/{datasource_id}/bootstrap" not in paths
