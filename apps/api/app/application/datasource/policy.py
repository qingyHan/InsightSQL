from __future__ import annotations

from typing import Any

from app.models.db import DatasourceModel

ANALYTICS_DATA_ROLE = "analytics"
SOURCE_DATA_ROLE = "source"


def datasource_data_role(datasource: DatasourceModel) -> str:
    options = getattr(datasource, "options_json", None)
    if not isinstance(options, dict):
        return ANALYTICS_DATA_ROLE
    role = options.get("data_role")
    if role is None:
        return ANALYTICS_DATA_ROLE
    return ANALYTICS_DATA_ROLE if str(role).strip().lower() == ANALYTICS_DATA_ROLE else SOURCE_DATA_ROLE


def requires_semantic_governance(datasource: DatasourceModel) -> bool:
    return datasource_data_role(datasource) == ANALYTICS_DATA_ROLE


def datasource_data_role_from_options(options: dict[str, Any] | None) -> str:
    if not isinstance(options, dict):
        return ANALYTICS_DATA_ROLE
    role = options.get("data_role")
    if role is None:
        return ANALYTICS_DATA_ROLE
    return ANALYTICS_DATA_ROLE if str(role).strip().lower() == ANALYTICS_DATA_ROLE else SOURCE_DATA_ROLE
