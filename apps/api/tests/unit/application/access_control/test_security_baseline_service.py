"""access-control application 安全基线测试。

覆盖 SecurityBaselineService 对只读信号、私有模式和敏感字段配置的治理判定。
不覆盖 API 下载端点和前端权限展示。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.application.access_control.security_baseline import SecurityBaselineService


def _datasource(
    *,
    db_type: str = "mysql",
    status: str = "active",
    username: str | None = "readonly_user",
    options_json: dict | None = None,
    sensitive_fields: list[dict] | None = None,
):
    semantic_model = None
    if sensitive_fields is not None:
        semantic_model = SimpleNamespace(
            config_json={
                "metrics": [],
                "dimensions": [],
                "business_terms": [],
                "time_rules": [],
                "sensitive_fields": sensitive_fields,
                "drilldown_rules": [],
                "role_policies": [],
                "default_entity_table": "sales_orders",
            }
        )
    return SimpleNamespace(
        db_type=db_type,
        status=status,
        username=username,
        options_json=options_json or {},
        semantic_model=semantic_model,
    )


def test_security_baseline_service_flags_missing_readonly_signal() -> None:
    service = SecurityBaselineService()
    payload = service.build(
        datasources=[
            _datasource(username="writer_user", sensitive_fields=[{"table": "sales_orders", "field": "customer_level", "access": "mask"}])
        ],
        access_audit_log_count=3,
        llm_policy_summary={"audited_event_count": 2, "violation_count": 0},
    )

    checks = {item["key"]: item for item in payload["checks"]}
    assert payload["summary"]["ready"] is False
    assert checks["readonly_datasource_credentials"]["status"] == "attention"
    assert checks["llm_data_egress_policy"]["status"] == "ready"


def test_security_baseline_service_accepts_private_modes_and_sensitive_fields() -> None:
    service = SecurityBaselineService()
    original_local_base_url = service.settings.local_llm_base_url
    original_local_model = service.settings.local_llm_model
    original_api_base_url = service.settings.api_base_url
    original_api_model = service.settings.api_model
    try:
        service.settings.local_llm_base_url = ""
        service.settings.local_llm_model = ""
        service.settings.api_base_url = "https://private-llm.example.com/v1"
        service.settings.api_model = "private-chat-model"
        payload = service.build(
            datasources=[
                _datasource(
                    username="readonly_user",
                    options_json={"read_only": True},
                    sensitive_fields=[
                        {
                            "table": "sales_orders",
                            "field": "customer_level",
                            "access": "mask",
                        }
                    ],
                )
            ],
            access_audit_log_count=5,
            llm_policy_summary={"audited_event_count": 4, "violation_count": 0},
        )
    finally:
        service.settings.local_llm_base_url = original_local_base_url
        service.settings.local_llm_model = original_local_model
        service.settings.api_base_url = original_api_base_url
        service.settings.api_model = original_api_model

    checks = {item["key"]: item for item in payload["checks"]}
    modes = {item["key"]: item for item in payload["deployment_modes"]}
    assert checks["readonly_datasource_credentials"]["status"] == "ready"
    assert checks["sensitive_field_governance"]["status"] == "ready"
    assert checks["audit_trace_coverage"]["status"] == "ready"
    assert checks["private_deployment_path"]["status"] == "ready"
    assert modes["remote_api_inference"]["available"] is True
    assert modes["local_private_inference"]["available"] is False
    assert payload["summary"]["private_deployment_mode_count"] == 1
    assert payload["summary"]["check_count"] == len(payload["checks"])


def test_security_baseline_treats_hybrid_auth_as_development_review() -> None:
    service = SecurityBaselineService()
    original_app_env = service.settings.app_env
    original_auth_mode = service.settings.auth_mode
    original_trust_headers = service.settings.trust_client_user_headers
    try:
        service.settings.app_env = "development"
        service.settings.auth_mode = "hybrid"
        service.settings.trust_client_user_headers = True
        payload = service.build(
            datasources=[],
            access_audit_log_count=0,
            llm_policy_summary={},
        )
    finally:
        service.settings.app_env = original_app_env
        service.settings.auth_mode = original_auth_mode
        service.settings.trust_client_user_headers = original_trust_headers

    identity_check = next(
        item for item in payload["checks"] if item["key"] == "identity_trust_boundary"
    )
    assert identity_check["status"] == "review"
    assert "正式部署" in identity_check["detail"]
