from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from sqlalchemy.orm import Session

from app.application.audit.service import AuditService
from app.application.datasource.policy import requires_semantic_governance
from app.core.errors import DomainError, NotFoundError, PermissionDeniedError
from app.core.request_context import RequestContext
from app.models.db import DatasourceModel, SchemaSnapshotModel, SemanticModel, SemanticModelRevision
from app.models.enums import AuditEntityType
from app.models.semantic_schemas import (
    SemanticConfig,
    SemanticConfigDiffRead,
    SemanticRevisionDetailRead,
    SemanticRevisionListRead,
    SemanticRevisionSummaryRead,
)


class SemanticConfigValidationError(ValueError):
    def __init__(self, issues: list[dict[str, Any]]) -> None:
        super().__init__("semantic config validation failed")
        self.issues = issues


class SemanticService:
    def __init__(self) -> None:
        self.audit_service = AuditService()

    def get_config(
        self, db: Session, datasource_id: str, actor: RequestContext | None = None
    ) -> SemanticConfig:
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        model = self._get_model(db, datasource_id, tenant_id=tenant_id)
        if not model:
            return SemanticConfig()
        return SemanticConfig.model_validate(model.config_json)

    def get_current_revision(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext | None = None,
    ) -> int | None:
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        model = self._get_model(db, datasource_id, tenant_id=tenant_id)
        if not model:
            return None
        latest_revision = self._get_latest_revision(db, model.id)
        return latest_revision.revision_number if latest_revision else None

    def upsert_config(
        self,
        db: Session,
        datasource_id: str,
        config: SemanticConfig,
        actor: RequestContext | None = None,
    ) -> SemanticModel:
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        datasource = db.get(DatasourceModel, datasource_id)
        if datasource is not None and not requires_semantic_governance(datasource):
            raise DomainError(
                "原始输入源仅用于数据准备，不能保存语义模型；请在问数数据源上配置语义层"
            )
        issues = self.validate_config(db, datasource_id, config, tenant_id=tenant_id)
        if issues:
            raise SemanticConfigValidationError(issues)
        model = self._get_model(db, datasource_id, tenant_id=tenant_id)
        payload = config.model_dump(mode="json")
        action = "semantic.updated"
        if not model:
            model = SemanticModel(
                tenant_id=tenant_id, datasource_id=datasource_id, config_json=payload
            )
            db.add(model)
            db.flush()
            action = "semantic.created"
        else:
            model.config_json = payload
            db.flush()

        revision = self._append_revision(
            db,
            model,
            payload,
            actor=actor,
            operation="upsert",
        )

        if actor:
            self.audit_service.record(
                db,
                actor,
                action,
                AuditEntityType.SEMANTIC_MODEL,
                model.id,
                datasource_id=datasource_id,
                detail={
                    "metric_count": len(payload.get("metrics", [])),
                    "dimension_count": len(payload.get("dimensions", [])),
                    "current_revision": revision.revision_number,
                    "change_count": revision.diff_summary_json.get("change_count", 0),
                },
            )
        db.commit()
        db.refresh(model)
        return model

    def list_revisions(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext | None = None,
        limit: int = 20,
    ) -> SemanticRevisionListRead:
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        model = self._get_model(db, datasource_id, tenant_id=tenant_id)
        if not model:
            return SemanticRevisionListRead(
                datasource_id=datasource_id, current_revision=None, revisions=[]
            )
        revisions = (
            db.query(SemanticModelRevision)
            .filter(SemanticModelRevision.semantic_model_id == model.id)
            .filter(SemanticModelRevision.tenant_id == tenant_id)
            .order_by(SemanticModelRevision.revision_number.desc())
            .limit(limit)
            .all()
        )
        current_revision = revisions[0].revision_number if revisions else None
        return SemanticRevisionListRead(
            datasource_id=datasource_id,
            current_revision=current_revision,
            revisions=[self.serialize_revision_summary(item) for item in revisions],
        )

    def get_revision_detail(
        self,
        db: Session,
        datasource_id: str,
        revision_id: str,
        actor: RequestContext | None = None,
    ) -> SemanticRevisionDetailRead:
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        revision = self._require_revision(db, datasource_id, revision_id, tenant_id=tenant_id)
        return self.serialize_revision_detail(revision)

    def rollback_to_revision(
        self,
        db: Session,
        datasource_id: str,
        revision_id: str,
        actor: RequestContext | None = None,
    ) -> SemanticModel:
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        datasource = db.get(DatasourceModel, datasource_id)
        if datasource is not None and not requires_semantic_governance(datasource):
            raise DomainError(
                "原始输入源仅用于数据准备，不能恢复语义模型版本；请选择问数数据源"
            )
        model = self._require_model(db, datasource_id, tenant_id=tenant_id)
        target_revision = self._require_revision(
            db, datasource_id, revision_id, tenant_id=tenant_id
        )
        target_config = SemanticConfig.model_validate(target_revision.config_json or {})
        issues = self.validate_config(db, datasource_id, target_config, tenant_id=tenant_id)
        if issues:
            raise SemanticConfigValidationError(issues)
        model.config_json = target_revision.config_json or {}
        db.flush()
        new_revision = self._append_revision(
            db,
            model,
            model.config_json or {},
            actor=actor,
            operation="rollback",
            based_on_revision_id=target_revision.id,
        )
        if actor:
            self.audit_service.record(
                db,
                actor,
                "semantic.rollback",
                AuditEntityType.SEMANTIC_MODEL,
                model.id,
                datasource_id=datasource_id,
                detail={
                    "rolled_back_to_revision": target_revision.revision_number,
                    "current_revision": new_revision.revision_number,
                    "change_count": new_revision.diff_summary_json.get("change_count", 0),
                },
            )
        db.commit()
        db.refresh(model)
        return model

    def serialize_revision_summary(
        self, revision: SemanticModelRevision
    ) -> SemanticRevisionSummaryRead:
        return SemanticRevisionSummaryRead(
            id=revision.id,
            datasource_id=revision.datasource_id,
            semantic_model_id=revision.semantic_model_id,
            revision_number=revision.revision_number,
            operation=revision.operation,
            based_on_revision_id=revision.based_on_revision_id,
            diff_summary=SemanticConfigDiffRead.model_validate(revision.diff_summary_json or {}),
            created_by_user_id=revision.created_by_user_id,
            created_by_role=revision.created_by_role,
            created_at=revision.created_at,
        )

    def serialize_revision_detail(
        self, revision: SemanticModelRevision
    ) -> SemanticRevisionDetailRead:
        summary = self.serialize_revision_summary(revision)
        return SemanticRevisionDetailRead(
            **summary.model_dump(),
            config=SemanticConfig.model_validate(revision.config_json or {}),
        )

    def validate_config(
        self,
        db: Session,
        datasource_id: str,
        config: SemanticConfig,
        *,
        tenant_id: str | None = None,
    ) -> list[dict[str, Any]]:
        snapshot_query = db.query(SchemaSnapshotModel).filter(
            SchemaSnapshotModel.datasource_id == datasource_id
        )
        if tenant_id:
            snapshot_query = snapshot_query.filter(SchemaSnapshotModel.tenant_id == tenant_id)
        snapshot = snapshot_query.order_by(SchemaSnapshotModel.version.desc()).first()
        if snapshot is None:
            return [
                {
                    "code": "schema_snapshot_missing",
                    "path": "datasource",
                    "message": "当前数据源还没有 schema 快照，无法校验语义配置。",
                    "entity_type": "datasource",
                    "entity_name": datasource_id,
                }
            ]

        tables = self._build_table_lookup(snapshot.snapshot_json)
        issues: list[dict[str, Any]] = []
        dimension_names = {item.name for item in config.dimensions}
        metric_names = {item.name for item in config.metrics}

        if (
            config.default_entity_table
            and self._resolve_table_name(tables, config.default_entity_table) is None
        ):
            issues.append(
                self._build_issue(
                    code="missing_table",
                    path="default_entity_table",
                    message=f"默认实体表 {config.default_entity_table} 不在当前 schema 快照中。",
                    entity_type="default_entity_table",
                    entity_name=config.default_entity_table,
                )
            )

        for index, metric in enumerate(config.metrics):
            resolved_table = self._resolve_table_name(tables, metric.source_table)
            if resolved_table is None:
                issues.append(
                    self._build_issue(
                        code="missing_table",
                        path=f"metrics[{index}].source_table",
                        message=f"指标 {metric.name} 引用的表 {metric.source_table} 不存在。",
                        entity_type="metric",
                        entity_name=metric.name,
                    )
                )
                continue
            if metric.default_time_column and not self._column_exists(
                tables, resolved_table, metric.default_time_column
            ):
                issues.append(
                    self._build_issue(
                        code="missing_column",
                        path=f"metrics[{index}].default_time_column",
                        message=f"指标 {metric.name} 的默认时间字段 {metric.default_time_column} 不存在于表 {resolved_table}。",
                        entity_type="metric",
                        entity_name=metric.name,
                    )
                )

        for index, dimension in enumerate(config.dimensions):
            resolved_table = self._resolve_table_name(tables, dimension.source_table)
            if resolved_table is None:
                issues.append(
                    self._build_issue(
                        code="missing_table",
                        path=f"dimensions[{index}].source_table",
                        message=f"维度 {dimension.name} 引用的表 {dimension.source_table} 不存在。",
                        entity_type="dimension",
                        entity_name=dimension.name,
                    )
                )
                continue
            if not self._column_exists(tables, resolved_table, dimension.column):
                issues.append(
                    self._build_issue(
                        code="missing_column",
                        path=f"dimensions[{index}].column",
                        message=f"维度 {dimension.name} 的字段 {dimension.column} 不存在于表 {resolved_table}。",
                        entity_type="dimension",
                        entity_name=dimension.name,
                    )
                )
            for target_index, target in enumerate(dimension.drilldown_to):
                if target not in dimension_names:
                    issues.append(
                        self._build_issue(
                            code="invalid_drilldown_target",
                            path=f"dimensions[{index}].drilldown_to[{target_index}]",
                            message=f"维度 {dimension.name} 的 drilldown 目标 {target} 未在维度列表中定义。",
                            entity_type="dimension",
                            entity_name=dimension.name,
                        )
                    )

        for cycle in self._find_drilldown_cycles(config):
            issues.append(
                self._build_issue(
                    code="drilldown_cycle",
                    path="dimensions.drilldown_to",
                    message=f"检测到 drilldown 循环依赖：{' -> '.join(cycle)}。",
                    entity_type="drilldown",
                    entity_name=cycle[0] if cycle else "unknown",
                )
            )

        for index, field in enumerate(config.sensitive_fields):
            resolved_table = self._resolve_table_name(tables, field.table)
            if resolved_table is None:
                issues.append(
                    self._build_issue(
                        code="missing_table",
                        path=f"sensitive_fields[{index}].table",
                        message=f"敏感字段策略引用的表 {field.table} 不存在。",
                        entity_type="sensitive_field",
                        entity_name=f"{field.table}.{field.field}",
                    )
                )
                continue
            if not self._column_exists(tables, resolved_table, field.field):
                issues.append(
                    self._build_issue(
                        code="missing_column",
                        path=f"sensitive_fields[{index}].field",
                        message=f"敏感字段策略引用的字段 {field.field} 不存在于表 {resolved_table}。",
                        entity_type="sensitive_field",
                        entity_name=f"{resolved_table}.{field.field}",
                    )
                )

        for policy_index, policy in enumerate(config.role_policies):
            for filter_index, filter_item in enumerate(policy.filters):
                if filter_item.dimension_name not in dimension_names:
                    issues.append(
                        self._build_issue(
                            code="missing_filter_dimension",
                            path=f"role_policies[{policy_index}].filters[{filter_index}].dimension_name",
                            message=f"角色策略 {policy.role} 引用的过滤维度 {filter_item.dimension_name} 不存在。",
                            entity_type="role_policy",
                            entity_name=policy.role,
                        )
                    )

        for index, rule in enumerate(config.drilldown_rules):
            if rule.metric_name not in metric_names:
                issues.append(
                    self._build_issue(
                        code="missing_metric",
                        path=f"drilldown_rules[{index}].metric_name",
                        message=f"下钻规则引用的指标 {rule.metric_name} 不存在。",
                        entity_type="drilldown_rule",
                        entity_name=rule.metric_name,
                    )
                )
            for dimension_index, dimension_name in enumerate(rule.dimensions):
                if dimension_name not in dimension_names:
                    issues.append(
                        self._build_issue(
                            code="missing_dimension",
                            path=f"drilldown_rules[{index}].dimensions[{dimension_index}]",
                            message=f"下钻规则引用的维度 {dimension_name} 不存在。",
                            entity_type="drilldown_rule",
                            entity_name=rule.metric_name,
                        )
                    )

        return issues

    def delete_config(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext,
    ) -> None:
        """删除语义模型（硬删，DB cascade 级联删 revisions）。

        ``SemanticModel`` 与 datasource 一对一，且 ``SemanticModelRevision`` 已设
        ``cascade="all, delete-orphan"``，因此 ``db.delete(model)`` 即可级联清理。
        强制要求 ``actor`` + tenant 校验。审计日志记录删除前的 metric / dimension
        数量便于追溯。若语义模型不存在则抛 ``NotFoundError``（FastAPI 返回 404）。
        """
        tenant_id = self._resolve_datasource_tenant_id(db, datasource_id, actor=actor)
        model = self._get_model(db, datasource_id, tenant_id=tenant_id)
        if model is None:
            raise NotFoundError("语义模型不存在")

        # 留痕快照（删除后无法再读 model.config_json）
        config = model.config_json or {}
        model_id: str = model.id
        snapshot = {
            "metric_count": len(config.get("metrics", [])),
            "dimension_count": len(config.get("dimensions", [])),
            "model_id": model_id,
        }
        db.delete(model)
        db.flush()
        self.audit_service.record(
            db,
            actor,
            "semantic.deleted",
            AuditEntityType.SEMANTIC_MODEL,
            model_id,
            datasource_id=datasource_id,
            detail=snapshot,
        )
        db.commit()

    def _get_model(
        self, db: Session, datasource_id: str, *, tenant_id: str | None = None
    ) -> SemanticModel | None:
        query = db.query(SemanticModel).filter(SemanticModel.datasource_id == datasource_id)
        if tenant_id:
            query = query.filter(SemanticModel.tenant_id == tenant_id)
        return query.first()

    def _require_model(
        self, db: Session, datasource_id: str, *, tenant_id: str | None = None
    ) -> SemanticModel:
        model = self._get_model(db, datasource_id, tenant_id=tenant_id)
        if not model:
            raise LookupError("semantic model not found")
        return model

    def _get_latest_revision(
        self,
        db: Session,
        semantic_model_id: str,
        tenant_id: str | None = None,
    ) -> SemanticModelRevision | None:
        query = db.query(SemanticModelRevision).filter(
            SemanticModelRevision.semantic_model_id == semantic_model_id
        )
        if tenant_id:
            query = query.filter(SemanticModelRevision.tenant_id == tenant_id)
        return query.order_by(SemanticModelRevision.revision_number.desc()).first()

    def _require_revision(
        self,
        db: Session,
        datasource_id: str,
        revision_id: str,
        *,
        tenant_id: str | None = None,
    ) -> SemanticModelRevision:
        query = (
            db.query(SemanticModelRevision)
            .filter(SemanticModelRevision.datasource_id == datasource_id)
            .filter(SemanticModelRevision.id == revision_id)
        )
        if tenant_id:
            query = query.filter(SemanticModelRevision.tenant_id == tenant_id)
        revision = query.first()
        if not revision:
            raise LookupError("semantic revision not found")
        return revision

    def _append_revision(
        self,
        db: Session,
        model: SemanticModel,
        payload: dict[str, Any],
        *,
        actor: RequestContext | None,
        operation: str,
        based_on_revision_id: str | None = None,
    ) -> SemanticModelRevision:
        latest_revision = self._get_latest_revision(db, model.id, tenant_id=model.tenant_id)
        previous_payload = latest_revision.config_json if latest_revision else {}
        revision = SemanticModelRevision(
            tenant_id=model.tenant_id,
            semantic_model_id=model.id,
            datasource_id=model.datasource_id,
            revision_number=(latest_revision.revision_number + 1) if latest_revision else 1,
            operation=operation,
            based_on_revision_id=based_on_revision_id,
            config_json=payload,
            diff_summary_json=self._build_diff_summary(previous_payload, payload),
            created_by_user_id=actor.user_id if actor else None,
            created_by_role=actor.user_role.value if actor else None,
        )
        db.add(revision)
        db.flush()
        return revision

    def _resolve_datasource_tenant_id(
        self,
        db: Session,
        datasource_id: str,
        *,
        actor: RequestContext | None = None,
    ) -> str | None:
        datasource = db.get(DatasourceModel, datasource_id)
        if datasource is None:
            return actor.tenant_id if actor else None
        if actor is not None and datasource.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该数据源语义层")
        return datasource.tenant_id

    def _build_diff_summary(
        self, previous: dict[str, Any] | None, current: dict[str, Any] | None
    ) -> dict[str, Any]:
        previous_payload = previous or {}
        current_payload = current or {}

        metrics = self._diff_named_collection(
            previous_payload.get("metrics"),
            current_payload.get("metrics"),
            lambda item: item.get("name"),
        )
        dimensions = self._diff_named_collection(
            previous_payload.get("dimensions"),
            current_payload.get("dimensions"),
            lambda item: item.get("name"),
        )
        business_terms = self._diff_named_collection(
            previous_payload.get("business_terms"),
            current_payload.get("business_terms"),
            lambda item: item.get("term"),
        )
        time_rules = self._diff_named_collection(
            previous_payload.get("time_rules"),
            current_payload.get("time_rules"),
            lambda item: item.get("phrase"),
        )
        sensitive_fields = self._diff_named_collection(
            previous_payload.get("sensitive_fields"),
            current_payload.get("sensitive_fields"),
            lambda item: f"{item.get('table')}.{item.get('field')}",
        )
        drilldown_rules = self._diff_named_collection(
            previous_payload.get("drilldown_rules"),
            current_payload.get("drilldown_rules"),
            lambda item: item.get("metric_name"),
        )
        role_policies = self._diff_named_collection(
            previous_payload.get("role_policies"),
            current_payload.get("role_policies"),
            self._role_policy_key,
        )

        default_entity_table_change = None
        if previous_payload.get("default_entity_table") != current_payload.get(
            "default_entity_table"
        ):
            default_entity_table_change = {
                "from": previous_payload.get("default_entity_table"),
                "to": current_payload.get("default_entity_table"),
            }

        buckets = [
            metrics,
            dimensions,
            business_terms,
            time_rules,
            sensitive_fields,
            drilldown_rules,
            role_policies,
        ]
        change_count = sum(
            len(bucket["added"]) + len(bucket["removed"]) + len(bucket["updated"])
            for bucket in buckets
        )
        if default_entity_table_change is not None:
            change_count += 1

        return {
            "metrics": metrics,
            "dimensions": dimensions,
            "business_terms": business_terms,
            "time_rules": time_rules,
            "sensitive_fields": sensitive_fields,
            "drilldown_rules": drilldown_rules,
            "role_policies": role_policies,
            "default_entity_table_change": default_entity_table_change,
            "change_count": change_count,
        }

    def _diff_named_collection(
        self,
        previous_items: list[dict[str, Any]] | None,
        current_items: list[dict[str, Any]] | None,
        key_builder: Callable[[dict[str, Any]], str | None],
    ) -> dict[str, list[str]]:
        previous_map = self._index_by_key(previous_items or [], key_builder)
        current_map = self._index_by_key(current_items or [], key_builder)

        previous_keys = set(previous_map)
        current_keys = set(current_map)

        added = sorted(current_keys - previous_keys)
        removed = sorted(previous_keys - current_keys)
        updated = sorted(
            key
            for key in (previous_keys & current_keys)
            if self._normalize_for_compare(previous_map[key])
            != self._normalize_for_compare(current_map[key])
        )
        return {"added": added, "removed": removed, "updated": updated}

    def _index_by_key(
        self,
        items: list[dict[str, Any]],
        key_builder: Callable[[dict[str, Any]], str | None],
    ) -> dict[str, dict[str, Any]]:
        indexed: dict[str, dict[str, Any]] = {}
        for index, item in enumerate(items):
            key = key_builder(item) or f"item_{index}"
            indexed[key] = item
        return indexed

    def _normalize_for_compare(self, payload: dict[str, Any]) -> str:
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def _role_policy_key(self, item: dict[str, Any]) -> str:
        role = str(item.get("role") or "unknown")
        user_ids = sorted(str(value) for value in (item.get("user_ids") or []))
        if not user_ids:
            return role
        return f"{role}:{','.join(user_ids)}"

    def _build_table_lookup(self, snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
        tables: dict[str, dict[str, Any]] = {}
        for table in snapshot.get("tables", []):
            table_name = str(table.get("name") or "")
            if not table_name:
                continue
            normalized_table = table_name.lower()
            columns = {
                str(column.get("name") or "").lower(): str(column.get("name") or "")
                for column in table.get("columns", [])
                if column.get("name")
            }
            tables[normalized_table] = {"name": table_name, "columns": columns}
        return tables

    def _resolve_table_name(self, tables: dict[str, dict[str, Any]], table_name: str) -> str | None:
        if not table_name:
            return None
        table = tables.get(table_name.lower())
        if table is None:
            return None
        return str(table["name"])

    def _column_exists(
        self, tables: dict[str, dict[str, Any]], table_name: str, column_name: str
    ) -> bool:
        table = tables.get(table_name.lower())
        if table is None:
            return False
        return column_name.lower() in table.get("columns", {})

    def _find_drilldown_cycles(self, config: SemanticConfig) -> list[list[str]]:
        graph = {item.name: list(item.drilldown_to) for item in config.dimensions}
        cycles: list[list[str]] = []
        visiting: set[str] = set()
        visited: set[str] = set()
        cycle_keys: set[tuple[str, ...]] = set()

        def dfs(node: str, path: list[str]) -> None:
            if node in visiting:
                cycle_start = path.index(node)
                cycle = path[cycle_start:] + [node]
                cycle_key = tuple(cycle)
                if cycle_key not in cycle_keys:
                    cycle_keys.add(cycle_key)
                    cycles.append(cycle)
                return
            if node in visited:
                return
            visiting.add(node)
            for neighbor in graph.get(node, []):
                if neighbor in graph:
                    dfs(neighbor, [*path, neighbor])
            visiting.remove(node)
            visited.add(node)

        for node in graph:
            dfs(node, [node])
        return cycles

    def _build_issue(
        self,
        *,
        code: str,
        path: str,
        message: str,
        entity_type: str,
        entity_name: str,
    ) -> dict[str, Any]:
        return {
            "code": code,
            "path": path,
            "message": message,
            "entity_type": entity_type,
            "entity_name": entity_name,
        }
