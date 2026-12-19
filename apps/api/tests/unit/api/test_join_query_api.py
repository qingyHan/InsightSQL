"""join query API 测试。

覆盖多表 join 查询会话从数据源、语义层到执行结果的 API 主链路。
不覆盖 SQL 编译器所有 join 策略分支。
"""

from uuid import uuid4

from app.main import app
from tests.utils.client import TestClient
from tests.utils.join_demo_db import seed_sqlite_join_demo
from tests.utils.runtime_paths import TEST_RUNTIME_DIR

BUSINESS_USER_HEADERS = {"X-User-Id": "biz-chaoyang", "X-User-Role": "business_user"}
OTHER_BUSINESS_USER_HEADERS = {"X-User-Id": "biz-haidian", "X-User-Role": "business_user"}


def build_join_fixture(client: TestClient, role_policies: list[dict] | None = None) -> dict:
    temp_dir = TEST_RUNTIME_DIR
    business_db_path = seed_sqlite_join_demo(temp_dir / f"join-demo-{uuid4().hex}.sqlite")

    datasource = client.post(
        "/api/datasources",
        json={
            "name": f"join-test-{uuid4().hex[:8]}",
            "db_type": "sqlite",
            "database_name": str(business_db_path),
        },
    ).json()

    semantic_response = client.put(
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
                        "source_table": "dim_stores",
                        "column": "store_name",
                        "display_name": "门店",
                        "synonyms": ["店铺"],
                        "drilldown_to": [],
                    },
                    {
                        "name": "客户等级",
                        "source_table": "dim_customers",
                        "column": "customer_level",
                        "display_name": "客户等级",
                        "synonyms": ["会员等级"],
                        "drilldown_to": [],
                    },
                ],
                "business_terms": [],
                "time_rules": [],
                "sensitive_fields": [],
                "drilldown_rules": [],
                "role_policies": role_policies or [],
                "default_entity_table": "sales_orders",
            },
        },
    )
    assert semantic_response.status_code == 200
    return datasource


def test_query_session_executes_join_for_related_dimension() -> None:
    with TestClient(app) as client:
        datasource = build_join_fixture(client)
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
        )
        assert session_response.status_code == 200
        session = session_response.json()
        sql = session["sql_draft"]["steps"][0]["sql"]
        assert "LEFT JOIN dim_stores" in sql
        assert "store_name AS 门店" in sql

        approve_response = client.post(f"/api/query-sessions/{session['id']}/approval-decisions", json={"approved": True})
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] > 0
        assert "门店" in dataset["columns"]
        store_names = {row["门店"] for row in dataset["rows"]}
        assert "朝阳店" in store_names
        assert "海淀店" in store_names


def test_business_user_role_scope_limits_join_results_and_session_access() -> None:
    with TestClient(app) as client:
        datasource = build_join_fixture(
            client,
            role_policies=[
                {
                    "role": "business_user",
                    "user_ids": ["biz-chaoyang"],
                    "description": "朝阳店业务用户仅可查看本门店数据",
                    "filters": [{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
                }
            ],
        )
        session_response = client.post(
            "/api/query-sessions",
            json={"datasource_id": datasource["id"], "question": "上个月各门店营收怎么样"},
            headers=BUSINESS_USER_HEADERS,
        )
        assert session_response.status_code == 200
        session = session_response.json()
        assert session["user_id"] == "biz-chaoyang"
        assert session["structured_request"]["scoped_filters"]
        assert any(filter_item["dimension_name"] == "门店" for filter_item in session["structured_request"]["scoped_filters"])
        assert any(event["action"] == "role_scope_applied" for event in session["audit_log"])
        sql = session["sql_draft"]["steps"][0]["sql"]
        assert "INNER JOIN dim_stores" in sql
        assert "store_name = :f_" in sql or "store_name = '朝阳店'" in sql

        approve_response = client.post(
            f"/api/query-sessions/{session['id']}/approval-decisions",
            json={"approved": True},
            headers=BUSINESS_USER_HEADERS,
        )
        assert approve_response.status_code == 200
        approved_session = approve_response.json()
        assert approved_session["status"] == "completed"
        dataset = approved_session["execution_result"]["datasets"][0]
        assert dataset["row_count"] > 0
        assert {row["门店"] for row in dataset["rows"]} == {"朝阳店"}

        own_list_response = client.get("/api/query-sessions", headers=BUSINESS_USER_HEADERS)
        assert own_list_response.status_code == 200
        own_session_ids = {item["id"] for item in own_list_response.json()}
        assert session["id"] in own_session_ids

        other_list_response = client.get("/api/query-sessions", headers=OTHER_BUSINESS_USER_HEADERS)
        assert other_list_response.status_code == 200
        assert session["id"] not in {item["id"] for item in other_list_response.json()}

        forbidden_response = client.get(f"/api/query-sessions/{session['id']}", headers=OTHER_BUSINESS_USER_HEADERS)
        assert forbidden_response.status_code == 403
