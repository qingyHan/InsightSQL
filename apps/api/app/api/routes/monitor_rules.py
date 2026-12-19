from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.application.monitoring import MonitorService
from app.application.tasks.background_task_service import background_task_service
from app.core.database import get_db, session_scope
from app.core.request_context import RequestContext
from app.models.enums import AuditEntityType, BackgroundTaskType, UserRole
from app.models.monitoring_schemas import (
    MonitorRuleCreate,
    MonitorRuleRead,
    MonitorRuleUpdate,
    MonitorRunRecordRead,
    MonitorRunResponse,
)
from app.models.task_schemas import (
    MonitorRunTaskResponse,
)

router = APIRouter()
monitor_service = MonitorService()


def get_monitor_service() -> MonitorService:
    return monitor_service


@router.get("", response_model=list[MonitorRuleRead])
def list_monitor_rules(
    datasource_id: str | None = Query(default=None),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> list[MonitorRuleRead]:
    return service.list_rules(db, datasource_id, actor=context)


@router.post("", response_model=MonitorRuleRead)
def create_monitor_rule(
    payload: MonitorRuleCreate,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> MonitorRuleRead:
    return service.create_rule(db, payload, actor=context)


@router.put("/{rule_id}", response_model=MonitorRuleRead)
def update_monitor_rule(
    rule_id: str,
    payload: MonitorRuleUpdate,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> MonitorRuleRead:
    """更新监控规则字段（半补丁），仅传入的字段会覆盖。

    身份字段 ``id`` / ``datasource_id`` 不可改；不允许通过本端点将 status
    设为 ARCHIVED，软删走独立 DELETE 端点。仅 ADMIN 可调用，跨租户返回 403。
    """
    return service.update_rule(db, rule_id, payload, actor=context)


@router.delete("/{rule_id}", response_model=MonitorRuleRead)
def archive_monitor_rule(
    rule_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> MonitorRuleRead:
    """软删除监控规则：状态置 ``MonitorRuleStatus.ARCHIVED``。

    软删后默认列表不再返回。重复调用幂等（已 ARCHIVED 不报错）。
    仅 ADMIN 可调用，跨租户调用返回 403。
    """
    return service.archive_rule(db, rule_id, actor=context)


@router.post("/{rule_id}/runs", response_model=MonitorRunResponse)
def create_monitor_rule_run(
    rule_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST)),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> MonitorRunResponse:
    return service.run_rule(db, rule_id, actor=context)


@router.post("/{rule_id}/run-tasks", response_model=MonitorRunTaskResponse)
def create_monitor_rule_run_task(
    rule_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN, UserRole.ANALYST)),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> MonitorRunTaskResponse:
    def job(_task_id: str) -> dict[str, str | int]:
        with session_scope() as task_db:
            response = service.run_rule(task_db, rule_id, actor=context, trigger_source="async")
            return {
                "rule_id": response.rule.id,
                "run_record_id": response.run_record.id,
                "generated_alert_count": response.run_record.generated_alert_count,
            }

    task = background_task_service.submit(
        db,
        task_type=BackgroundTaskType.MONITOR_RULE_RUN,
        entity_type=AuditEntityType.MONITOR_RULE,
        entity_id=rule_id,
        actor=context,
        payload={"rule_id": rule_id},
        job=job,
        idempotency_key=f"monitor_rule_run:{rule_id}",
    )
    return MonitorRunTaskResponse(task=task)


@router.get("/{rule_id}/runs", response_model=list[MonitorRunRecordRead])
def list_monitor_runs(
    rule_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    service: MonitorService = Depends(get_monitor_service),
) -> list[MonitorRunRecordRead]:
    return service.list_run_records(db, rule_id, actor=context)
