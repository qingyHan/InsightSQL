from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.application.datasource.metadata_profile import MetadataProfileService
from app.application.datasource.policy import datasource_data_role_from_options
from app.application.datasource.service import DatasourceService
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.datasource_schemas import (
    DatasourceCreate,
    DatasourceProfileRead,
    DatasourceRead,
    DatasourceUpdate,
    DemoBootstrapRequest,
    DemoBootstrapResponseRead,
    SchemaSnapshotRead,
)
from app.models.enums import UserRole

router = APIRouter()
service = DatasourceService()
profile_service = MetadataProfileService()


def get_datasource_service() -> DatasourceService:
    return service


def get_metadata_profile_service() -> MetadataProfileService:
    return profile_service


@router.get("", response_model=list[DatasourceRead])
def list_datasources(
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    datasource_service: DatasourceService = Depends(get_datasource_service),
) -> list[DatasourceRead]:
    payloads = [
        DatasourceRead.model_validate(item)
        for item in datasource_service.list(db, actor=context)
    ]
    if context.user_role != UserRole.BUSINESS_USER:
        return payloads
    return [
        payload.model_copy(
            update={
                "host": None,
                "port": None,
                "username": None,
                "options": (
                    {"data_role": datasource_data_role_from_options(payload.options)}
                    if "data_role" in payload.options
                    else {}
                ),
            }
        )
        for payload in payloads
    ]


@router.post("", response_model=DatasourceRead)
def create_datasource(
    payload: DatasourceCreate,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    datasource_service: DatasourceService = Depends(get_datasource_service),
) -> DatasourceRead:
    return DatasourceRead.model_validate(datasource_service.create(db, payload, actor=context))


@router.put("/{datasource_id}", response_model=DatasourceRead)
def update_datasource(
    datasource_id: str,
    payload: DatasourceUpdate,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    datasource_service: DatasourceService = Depends(get_datasource_service),
) -> DatasourceRead:
    """更新数据源字段（半补丁），仅传入的字段会覆盖。

    身份字段 ``id`` / ``db_type`` 不可改；如需改数据源类型应当走
    归档 + 重建流程。仅 ADMIN 可调用，跨租户调用返回 403。
    """
    return DatasourceRead.model_validate(
        datasource_service.update(db, datasource_id, payload, actor=context)
    )


@router.delete("/{datasource_id}", response_model=DatasourceRead)
def archive_datasource(
    datasource_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    datasource_service: DatasourceService = Depends(get_datasource_service),
) -> DatasourceRead:
    """软删除数据源：状态置 ``DatasourceStatus.ARCHIVED``。

    软删后默认列表不再返回。重复调用幂等（已 ARCHIVED 不报错）。
    仅 ADMIN 可调用，跨租户调用返回 403。
    """
    return DatasourceRead.model_validate(
        datasource_service.archive(db, datasource_id, actor=context)
    )


@router.post("/demo-enterprise-bootstrap-runs", response_model=DemoBootstrapResponseRead)
def create_demo_enterprise_bootstrap_run(
    payload: DemoBootstrapRequest,
    _: RequestContext = Depends(require_roles(UserRole.ADMIN)),
) -> DemoBootstrapResponseRead:
    from scripts.bootstrap_demo_enterprise_mysql import bootstrap_demo_enterprise_mysql
    from scripts.bootstrap_demo_enterprise_raw_mysql import bootstrap_demo_enterprise_raw_mysql

    analytics = bootstrap_demo_enterprise_mysql(force_rebuild=payload.force_rebuild)
    raw = bootstrap_demo_enterprise_raw_mysql(force_rebuild=payload.force_rebuild)
    return DemoBootstrapResponseRead.model_validate({"analytics": analytics, "raw": raw})


@router.post("/{datasource_id}/schema-sync-runs", response_model=SchemaSnapshotRead)
def create_datasource_schema_sync_run(
    datasource_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    datasource_service: DatasourceService = Depends(get_datasource_service),
) -> SchemaSnapshotRead:
    return SchemaSnapshotRead.model_validate(
        datasource_service.sync_schema(db, datasource_id, actor=context)
    )


@router.get("/{datasource_id}/profile", response_model=DatasourceProfileRead)
def get_datasource_profile(
    datasource_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    datasource_service: DatasourceService = Depends(get_datasource_service),
    metadata_profile_service: MetadataProfileService = Depends(get_metadata_profile_service),
) -> DatasourceProfileRead:
    datasource_service.get(db, datasource_id, actor=context)
    return metadata_profile_service.build_profile(db, datasource_id)
