from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator

from app.models.enums import DatasourceStatus, DatasourceType


class DatasourceBase(BaseModel):
    name: str
    db_type: DatasourceType = DatasourceType.MYSQL
    host: str | None = None
    port: int | None = None
    database_name: str
    username: str | None = None
    options: dict[str, Any] = Field(default_factory=dict)


class DatasourceCreate(DatasourceBase):
    password: str | None = None

    @field_validator("options")
    @classmethod
    def validate_options(cls, options: dict[str, Any]) -> dict[str, Any]:
        return _validate_data_role_option(options)


class DatasourceUpdate(BaseModel):
    """数据源半补丁更新载荷。

    所有字段可选；仅传入的字段会被写入。身份字段 ``id`` 与 ``db_type``
    不可改（如需改数据源类型应当走归档 + 重建流程）。密码为 None 时
    保留原密文；不为 None 时仅记录“password 被修改”于审计日志。
    """

    name: str | None = None
    host: str | None = None
    port: int | None = None
    database_name: str | None = None
    username: str | None = None
    password: str | None = None
    options: dict[str, Any] | None = None

    @field_validator("options")
    @classmethod
    def validate_options(cls, options: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if options is None else _validate_data_role_option(options)


def _validate_data_role_option(options: dict[str, Any]) -> dict[str, Any]:
    data_role = options.get("data_role")
    if data_role is None:
        return options
    normalized = str(data_role).strip().lower()
    if normalized not in {"analytics", "source"}:
        raise ValueError("options.data_role 仅支持 analytics 或 source")
    return {**options, "data_role": normalized}


class DatasourceRead(DatasourceBase):
    options: dict[str, Any] = Field(
        default_factory=dict,
        validation_alias=AliasChoices("options", "options_json"),
    )
    id: str
    tenant_id: str = "default"
    status: DatasourceStatus
    last_sync_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DemoBootstrapRequest(BaseModel):
    force_rebuild: bool = True


class DemoBootstrapItemRead(BaseModel):
    datasource_id: str
    datasource_name: str
    database_name: str
    db_type: str
    snapshot_version: int
    table_count: int
    semantic_model_id: str | None = None
    metric_count: int | None = None
    dimension_count: int | None = None


class DemoBootstrapResponseRead(BaseModel):
    analytics: DemoBootstrapItemRead
    raw: DemoBootstrapItemRead


class SchemaSnapshotRead(BaseModel):
    id: str
    datasource_id: str
    tenant_id: str = "default"
    version: int
    snapshot_json: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProfileValueStat(BaseModel):
    value: str
    count: int
    ratio: float = 0.0


class ColumnProfileRead(BaseModel):
    table_name: str
    column_name: str
    data_type: str
    nullable: bool = True
    inferred_role: str = "unknown"
    sample_size: int = 0
    non_null_count: int = 0
    null_ratio: float = 0.0
    distinct_count: int = 0
    distinct_ratio: float = 0.0
    sample_values: list[str] = Field(default_factory=list)
    top_values: list[ProfileValueStat] = Field(default_factory=list)
    numeric_summary: dict[str, float | None] = Field(default_factory=dict)
    temporal_summary: dict[str, str | None] = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)


class TableProfileRead(BaseModel):
    table_name: str
    row_count: int = 0
    sampled_row_count: int = 0
    suggested_time_column: str | None = None
    column_profiles: list[ColumnProfileRead] = Field(default_factory=list)


class DatasourceProfileRead(BaseModel):
    datasource_id: str
    snapshot_version: int | None = None
    generated_at: datetime
    table_profiles: list[TableProfileRead] = Field(default_factory=list)
