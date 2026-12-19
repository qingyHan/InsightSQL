from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.core.database import Base
from app.models.enums import (
    AlertStatus,
    ApprovalStatus,
    BackgroundTaskStatus,
    DatasourceStatus,
    MonitorRuleStatus,
    MonitorRunStatus,
    QuerySessionStatus,
)


def new_id() -> str:
    return uuid4().hex


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class TenantScopedMixin:
    tenant_id: Mapped[str] = mapped_column(String(64), default="default", index=True)


class DatasourceModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "datasources"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    db_type: Mapped[str] = mapped_column(String(32))
    host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    port: Mapped[int | None] = mapped_column(nullable=True)
    database_name: Mapped[str] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    encrypted_password: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=DatasourceStatus.PENDING.value)
    options_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    schema_snapshots: Mapped[list[SchemaSnapshotModel]] = relationship(back_populates="datasource")
    semantic_model: Mapped[SemanticModel | None] = relationship(
        back_populates="datasource", uselist=False
    )
    query_sessions: Mapped[list[QuerySessionModel]] = relationship(back_populates="datasource")
    monitor_rules: Mapped[list[MonitorRuleModel]] = relationship(back_populates="datasource")
    monitor_runs: Mapped[list[MonitorRunRecordModel]] = relationship(back_populates="datasource")
    alert_records: Mapped[list[AlertRecordModel]] = relationship(back_populates="datasource")
    audit_logs: Mapped[list[AuditLogModel]] = relationship(back_populates="datasource")


class SchemaSnapshotModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "schema_snapshots"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str] = mapped_column(ForeignKey("datasources.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column(default=1)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    datasource: Mapped[DatasourceModel] = relationship(back_populates="schema_snapshots")


class SemanticModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "semantic_models"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("datasources.id", ondelete="CASCADE"), unique=True
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    datasource: Mapped[DatasourceModel] = relationship(back_populates="semantic_model")
    revisions: Mapped[list[SemanticModelRevision]] = relationship(
        back_populates="semantic_model",
        order_by="SemanticModelRevision.revision_number",
        cascade="all, delete-orphan",
    )


class SemanticModelRevision(TenantScopedMixin, Base):
    __tablename__ = "semantic_model_revisions"
    __table_args__ = (
        UniqueConstraint(
            "semantic_model_id", "revision_number", name="uq_semantic_model_revision_number"
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    semantic_model_id: Mapped[str] = mapped_column(
        ForeignKey("semantic_models.id", ondelete="CASCADE"), index=True
    )
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("datasources.id", ondelete="CASCADE"), index=True
    )
    revision_number: Mapped[int] = mapped_column(Integer, default=1)
    operation: Mapped[str] = mapped_column(String(32), default="upsert")
    based_on_revision_id: Mapped[str | None] = mapped_column(
        ForeignKey("semantic_model_revisions.id", ondelete="SET NULL"),
        nullable=True,
    )
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    diff_summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    semantic_model: Mapped[SemanticModel] = relationship(back_populates="revisions")


class QuerySessionModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "query_sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    parent_session_id: Mapped[str | None] = mapped_column(
        ForeignKey("query_sessions.id", ondelete="SET NULL"), nullable=True
    )
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    user_role: Mapped[str] = mapped_column(String(32), default="analyst")
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("datasources.id", ondelete="CASCADE"), index=True
    )
    raw_question: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(32), default=QuerySessionStatus.CREATED.value, index=True
    )
    version: Mapped[int] = mapped_column(default=1)
    approval_status: Mapped[str] = mapped_column(String(32), default=ApprovalStatus.PENDING.value)
    understanding_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    clarification_questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="heavy"
    )
    clarification_answers: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    structured_request_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    query_plan_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    grounded_context_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    sql_draft_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    execution_result_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    chart_specs_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="heavy"
    )
    insight_report_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    follow_up_context_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict, deferred=True, deferred_group="heavy"
    )
    repair_attempts_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="heavy"
    )
    state_history_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="heavy"
    )
    audit_log_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, deferred=True, deferred_group="heavy"
    )

    datasource: Mapped[DatasourceModel] = relationship(back_populates="query_sessions")
    feedback_entries: Mapped[list[QuerySessionFeedbackModel]] = relationship(
        back_populates="session"
    )
    result_datasets: Mapped[list[QuerySessionResultDatasetModel]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="QuerySessionResultDatasetModel.dataset_index",
    )


class QuerySessionResultDatasetModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "query_session_result_datasets"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "dataset_index", name="uq_query_session_result_dataset_index"
        ),
        Index("ix_query_session_result_datasets_session_index", "session_id", "dataset_index"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("query_sessions.id", ondelete="CASCADE"), index=True
    )
    dataset_index: Mapped[int] = mapped_column(Integer, default=0)
    step_id: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(255), default="")
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    column_count: Mapped[int] = mapped_column(Integer, default=0)
    payload_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    session: Mapped[QuerySessionModel] = relationship(back_populates="result_datasets")


class SessionStateTransitionModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "session_state_transitions"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "session_version", name="uq_session_state_transition_version"
        ),
        Index("ix_session_state_transitions_session_version", "session_id", "session_version"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("query_sessions.id", ondelete="CASCADE"), index=True
    )
    session_version: Mapped[int] = mapped_column(Integer, default=1)
    from_status: Mapped[str] = mapped_column(String(32), default="")
    to_status: Mapped[str] = mapped_column(String(32), default="")
    module: Mapped[str] = mapped_column(String(64), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    actor_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class SessionRepairAttemptModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "session_repair_attempts"
    __table_args__ = (
        UniqueConstraint("session_id", "attempt_index", name="uq_session_repair_attempt_index"),
        Index("ix_session_repair_attempts_session_index", "session_id", "attempt_index"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(
        ForeignKey("query_sessions.id", ondelete="CASCADE"), index=True
    )
    attempt_index: Mapped[int] = mapped_column(Integer, default=1)
    trigger: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    strategy_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class MonitorRuleModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "monitor_rules"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str] = mapped_column(ForeignKey("datasources.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(160))
    metric_name: Mapped[str] = mapped_column(String(120))
    dimension_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    comparison_basis: Mapped[str] = mapped_column(String(64), default="period_over_period")
    period_days: Mapped[int] = mapped_column(Integer, default=30)
    threshold_ratio: Mapped[float] = mapped_column(Float, default=0.15)
    top_n: Mapped[int] = mapped_column(Integer, default=5)
    schedule_minutes: Mapped[int] = mapped_column(Integer, default=60)
    dedup_window_minutes: Mapped[int] = mapped_column(Integer, default=180)
    min_consecutive_runs: Mapped[int] = mapped_column(Integer, default=1)
    forecast_window_count: Mapped[int] = mapped_column(Integer, default=3)
    status: Mapped[str] = mapped_column(String(32), default=MonitorRuleStatus.ACTIVE.value)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    datasource: Mapped[DatasourceModel] = relationship(back_populates="monitor_rules")
    alert_records: Mapped[list[AlertRecordModel]] = relationship(back_populates="rule")
    run_records: Mapped[list[MonitorRunRecordModel]] = relationship(back_populates="rule")


class MonitorRunRecordModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "monitor_run_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str] = mapped_column(ForeignKey("datasources.id", ondelete="CASCADE"))
    rule_id: Mapped[str] = mapped_column(ForeignKey("monitor_rules.id", ondelete="CASCADE"))
    trigger_source: Mapped[str] = mapped_column(String(32), default="manual")
    triggered_by_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    triggered_by_role: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default=MonitorRunStatus.RUNNING.value)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    generated_alert_count: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    datasource: Mapped[DatasourceModel] = relationship(back_populates="monitor_runs")
    rule: Mapped[MonitorRuleModel] = relationship(back_populates="run_records")
    alert_records: Mapped[list[AlertRecordModel]] = relationship(back_populates="run_record")


class AlertRecordModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "alert_records"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str] = mapped_column(ForeignKey("datasources.id", ondelete="CASCADE"))
    rule_id: Mapped[str] = mapped_column(ForeignKey("monitor_rules.id", ondelete="CASCADE"))
    run_record_id: Mapped[str | None] = mapped_column(
        ForeignKey("monitor_run_records.id", ondelete="SET NULL"), nullable=True
    )
    severity: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default=AlertStatus.OPEN.value)
    title: Mapped[str] = mapped_column(String(255))
    summary: Mapped[str] = mapped_column(Text)
    dimension_value: Mapped[str | None] = mapped_column(String(255), nullable=True)
    metric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    baseline_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=1)
    first_triggered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_triggered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    evidence_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    chart_specs_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    acknowledged_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    datasource: Mapped[DatasourceModel] = relationship(back_populates="alert_records")
    rule: Mapped[MonitorRuleModel] = relationship(back_populates="alert_records")
    run_record: Mapped[MonitorRunRecordModel | None] = relationship(back_populates="alert_records")


class AuditLogModel(TenantScopedMixin, Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str | None] = mapped_column(
        ForeignKey("datasources.id", ondelete="SET NULL"), nullable=True
    )
    actor_user_id: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64))
    detail_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    # 全链路追踪 ID。来自 ``RequestIdMiddleware`` 注入的 ``X-Request-Id`` 上下文，
    # 让审计行能与结构化日志 / Prometheus metrics 通过同一标识反查；加索引便于
    # 按 request_id 聚合查询。已有部署通过 ensure_system_schema_integrity
    # 自动补列；增量 migration 也同步定义。
    request_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    datasource: Mapped[DatasourceModel | None] = relationship(back_populates="audit_logs")


class BackgroundTaskModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "background_tasks"
    __table_args__ = (
        Index(
            "ix_background_tasks_idempotency_lookup",
            "task_type",
            "entity_type",
            "entity_id",
            "idempotency_key",
            "status",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    task_type: Mapped[str] = mapped_column(String(64))
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(32), default=BackgroundTaskStatus.PENDING.value)
    idempotency_key: Mapped[str | None] = mapped_column(String(160), nullable=True)
    owner_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    submitted_by_user_id: Mapped[str] = mapped_column(String(64))
    submitted_by_role: Mapped[str] = mapped_column(String(32))
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class QuerySessionFeedbackModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "query_session_feedback"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("query_sessions.id", ondelete="CASCADE"))
    actor_user_id: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(32))
    feedback_type: Mapped[str] = mapped_column(String(32), default="result_quality")
    helpful: Mapped[bool] = mapped_column(Boolean, default=True)
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    ui_context_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    trace_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    session: Mapped[QuerySessionModel] = relationship(back_populates="feedback_entries")


class CorrectionRepositoryModel(TenantScopedMixin, TimestampMixin, Base):
    __tablename__ = "correction_repository"
    __table_args__ = (
        UniqueConstraint(
            "datasource_id",
            "trigger",
            "issue_signature",
            "fix_signature",
            name="uq_correction_repository_signature",
        ),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    datasource_id: Mapped[str] = mapped_column(
        ForeignKey("datasources.id", ondelete="CASCADE"), index=True
    )
    trigger: Mapped[str] = mapped_column(String(32), default="runtime", index=True)
    error_type: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    primary_category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    categories_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    issue_signature: Mapped[str] = mapped_column(String(64), index=True)
    fix_signature: Mapped[str] = mapped_column(String(64), index=True)
    strategy_text: Mapped[str] = mapped_column(Text, default="")
    usage_count: Mapped[int] = mapped_column(Integer, default=1)
    success_count: Mapped[int] = mapped_column(Integer, default=1)
    latest_session_id: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    issue_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    fix_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    sample_payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    last_applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
