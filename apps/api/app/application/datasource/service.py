from __future__ import annotations

import logging
from datetime import UTC, datetime
from time import sleep

from sqlalchemy.orm import Session

from app.application.audit.service import AuditService
from app.core.encryption import encrypt_secret
from app.core.errors import DomainError, NotFoundError, PermissionDeniedError
from app.core.request_context import RequestContext
from app.infrastructure.db.external_database import ExternalDatabaseService
from app.models.datasource_schemas import DatasourceCreate, DatasourceUpdate
from app.models.db import DatasourceModel, SchemaSnapshotModel
from app.models.enums import AuditEntityType, DatasourceStatus

logger = logging.getLogger(__name__)


class DatasourceService:
    SCHEMA_SYNC_RETRY_DELAYS_SECONDS = (0.25,)

    def __init__(self) -> None:
        self.external_db = ExternalDatabaseService()
        self.audit_service = AuditService()

    def list(
        self,
        db: Session,
        actor: RequestContext,
        *,
        include_archived: bool = False,
    ) -> list[DatasourceModel]:
        # actor 不再 Optional，租户过滤无条件应用，杜绝调用方漏传
        # actor 导致跨租户全量返回的隐患。默认过滤 ARCHIVED 软删除的数据源；
        # 管理面板可显式传 include_archived=True 查回收站。
        query = db.query(DatasourceModel).filter(DatasourceModel.tenant_id == actor.tenant_id)
        if not include_archived:
            query = query.filter(DatasourceModel.status != DatasourceStatus.ARCHIVED.value)
        return query.order_by(DatasourceModel.created_at.desc()).all()

    def get(
        self, db: Session, datasource_id: str, actor: RequestContext | None = None
    ) -> DatasourceModel:
        datasource = db.get(DatasourceModel, datasource_id)
        if not datasource:
            raise NotFoundError("数据源不存在")
        if actor is not None and datasource.tenant_id != actor.tenant_id:
            raise PermissionDeniedError("当前租户无权访问该数据源")
        return datasource

    def create(
        self,
        db: Session,
        payload: DatasourceCreate,
        actor: RequestContext | None = None,
    ) -> DatasourceModel:
        datasource = DatasourceModel(
            tenant_id=actor.tenant_id if actor else "default",
            name=payload.name,
            db_type=payload.db_type.value,
            host=payload.host,
            port=payload.port,
            database_name=payload.database_name,
            username=payload.username,
            encrypted_password=encrypt_secret(payload.password),
            status=DatasourceStatus.PENDING.value,
            options_json=payload.options,
        )
        db.add(datasource)
        db.flush()
        if actor:
            self.audit_service.record(
                db,
                actor,
                "datasource.created",
                AuditEntityType.DATASOURCE,
                datasource.id,
                datasource_id=datasource.id,
                detail={
                    "name": datasource.name,
                    "db_type": datasource.db_type,
                    "database_name": datasource.database_name,
                },
            )
        db.commit()
        db.refresh(datasource)

        try:
            self.external_db.test_connection(datasource)
            datasource.status = DatasourceStatus.ACTIVE.value
            db.commit()
            self.sync_schema(db, datasource.id, actor=actor)
        except Exception as exc:  # noqa: BLE001
            datasource.status = DatasourceStatus.FAILED.value
            message = self._exception_message(exc)
            if actor:
                self.audit_service.record(
                    db,
                    actor,
                    "datasource.connection_failed",
                    AuditEntityType.DATASOURCE,
                    datasource.id,
                    datasource_id=datasource.id,
                    detail={"message": message},
                )
            db.commit()
            raise DomainError(f"数据源连接失败: {message}") from exc

        db.refresh(datasource)
        return datasource

    def sync_schema(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext | None = None,
    ) -> SchemaSnapshotModel:
        datasource = self.get(db, datasource_id, actor=actor)
        retry_delays = tuple(self.SCHEMA_SYNC_RETRY_DELAYS_SECONDS)
        for attempt_no in range(len(retry_delays) + 1):
            try:
                snapshot = self.external_db.inspect_schema(datasource)
                break
            except Exception as exc:  # noqa: BLE001
                if attempt_no < len(retry_delays):
                    logger.warning(
                        "Datasource schema sync failed, retrying once more: datasource_id=%s attempt=%s error=%r",
                        datasource.id,
                        attempt_no + 1,
                        exc,
                    )
                    sleep(retry_delays[attempt_no])
                    continue

                datasource.status = DatasourceStatus.FAILED.value
                message = self._exception_message(exc)
                if actor:
                    self.audit_service.record(
                        db,
                        actor,
                        "datasource.sync_failed",
                        AuditEntityType.DATASOURCE,
                        datasource.id,
                        datasource_id=datasource.id,
                        detail={"message": message},
                    )
                db.commit()
                raise DomainError(f"Schema 同步失败: {message}") from exc

        latest = (
            db.query(SchemaSnapshotModel)
            .filter(SchemaSnapshotModel.datasource_id == datasource_id)
            .filter(SchemaSnapshotModel.tenant_id == datasource.tenant_id)
            .order_by(SchemaSnapshotModel.version.desc())
            .first()
        )
        version = 1 if latest is None else latest.version + 1
        model = SchemaSnapshotModel(
            tenant_id=datasource.tenant_id,
            datasource_id=datasource_id,
            version=version,
            snapshot_json=snapshot,
        )
        db.add(model)
        datasource.status = DatasourceStatus.ACTIVE.value
        datasource.last_sync_at = datetime.now(UTC)
        db.flush()
        if actor:
            self.audit_service.record(
                db,
                actor,
                "datasource.schema_synced",
                AuditEntityType.DATASOURCE,
                datasource.id,
                datasource_id=datasource.id,
                detail={
                    "snapshot_version": version,
                    "table_count": len(snapshot.get("tables", [])),
                },
            )
        db.commit()
        db.refresh(model)
        return model

    def _exception_message(self, exc: Exception) -> str:
        message = str(exc).strip()
        if message:
            return message
        repr_text = repr(exc).strip()
        if repr_text:
            return repr_text
        return exc.__class__.__name__

    def latest_snapshot(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext | None = None,
    ) -> SchemaSnapshotModel:
        datasource = self.get(db, datasource_id, actor=actor)
        snapshot = (
            db.query(SchemaSnapshotModel)
            .filter(SchemaSnapshotModel.datasource_id == datasource_id)
            .filter(SchemaSnapshotModel.tenant_id == datasource.tenant_id)
            .order_by(SchemaSnapshotModel.version.desc())
            .first()
        )
        if not snapshot:
            raise DomainError("该数据源尚未完成 schema 同步")
        return snapshot

    def update(
        self,
        db: Session,
        datasource_id: str,
        payload: DatasourceUpdate,
        actor: RequestContext,
    ) -> DatasourceModel:
        """数据源字段半补丁更新。

        仅传入的字段会修改；``password`` 为 None 时保留原密文。强制要求
        ``actor``，依赖 ``self.get`` 做跨租户校验。审计日志仅记录变化字段名（不记录值，
        敏感字段如 password 仅标记是否变更）。``db_type`` / ``id`` 作为身份字段不可改，
        若需要改类型应当走归档 + 重建流程。
        """
        datasource = self.get(db, datasource_id, actor=actor)
        if datasource.status == DatasourceStatus.ARCHIVED.value:
            raise DomainError("已归档的数据源不可修改；请先恢复或新建")

        changed: list[str] = []
        if payload.name is not None and payload.name != datasource.name:
            datasource.name = payload.name
            changed.append("name")
        if payload.host is not None and payload.host != datasource.host:
            datasource.host = payload.host
            changed.append("host")
        if payload.port is not None and payload.port != datasource.port:
            datasource.port = payload.port
            changed.append("port")
        if (
            payload.database_name is not None
            and payload.database_name != datasource.database_name
        ):
            datasource.database_name = payload.database_name
            changed.append("database_name")
        if payload.username is not None and payload.username != datasource.username:
            datasource.username = payload.username
            changed.append("username")
        if payload.password is not None:
            # 单独 path：永不与原密文比较（无法解密），任何非 None 视为更新意图。
            datasource.encrypted_password = encrypt_secret(payload.password)
            changed.append("password")
        if payload.options is not None and payload.options != datasource.options_json:
            datasource.options_json = payload.options
            changed.append("options")

        if not changed:
            return datasource  # no-op：避免无意义 audit 与 commit

        db.flush()
        self.audit_service.record(
            db,
            actor,
            "datasource.updated",
            AuditEntityType.DATASOURCE,
            datasource.id,
            datasource_id=datasource.id,
            detail={"changed_fields": changed},
        )
        db.commit()
        db.refresh(datasource)
        return datasource

    def archive(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext,
    ) -> DatasourceModel:
        """数据源软删除：状态置 ARCHIVED，审计可追溯。

        软删使用 ``DatasourceStatus.ARCHIVED`` 标记而非物理删除，避免丢失关联查询会话
        与历史审计。默认 ``list()`` 自动过滤 ARCHIVED，如需硬删可走 admin 回收站端点。
        强制要求 ``actor`` + 跨租户校验；重复调用幂等（已 ARCHIVED 不报错）。
        """
        datasource = self.get(db, datasource_id, actor=actor)
        if datasource.status == DatasourceStatus.ARCHIVED.value:
            return datasource  # 幂等：已归档无需重复

        previous_status = datasource.status
        datasource.status = DatasourceStatus.ARCHIVED.value
        db.flush()
        self.audit_service.record(
            db,
            actor,
            "datasource.archived",
            AuditEntityType.DATASOURCE,
            datasource.id,
            datasource_id=datasource.id,
            detail={"previous_status": previous_status},
        )
        db.commit()
        db.refresh(datasource)
        return datasource
