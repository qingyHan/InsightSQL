from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    MonitorRuleStatus,
    MonitorRunStatus,
)
from app.models.result_schemas import ChartSpec


class MonitorRuleBase(BaseModel):
    datasource_id: str
    name: str
    metric_name: str
    dimension_name: str | None = None
    comparison_basis: str = "period_over_period"
    period_days: int = 30
    threshold_ratio: float = 0.15
    top_n: int = 5
    schedule_minutes: int = 60
    dedup_window_minutes: int = 180
    min_consecutive_runs: int = 1
    forecast_window_count: int = 3
    status: MonitorRuleStatus = MonitorRuleStatus.ACTIVE
    config: dict[str, Any] = Field(default_factory=dict)


class MonitorRuleCreate(MonitorRuleBase):
    pass


class MonitorRuleUpdate(BaseModel):
    """监控规则半补丁更新载荷。

    所有字段可选；仅传入的字段会被写入。``datasource_id`` 作为身份字段不可改。
    ``status`` 允许 ACTIVE ↔ PAUSED 互切（暂停 / 恢复）；不允许设为 ARCHIVED
    ——软删走独立的 DELETE 端点，避免双路径造成语义不一致。
    """

    name: str | None = None
    metric_name: str | None = None
    dimension_name: str | None = None
    comparison_basis: str | None = None
    period_days: int | None = None
    threshold_ratio: float | None = None
    top_n: int | None = None
    schedule_minutes: int | None = None
    dedup_window_minutes: int | None = None
    min_consecutive_runs: int | None = None
    forecast_window_count: int | None = None
    status: MonitorRuleStatus | None = None
    config: dict[str, Any] | None = None


class MonitorRuleRead(MonitorRuleBase):
    id: str
    tenant_id: str = "default"
    last_run_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AlertRecordRead(BaseModel):
    id: str
    tenant_id: str = "default"
    datasource_id: str
    rule_id: str
    run_record_id: str | None = None
    severity: AlertSeverity
    status: AlertStatus
    title: str
    summary: str
    dimension_value: str | None = None
    metric_value: float | None = None
    baseline_value: float | None = None
    delta_ratio: float | None = None
    occurrence_count: int = 1
    first_triggered_at: datetime | None = None
    last_triggered_at: datetime | None = None
    evidence: dict[str, Any] = Field(default_factory=dict)
    chart_specs: list[ChartSpec] = Field(default_factory=list)
    acknowledged: bool = False
    acknowledged_by: str | None = None
    acknowledged_at: datetime | None = None
    closed_by: str | None = None
    closed_at: datetime | None = None
    resolution_note: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AlertStatusUpdateRequest(BaseModel):
    status: Literal["acknowledged", "closed"]
    note: str | None = None


class MonitorRunRecordRead(BaseModel):
    id: str
    tenant_id: str = "default"
    datasource_id: str
    rule_id: str
    trigger_source: str
    triggered_by_user_id: str | None = None
    triggered_by_role: str | None = None
    status: MonitorRunStatus
    started_at: datetime
    finished_at: datetime | None = None
    generated_alert_count: int = 0
    error_message: str | None = None
    summary: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MonitorRunResponse(BaseModel):
    rule: MonitorRuleRead
    run_record: MonitorRunRecordRead
    generated_alerts: list[AlertRecordRead] = Field(default_factory=list)
