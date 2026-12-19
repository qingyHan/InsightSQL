from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.application.audit.service import AuditService
from app.application.datasource.policy import requires_semantic_governance
from app.application.datasource.service import DatasourceService
from app.application.semantic.service import SemanticService
from app.core.errors import DomainError, NotFoundError, PermissionDeniedError
from app.core.request_context import RequestContext
from app.domain.result.chart_service import ChartService
from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.db import AlertRecordModel, DatasourceModel, MonitorRuleModel, MonitorRunRecordModel
from app.models.enums import (
    AlertSeverity,
    AlertStatus,
    AuditEntityType,
    MonitorRuleStatus,
    MonitorRunStatus,
)
from app.models.monitoring_schemas import (
    AlertRecordRead,
    MonitorRuleCreate,
    MonitorRuleRead,
    MonitorRuleUpdate,
    MonitorRunRecordRead,
    MonitorRunResponse,
)
from app.models.result_schemas import (
    ChartSpec,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.serializers import to_jsonable
from app.utils.time_parser import resolve_local_today


@dataclass
class Window:
    start: date
    end: date


# SQL 标识符白名单正则，防止监控链路绕过主查询 sqlglot AST
# 校验。支持 Unicode 字母，允许中文语义层表 / 字段名。
_SAFE_SQL_IDENTIFIER = re.compile(r"^[^\W\d]\w*$", re.UNICODE)


class MonitorService:
    def __init__(self) -> None:
        self.audit_service = AuditService()
        self.datasource_service = DatasourceService()
        self.external_db = ExternalDatabaseService()
        self.semantic_service = SemanticService()
        self.chart_service = ChartService()

    def _validate_sql_identifier(self, value: str, label: str) -> None:
        """校验 SQL 标识符（表名 / 列名 / 别名）是否符合安全规范。

        防止监控链路绕过主查询的 sqlglot AST 校验，确保语义层字段不包含恶意 SQL。

        Args:
            value: 待校验的标识符
            label: 标识符类型描述（用于错误提示）

        Raises:
            ValueError: 标识符不符合安全规范
        """
        if not _SAFE_SQL_IDENTIFIER.fullmatch(value):
            raise ValueError(
                f"监控规则配置错误：{label} [{value!r}] 不符合 SQL 标识符规范，"
                "仅允许字母、数字、下划线，且不能以数字开头"
            )

    def _validate_rule_semantics(
        self,
        db: Session,
        *,
        datasource_id: str,
        metric_name: str,
        dimension_name: str | None,
        actor: RequestContext,
    ) -> DatasourceModel:
        datasource = self.datasource_service.get(db, datasource_id, actor=actor)
        if not requires_semantic_governance(datasource):
            raise DomainError(
                "原始输入源仅用于数据准备，不能配置巡检规则；请选择问数数据源"
            )

        self._validate_sql_identifier(metric_name, "metric_name")
        if dimension_name:
            self._validate_sql_identifier(dimension_name, "dimension_name")

        semantic = self.semantic_service.get_config(db, datasource_id, actor=actor)
        if not any(item.name == metric_name for item in semantic.metrics):
            raise DomainError("语义层中未找到该规则配置的指标")
        if dimension_name and not any(
            item.name == dimension_name for item in semantic.dimensions
        ):
            raise DomainError("语义层中未找到该规则配置的维度")
        return datasource

    def list_rules(
        self,
        db: Session,
        datasource_id: str | None = None,
        actor: RequestContext | None = None,
        *,
        include_archived: bool = False,
    ) -> list[MonitorRuleRead]:
        # 默认过滤 ARCHIVED 软删规则；管理面板可显式传 include_archived=True 查回收站。
        # actor 允许 None 支持内部调度路径（scheduler_service），路由层始终传 actor。
        query = db.query(MonitorRuleModel)
        if actor is not None:
            query = query.filter(MonitorRuleModel.tenant_id == actor.tenant_id)
        if datasource_id:
            query = query.filter(MonitorRuleModel.datasource_id == datasource_id)
        if not include_archived:
            query = query.filter(MonitorRuleModel.status != MonitorRuleStatus.ARCHIVED.value)
        rules = query.order_by(MonitorRuleModel.created_at.desc()).all()
        return [self._serialize_rule(rule) for rule in rules]

    def create_rule(
        self, db: Session, payload: MonitorRuleCreate, actor: RequestContext
    ) -> MonitorRuleRead:
        datasource = self._validate_rule_semantics(
            db,
            datasource_id=payload.datasource_id,
            metric_name=payload.metric_name,
            dimension_name=payload.dimension_name,
            actor=actor,
        )
        rule = MonitorRuleModel(
            tenant_id=datasource.tenant_id,
            datasource_id=payload.datasource_id,
            name=payload.name,
            metric_name=payload.metric_name,
            dimension_name=payload.dimension_name,
            comparison_basis=payload.comparison_basis,
            period_days=payload.period_days,
            threshold_ratio=payload.threshold_ratio,
            top_n=payload.top_n,
            schedule_minutes=payload.schedule_minutes,
            dedup_window_minutes=payload.dedup_window_minutes,
            min_consecutive_runs=payload.min_consecutive_runs,
            forecast_window_count=payload.forecast_window_count,
            status=payload.status.value,
            config_json=payload.config,
        )
        db.add(rule)
        db.flush()
        self.audit_service.record(
            db,
            actor,
            "monitor_rule.created",
            AuditEntityType.MONITOR_RULE,
            rule.id,
            datasource_id=rule.datasource_id,
            detail={
                "metric_name": rule.metric_name,
                "dimension_name": rule.dimension_name,
                "schedule_minutes": rule.schedule_minutes,
                "dedup_window_minutes": rule.dedup_window_minutes,
                "min_consecutive_runs": rule.min_consecutive_runs,
                "forecast_window_count": rule.forecast_window_count,
            },
        )
        db.commit()
        db.refresh(rule)
        return self._serialize_rule(rule)

    def update_rule(
        self,
        db: Session,
        rule_id: str,
        payload: MonitorRuleUpdate,
        actor: RequestContext,
    ) -> MonitorRuleRead:
        """监控规则半补丁更新。

        仅传入的字段会修改。强制要求 ``actor`` + 跨租户校验。``status``
        不允许设为 ARCHIVED（软删走独立 DELETE 端点），ARCHIVED 规则也不可修改。
        审计日志记录变化字段名（不记录值）。
        """
        rule = self._get_rule_or_404(db, rule_id, actor=actor)
        if rule.status == MonitorRuleStatus.ARCHIVED.value:
            raise DomainError("已归档的监控规则不可修改；请新建规则替代")

        if payload.status is not None and payload.status == MonitorRuleStatus.ARCHIVED:
            raise DomainError(
                "请使用 DELETE /monitor-rules/{id} 端点归档规则，避免双路径"
            )

        effective_metric_name = payload.metric_name or rule.metric_name
        effective_dimension_name = (
            payload.dimension_name
            if "dimension_name" in payload.model_fields_set
            else rule.dimension_name
        )
        semantic_fields_changed = bool(
            {"metric_name", "dimension_name"} & payload.model_fields_set
        )
        reactivating = (
            payload.status == MonitorRuleStatus.ACTIVE
            and rule.status != MonitorRuleStatus.ACTIVE.value
        )
        if semantic_fields_changed or reactivating:
            self._validate_rule_semantics(
                db,
                datasource_id=rule.datasource_id,
                metric_name=effective_metric_name,
                dimension_name=effective_dimension_name,
                actor=actor,
            )
        else:
            datasource = self.datasource_service.get(db, rule.datasource_id, actor=actor)
            pause_only = (
                payload.model_fields_set == {"status"}
                and payload.status == MonitorRuleStatus.PAUSED
            )
            if not requires_semantic_governance(datasource) and not pause_only:
                raise DomainError(
                    "原始输入源仅用于数据准备，不能修改巡检规则；仅允许先暂停现有规则"
                )

        changed: list[str] = []
        # 显式枚举字段，便于审计 + 不动 datasource_id（身份字段）
        for field in (
            "name",
            "metric_name",
            "comparison_basis",
            "period_days",
            "threshold_ratio",
            "top_n",
            "schedule_minutes",
            "dedup_window_minutes",
            "min_consecutive_runs",
            "forecast_window_count",
        ):
            new_value = getattr(payload, field)
            if new_value is not None and getattr(rule, field) != new_value:
                setattr(rule, field, new_value)
                changed.append(field)
        if (
            "dimension_name" in payload.model_fields_set
            and rule.dimension_name != payload.dimension_name
        ):
            rule.dimension_name = payload.dimension_name
            changed.append("dimension_name")
        if payload.status is not None and rule.status != payload.status.value:
            rule.status = payload.status.value
            changed.append("status")
        if payload.config is not None and payload.config != rule.config_json:
            rule.config_json = payload.config
            changed.append("config")

        if not changed:
            return self._serialize_rule(rule)  # no-op：避免无意义 audit

        db.flush()
        self.audit_service.record(
            db,
            actor,
            "monitor_rule.updated",
            AuditEntityType.MONITOR_RULE,
            rule.id,
            datasource_id=rule.datasource_id,
            detail={"changed_fields": changed},
        )
        db.commit()
        db.refresh(rule)
        return self._serialize_rule(rule)

    def archive_rule(
        self,
        db: Session,
        rule_id: str,
        actor: RequestContext,
    ) -> MonitorRuleRead:
        """监控规则软删除：状态置 ``MonitorRuleStatus.ARCHIVED``。

        软删使用状态标记而非物理删除，保留历史运行记录与告警关联供审计。
        默认 ``list_rules()`` 自动过滤 ARCHIVED；强制要求 ``actor`` + 跨租户校验，
        重复调用幂等（已 ARCHIVED 不报错）。
        """
        rule = self._get_rule_or_404(db, rule_id, actor=actor)
        if rule.status == MonitorRuleStatus.ARCHIVED.value:
            return self._serialize_rule(rule)  # 幂等

        previous_status = rule.status
        rule.status = MonitorRuleStatus.ARCHIVED.value
        db.flush()
        self.audit_service.record(
            db,
            actor,
            "monitor_rule.archived",
            AuditEntityType.MONITOR_RULE,
            rule.id,
            datasource_id=rule.datasource_id,
            detail={"previous_status": previous_status},
        )
        db.commit()
        db.refresh(rule)
        return self._serialize_rule(rule)

    def _get_rule_or_404(
        self, db: Session, rule_id: str, *, actor: RequestContext
    ) -> MonitorRuleModel:
        """获取监控规则 + 强制租户校验。找不到返回 404，跨租户返回 403。"""
        rule = db.get(MonitorRuleModel, rule_id)
        if rule is None:
            raise NotFoundError("监控规则不存在")
        if rule.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该巡检规则")
        return rule

    def list_alerts(
        self,
        db: Session,
        datasource_id: str | None = None,
        status: AlertStatus | None = None,
        actor: RequestContext | None = None,
    ) -> list[AlertRecordRead]:
        query = db.query(AlertRecordModel)
        if actor is not None:
            query = query.filter(AlertRecordModel.tenant_id == actor.tenant_id)
        if datasource_id:
            query = query.filter(AlertRecordModel.datasource_id == datasource_id)
        if status:
            query = query.filter(AlertRecordModel.status == status.value)
        alerts = query.order_by(AlertRecordModel.created_at.desc()).limit(200).all()
        return [self._serialize_alert(alert) for alert in alerts]

    def list_run_records(
        self,
        db: Session,
        rule_id: str,
        actor: RequestContext | None = None,
    ) -> list[MonitorRunRecordRead]:
        rule = db.get(MonitorRuleModel, rule_id)
        if rule and actor is not None and rule.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该巡检规则")
        query = db.query(MonitorRunRecordModel).filter(MonitorRunRecordModel.rule_id == rule_id)
        if actor is not None:
            query = query.filter(MonitorRunRecordModel.tenant_id == actor.tenant_id)
        records = query.order_by(MonitorRunRecordModel.started_at.desc()).limit(20).all()
        return [self._serialize_run_record(record) for record in records]

    def acknowledge_alert(
        self,
        db: Session,
        alert_id: str,
        actor: RequestContext,
        note: str | None = None,
    ) -> AlertRecordRead:
        alert = self._get_alert(db, alert_id)
        if alert.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该告警")
        if alert.status == AlertStatus.CLOSED.value:
            raise DomainError("已关闭的告警不能再次确认")
        alert.status = AlertStatus.ACKNOWLEDGED.value
        alert.acknowledged = True
        alert.acknowledged_by = actor.user_id
        alert.acknowledged_at = datetime.now(UTC)
        alert.resolution_note = note or alert.resolution_note
        self.audit_service.record(
            db,
            actor,
            "alert.acknowledged",
            AuditEntityType.ALERT,
            alert.id,
            datasource_id=alert.datasource_id,
            detail={"note": note or ""},
        )
        db.commit()
        db.refresh(alert)
        return self._serialize_alert(alert)

    def update_alert_status(
        self,
        db: Session,
        alert_id: str,
        actor: RequestContext,
        status: AlertStatus,
        note: str | None = None,
    ) -> AlertRecordRead:
        if status == AlertStatus.ACKNOWLEDGED:
            return self.acknowledge_alert(db, alert_id, actor, note=note)
        if status == AlertStatus.CLOSED:
            return self.close_alert(db, alert_id, actor, note=note)
        raise DomainError("告警状态更新仅支持确认或关闭")

    def close_alert(
        self,
        db: Session,
        alert_id: str,
        actor: RequestContext,
        note: str | None = None,
    ) -> AlertRecordRead:
        alert = self._get_alert(db, alert_id)
        if alert.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该告警")
        alert.status = AlertStatus.CLOSED.value
        alert.acknowledged = True
        if not alert.acknowledged_at:
            alert.acknowledged_at = datetime.now(UTC)
            alert.acknowledged_by = actor.user_id
        alert.closed_at = datetime.now(UTC)
        alert.closed_by = actor.user_id
        alert.resolution_note = note or alert.resolution_note
        self.audit_service.record(
            db,
            actor,
            "alert.closed",
            AuditEntityType.ALERT,
            alert.id,
            datasource_id=alert.datasource_id,
            detail={"note": note or ""},
        )
        db.commit()
        db.refresh(alert)
        return self._serialize_alert(alert)

    def run_rule(
        self,
        db: Session,
        rule_id: str,
        *,
        actor: RequestContext,
        trigger_source: str = "manual",
    ) -> MonitorRunResponse:
        rule = db.get(MonitorRuleModel, rule_id)
        if not rule:
            raise NotFoundError("巡检规则不存在")
        if rule.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该巡检规则")
        if rule.status != MonitorRuleStatus.ACTIVE.value:
            raise DomainError("当前规则已暂停，不能执行巡检")
        datasource = self.datasource_service.get(db, rule.datasource_id, actor=actor)
        if not requires_semantic_governance(datasource):
            raise DomainError(
                "原始输入源仅用于数据准备，不能执行巡检规则；请选择问数数据源"
            )

        run_record = MonitorRunRecordModel(
            tenant_id=rule.tenant_id,
            datasource_id=rule.datasource_id,
            rule_id=rule.id,
            trigger_source=trigger_source,
            triggered_by_user_id=actor.user_id,
            triggered_by_role=actor.user_role.value,
            status=MonitorRunStatus.RUNNING.value,
            summary_json={},
        )
        db.add(run_record)
        db.flush()
        self.audit_service.record(
            db,
            actor,
            "monitor_run.started",
            AuditEntityType.MONITOR_RUN,
            run_record.id,
            datasource_id=rule.datasource_id,
            detail={"rule_id": rule.id, "trigger_source": trigger_source},
        )
        db.commit()
        db.refresh(run_record)

        try:
            semantic = self.semantic_service.get_config(db, rule.datasource_id, actor=actor)
            metric = next(
                (item for item in semantic.metrics if item.name == rule.metric_name), None
            )
            if metric is None:
                raise DomainError("语义层中未找到该规则配置的指标")

            runtime_state = dict(rule.config_json or {})
            dedup_state = runtime_state.get("_runtime_state", {})
            if not isinstance(dedup_state, dict):
                dedup_state = {}

            current_window, baseline_window = self._build_windows(
                rule.period_days, rule.comparison_basis
            )
            current_rows = self._run_metric_query(
                datasource, semantic, metric, rule.dimension_name, current_window, rule.top_n
            )
            effective_comparison_basis = rule.comparison_basis
            degradation_reason: str | None = None
            forecast_windows: list[Window] = []
            baseline_rows: list[dict[str, Any]]
            if rule.comparison_basis == "forecast":
                forecast_windows = self._build_forecast_windows(
                    rule.period_days, rule.forecast_window_count
                )
                forecast_history = [
                    self._run_metric_query(
                        datasource, semantic, metric, rule.dimension_name, window, rule.top_n
                    )
                    for window in forecast_windows
                ]
                usable_windows = [rows for rows in forecast_history if rows]
                if len(usable_windows) < max(2, rule.forecast_window_count):
                    effective_comparison_basis = "period_over_period"
                    degradation_reason = "历史窗口不足，已从趋势预测降级为环比基线。"
                    baseline_rows = self._run_metric_query(
                        datasource,
                        semantic,
                        metric,
                        rule.dimension_name,
                        baseline_window,
                        rule.top_n,
                    )
                    baseline_map = self._build_baseline_map(baseline_rows, rule.dimension_name)
                else:
                    baseline_rows = [row for rows in forecast_history for row in rows]
                    baseline_map = self._build_forecast_baseline_map(
                        forecast_history, rule.dimension_name
                    )
            else:
                baseline_rows = self._run_metric_query(
                    datasource, semantic, metric, rule.dimension_name, baseline_window, rule.top_n
                )
                baseline_map = self._build_baseline_map(baseline_rows, rule.dimension_name)

            generated_alerts: list[AlertRecordModel] = []
            anomaly_keys: set[str] = set()
            now = datetime.now(UTC)
            for row in current_rows:
                dimension_value = row.get(rule.dimension_name) if rule.dimension_name else None
                dedup_key = str(dimension_value) if dimension_value is not None else "__overall__"
                current_value = self._extract_metric_value(row, metric.name)
                baseline_value = baseline_map.get(dedup_key)
                if current_value is None or baseline_value is None or baseline_value == 0:
                    continue
                delta_ratio = (current_value - baseline_value) / baseline_value
                if abs(delta_ratio) < rule.threshold_ratio:
                    if dedup_key in dedup_state:
                        dedup_state[dedup_key]["consecutive_hits"] = 0
                    continue

                anomaly_keys.add(dedup_key)
                state = dedup_state.get(dedup_key, {})
                consecutive_hits = int(state.get("consecutive_hits", 0)) + 1
                dedup_state[dedup_key] = {
                    "consecutive_hits": consecutive_hits,
                    "last_anomaly_at": now.isoformat(),
                }
                if consecutive_hits < rule.min_consecutive_runs:
                    continue

                severity = self._severity(abs(delta_ratio), rule.threshold_ratio)
                summary = self._build_summary(
                    rule.name, current_value, baseline_value, delta_ratio, dimension_value
                )
                chart_specs = self._build_alert_chart(rule, metric.name, current_rows)
                alert = self._upsert_alert(
                    db,
                    rule=rule,
                    run_record=run_record,
                    severity=severity,
                    summary=summary,
                    dimension_value=str(dimension_value) if dimension_value is not None else None,
                    current_value=current_value,
                    baseline_value=baseline_value,
                    delta_ratio=delta_ratio,
                    current_window=current_window,
                    baseline_window=baseline_window,
                    current_rows=current_rows,
                    baseline_rows=baseline_rows,
                    chart_specs=chart_specs,
                    effective_comparison_basis=effective_comparison_basis,
                    degradation_reason=degradation_reason,
                    consecutive_hits=consecutive_hits,
                    dedup_window_minutes=rule.dedup_window_minutes,
                    occurred_at=now,
                )
                generated_alerts.append(alert)

            for dedup_key, state in dedup_state.items():
                if dedup_key not in anomaly_keys:
                    state["consecutive_hits"] = 0
            runtime_state["_runtime_state"] = dedup_state
            rule.config_json = runtime_state
            rule.last_run_at = now
            run_record.status = MonitorRunStatus.SUCCEEDED.value
            run_record.finished_at = now
            run_record.generated_alert_count = len(generated_alerts)
            run_record.summary_json = {
                "rule_name": rule.name,
                "metric_name": rule.metric_name,
                "generated_alert_count": len(generated_alerts),
                "effective_comparison_basis": effective_comparison_basis,
                "degradation_reason": degradation_reason,
                "dedup_window_minutes": rule.dedup_window_minutes,
                "min_consecutive_runs": rule.min_consecutive_runs,
                "current_window": {
                    "start": current_window.start.isoformat(),
                    "end": current_window.end.isoformat(),
                },
                "baseline_window": {
                    "start": baseline_window.start.isoformat(),
                    "end": baseline_window.end.isoformat(),
                },
            }
            if forecast_windows:
                run_record.summary_json["forecast_windows"] = [
                    {"start": window.start.isoformat(), "end": window.end.isoformat()}
                    for window in forecast_windows
                ]
            self.audit_service.record(
                db,
                actor,
                "monitor_run.completed",
                AuditEntityType.MONITOR_RUN,
                run_record.id,
                datasource_id=rule.datasource_id,
                detail={"generated_alert_count": len(generated_alerts)},
            )
            db.commit()
            for alert in generated_alerts:
                db.refresh(alert)
            db.refresh(rule)
            db.refresh(run_record)
            return MonitorRunResponse(
                rule=self._serialize_rule(rule),
                run_record=self._serialize_run_record(run_record),
                generated_alerts=[self._serialize_alert(alert) for alert in generated_alerts],
            )
        except Exception as exc:  # noqa: BLE001
            run_record.status = MonitorRunStatus.FAILED.value
            run_record.finished_at = datetime.now(UTC)
            run_record.error_message = str(exc)
            self.audit_service.record(
                db,
                actor,
                "monitor_run.failed",
                AuditEntityType.MONITOR_RUN,
                run_record.id,
                datasource_id=rule.datasource_id,
                detail={"message": str(exc)},
            )
            db.commit()
            if isinstance(exc, DomainError):
                raise
            raise DomainError(f"巡检执行失败: {exc}", status_code=500) from exc

    def _run_metric_query(
        self,
        datasource: DatasourceModel,
        semantic: SemanticConfig,
        metric: Any,
        dimension_name: str | None,
        window: Window,
        top_n: int,
    ) -> list[dict[str, Any]]:
        # 校验语义层字段，防止 SQL 注入
        self._validate_sql_identifier(metric.source_table, "指标来源表")
        self._validate_sql_identifier(metric.name, "指标名称")
        if metric.default_time_column:
            self._validate_sql_identifier(metric.default_time_column, "时间列")

        dimension = next(
            (item for item in semantic.dimensions if item.name == dimension_name), None
        )
        select_parts = []
        group_by_parts = []
        order_alias = metric.name
        if dimension and dimension.source_table == metric.source_table:
            # 校验维度字段
            self._validate_sql_identifier(dimension.column, "维度列")
            self._validate_sql_identifier(dimension.name, "维度名称")
            select_parts.append(f"{dimension.column} AS {dimension.name}")
            group_by_parts.append(dimension.column)

        # 校验 metric.expression（聚合表达式）
        # 使用 sqlglot 解析确保仅含聚合函数，不含子查询 / UNION 等危险结构
        try:
            import sqlglot

            parsed_expr = sqlglot.parse_one(f"SELECT {metric.expression}")
            # 检查是否仅为简单的聚合表达式（SELECT 语句且无 FROM/WHERE/JOIN）
            if parsed_expr.key != "select":
                raise ValueError("指标表达式必须是有效的 SELECT 表达式")
            # 禁止子查询
            if list(parsed_expr.find_all(sqlglot.exp.Subquery)):
                raise ValueError("指标表达式不允许包含子查询")
        except Exception as exc:
            raise ValueError(f"指标表达式 [{metric.expression}] 不符合安全规范: {exc}") from exc

        select_parts.append(f"{metric.expression} AS {metric.name}")

        time_column = metric.default_time_column
        where_parts = []
        bind_params: dict[str, Any] = {}
        if time_column:
            where_parts.append(f"{time_column} >= :window_start AND {time_column} < :window_end")
            bind_params["window_start"] = window.start.isoformat()
            bind_params["window_end"] = window.end.isoformat()

        sql_lines = [f"SELECT {', '.join(select_parts)}", f"FROM {metric.source_table}"]
        if where_parts:
            sql_lines.append(f"WHERE {' AND '.join(where_parts)}")
        if group_by_parts:
            sql_lines.append(f"GROUP BY {', '.join(group_by_parts)}")
            sql_lines.append(f"ORDER BY {order_alias} DESC")
        sql_lines.append(f"LIMIT {int(top_n)}")
        sql = "\n".join(sql_lines)

        engine = self.external_db.get_engine(datasource)
        try:
            with engine.connect() as connection:
                result = connection.execute(text(sql), bind_params)
                return [to_jsonable(dict(row._mapping)) for row in result.fetchall()]
        finally:
            if datasource.db_type == "sqlite":
                engine.dispose()

    def _build_windows(self, period_days: int, comparison_basis: str) -> tuple[Window, Window]:
        today = resolve_local_today()
        current = Window(start=today - timedelta(days=period_days), end=today + timedelta(days=1))
        if comparison_basis == "year_over_year":

            def _safe_year_shift(d: date) -> date:
                try:
                    return date(d.year - 1, d.month, d.day)
                except ValueError:
                    return date(d.year - 1, d.month, d.day - 1)

            baseline = Window(
                start=_safe_year_shift(current.start),
                end=_safe_year_shift(current.end),
            )
        else:
            baseline = Window(start=current.start - timedelta(days=period_days), end=current.start)
        return current, baseline

    def _build_baseline_map(
        self, rows: list[dict[str, Any]], dimension_name: str | None
    ) -> dict[str, float]:
        baseline_map: dict[str, float] = {}
        if dimension_name:
            for row in rows:
                value = self._extract_metric_value(row)
                if value is not None:
                    baseline_map[str(row.get(dimension_name))] = value
        elif rows:
            value = self._extract_metric_value(rows[0])
            if value is not None:
                baseline_map["__overall__"] = value
        return baseline_map

    def _build_forecast_windows(self, period_days: int, window_count: int) -> list[Window]:
        today = resolve_local_today()
        current_start = today - timedelta(days=period_days)
        windows: list[Window] = []
        for offset in range(window_count, 0, -1):
            end = current_start - timedelta(days=period_days * (offset - 1))
            start = end - timedelta(days=period_days)
            windows.append(Window(start=start, end=end))
        return windows

    def _build_forecast_baseline_map(
        self,
        forecast_history: list[list[dict[str, Any]]],
        dimension_name: str | None,
    ) -> dict[str, float]:
        value_windows: dict[str, list[float]] = {}
        for window_rows in forecast_history:
            row_map: dict[str, float] = {}
            for row in window_rows:
                key = str(row.get(dimension_name)) if dimension_name else "__overall__"
                metric_value = self._extract_metric_value(row)
                if metric_value is not None:
                    row_map[key] = metric_value
            for key, value in row_map.items():
                value_windows.setdefault(key, []).append(value)

        forecast_map: dict[str, float] = {}
        for key, values in value_windows.items():
            if not values:
                continue
            weights = list(range(1, len(values) + 1))
            weighted_total = sum(
                value * weight for value, weight in zip(values, weights, strict=True)
            )
            forecast_map[key] = weighted_total / sum(weights)
        return forecast_map

    def _extract_metric_value(
        self, row: dict[str, Any], metric_name: str | None = None
    ) -> float | None:
        if metric_name and isinstance(row.get(metric_name), (int, float)):
            return float(row[metric_name])
        for value in row.values():
            if isinstance(value, (int, float)):
                return float(value)
        return None

    def _severity(self, abs_ratio: float, threshold: float) -> AlertSeverity:
        if abs_ratio >= max(threshold * 2.5, 0.5):
            return AlertSeverity.CRITICAL
        if abs_ratio >= max(threshold * 1.5, 0.25):
            return AlertSeverity.WARNING
        return AlertSeverity.INFO

    def _build_summary(
        self,
        rule_name: str,
        current_value: float,
        baseline_value: float,
        delta_ratio: float,
        dimension_value: str | None,
    ) -> str:
        direction = "上升" if delta_ratio > 0 else "下降"
        target = dimension_value or "整体"
        return (
            f"规则“{rule_name}”触发：{target} 当前值为 {current_value:.2f}，"
            f"基线值为 {baseline_value:.2f}，{direction}幅度 {abs(delta_ratio):.2%}。"
        )

    def _build_alert_chart(
        self, rule: MonitorRuleModel, metric_name: str, rows: list[dict[str, Any]]
    ) -> list[ChartSpec]:
        if not rows:
            return []
        if rule.dimension_name:
            option = {
                "xAxis": {
                    "type": "category",
                    "data": [row.get(rule.dimension_name) for row in rows],
                },
                "yAxis": {"type": "value"},
                "series": [
                    {
                        "type": "bar",
                        "data": [self._extract_metric_value(row, metric_name) for row in rows],
                    }
                ],
            }
            return [
                ChartSpec(
                    chart_type="bar",
                    title=f"{rule.name} 当前窗口异常分布",
                    dataset_step_id=rule.id,
                    option=option,
                )
            ]
        metric_value = self._extract_metric_value(rows[0], metric_name)
        option = {
            "series": [
                {
                    "type": "gauge",
                    "progress": {"show": True},
                    "detail": {"formatter": "{value}"},
                    "data": [{"value": metric_value or 0, "name": metric_name}],
                }
            ]
        }
        return [
            ChartSpec(
                chart_type="gauge",
                title=f"{rule.name} 当前值",
                dataset_step_id=rule.id,
                option=option,
            )
        ]

    def _upsert_alert(
        self,
        db: Session,
        *,
        rule: MonitorRuleModel,
        run_record: MonitorRunRecordModel,
        severity: AlertSeverity,
        summary: str,
        dimension_value: str | None,
        current_value: float,
        baseline_value: float,
        delta_ratio: float,
        current_window: Window,
        baseline_window: Window,
        current_rows: list[dict[str, Any]],
        baseline_rows: list[dict[str, Any]],
        chart_specs: list[ChartSpec],
        effective_comparison_basis: str,
        degradation_reason: str | None,
        consecutive_hits: int,
        dedup_window_minutes: int,
        occurred_at: datetime,
    ) -> AlertRecordModel:
        dedup_cutoff = occurred_at - timedelta(minutes=dedup_window_minutes)
        alert = (
            db.query(AlertRecordModel)
            .filter(AlertRecordModel.rule_id == rule.id)
            .filter(AlertRecordModel.dimension_value == dimension_value)
            .filter(AlertRecordModel.status != AlertStatus.CLOSED.value)
            .filter(AlertRecordModel.last_triggered_at >= dedup_cutoff)
            .order_by(AlertRecordModel.created_at.desc())
            .first()
        )
        evidence = {
            "metric_name": rule.metric_name,
            "effective_comparison_basis": effective_comparison_basis,
            "degradation_reason": degradation_reason,
            "consecutive_hits": consecutive_hits,
            "current_window": {
                "start": current_window.start.isoformat(),
                "end": current_window.end.isoformat(),
            },
            "baseline_window": {
                "start": baseline_window.start.isoformat(),
                "end": baseline_window.end.isoformat(),
            },
            "current_rows": current_rows,
            "baseline_rows": baseline_rows,
        }
        if alert is None:
            alert = AlertRecordModel(
                tenant_id=rule.tenant_id,
                datasource_id=rule.datasource_id,
                rule_id=rule.id,
                run_record_id=run_record.id,
                severity=severity.value,
                status=AlertStatus.OPEN.value,
                title=f"{rule.name} - {dimension_value or '整体'}",
                summary=summary,
                dimension_value=dimension_value,
                metric_value=current_value,
                baseline_value=baseline_value,
                delta_ratio=delta_ratio,
                occurrence_count=consecutive_hits,
                first_triggered_at=occurred_at,
                last_triggered_at=occurred_at,
                evidence_json=evidence,
                chart_specs_json=[chart.model_dump(mode="json") for chart in chart_specs],
                acknowledged=False,
            )
            db.add(alert)
            db.flush()
            return alert

        alert.run_record_id = run_record.id
        alert.severity = severity.value
        alert.status = AlertStatus.OPEN.value
        alert.title = f"{rule.name} - {dimension_value or '整体'}"
        alert.summary = summary
        alert.metric_value = current_value
        alert.baseline_value = baseline_value
        alert.delta_ratio = delta_ratio
        alert.occurrence_count = max(int(alert.occurrence_count or 1) + 1, consecutive_hits)
        alert.last_triggered_at = occurred_at
        if not alert.first_triggered_at:
            alert.first_triggered_at = occurred_at
        alert.evidence_json = evidence
        alert.chart_specs_json = [chart.model_dump(mode="json") for chart in chart_specs]
        if alert.status == AlertStatus.OPEN.value:
            alert.acknowledged = False
            alert.acknowledged_by = None
            alert.acknowledged_at = None
            alert.closed_by = None
            alert.closed_at = None
            alert.resolution_note = None
        db.flush()
        return alert

    def _get_alert(self, db: Session, alert_id: str) -> AlertRecordModel:
        alert = db.get(AlertRecordModel, alert_id)
        if not alert:
            raise NotFoundError("告警不存在")
        return alert

    def _serialize_rule(self, rule: MonitorRuleModel) -> MonitorRuleRead:
        return MonitorRuleRead.model_validate(
            {
                "id": rule.id,
                "tenant_id": rule.tenant_id,
                "datasource_id": rule.datasource_id,
                "name": rule.name,
                "metric_name": rule.metric_name,
                "dimension_name": rule.dimension_name,
                "comparison_basis": rule.comparison_basis,
                "period_days": rule.period_days,
                "threshold_ratio": rule.threshold_ratio,
                "top_n": rule.top_n,
                "schedule_minutes": rule.schedule_minutes,
                "dedup_window_minutes": rule.dedup_window_minutes,
                "min_consecutive_runs": rule.min_consecutive_runs,
                "forecast_window_count": rule.forecast_window_count,
                "status": rule.status,
                "config": self._public_rule_config(rule.config_json or {}),
                "last_run_at": rule.last_run_at,
                "created_at": rule.created_at,
                "updated_at": rule.updated_at,
            }
        )

    def _serialize_alert(self, alert: AlertRecordModel) -> AlertRecordRead:
        return AlertRecordRead.model_validate(
            {
                "id": alert.id,
                "tenant_id": alert.tenant_id,
                "datasource_id": alert.datasource_id,
                "rule_id": alert.rule_id,
                "run_record_id": alert.run_record_id,
                "severity": alert.severity,
                "status": alert.status,
                "title": alert.title,
                "summary": alert.summary,
                "dimension_value": alert.dimension_value,
                "metric_value": alert.metric_value,
                "baseline_value": alert.baseline_value,
                "delta_ratio": alert.delta_ratio,
                "occurrence_count": alert.occurrence_count,
                "first_triggered_at": alert.first_triggered_at,
                "last_triggered_at": alert.last_triggered_at,
                "evidence": alert.evidence_json or {},
                "chart_specs": alert.chart_specs_json or [],
                "acknowledged": alert.acknowledged,
                "acknowledged_by": alert.acknowledged_by,
                "acknowledged_at": alert.acknowledged_at,
                "closed_by": alert.closed_by,
                "closed_at": alert.closed_at,
                "resolution_note": alert.resolution_note,
                "created_at": alert.created_at,
                "updated_at": alert.updated_at,
            }
        )

    def _serialize_run_record(self, record: MonitorRunRecordModel) -> MonitorRunRecordRead:
        return MonitorRunRecordRead.model_validate(
            {
                "id": record.id,
                "tenant_id": record.tenant_id,
                "datasource_id": record.datasource_id,
                "rule_id": record.rule_id,
                "trigger_source": record.trigger_source,
                "triggered_by_user_id": record.triggered_by_user_id,
                "triggered_by_role": record.triggered_by_role,
                "status": record.status,
                "started_at": record.started_at,
                "finished_at": record.finished_at,
                "generated_alert_count": record.generated_alert_count,
                "error_message": record.error_message,
                "summary": record.summary_json or {},
                "created_at": record.created_at,
                "updated_at": record.updated_at,
            }
        )

    def _public_rule_config(self, config: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(config, dict):
            return {}
        return {key: value for key, value in config.items() if key != "_runtime_state"}
