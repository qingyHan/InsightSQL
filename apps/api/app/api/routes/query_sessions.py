from __future__ import annotations

import asyncio
import logging
import os
from queue import Empty

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app.api.dependencies import (
    build_request_context as _build_request_context,
)
from app.api.dependencies import (
    build_request_context_from_headers,
    require_roles,
)
from app.api.export_responses import (
    OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
    OPERATIONAL_MARKDOWN_RESPONSE,
    QUERY_SESSION_ARCHIVE_MANIFEST_RESPONSE,
    QUERY_SESSION_PDF_RESPONSE,
    attachment_response,
)
from app.application.query import (
    QueryCommandUseCases,
    QueryExportUseCases,
    QueryFeedbackUseCases,
    QueryReadUseCases,
    QuerySuggestionUseCases,
)
from app.application.query.dependencies import (
    QuerySessionEventBroker,
    get_query_session_event_broker,
)
from app.application.query_service_registry import query_service_registry
from app.application.tasks.background_task_service import (
    BackgroundTaskService,
    background_task_service,
)
from app.core.config import get_settings
from app.core.database import get_db, session_scope
from app.core.request_context import RequestContext
from app.models.enums import AuditEntityType, BackgroundTaskType, UserRole
from app.models.query_session_schemas import (
    QuerySessionApprove,
    QuerySessionBriefingRead,
    QuerySessionClarify,
    QuerySessionClose,
    QuerySessionCreate,
    QuerySessionEvidencePackRead,
    QuerySessionFeedbackCreate,
    QuerySessionFeedbackRead,
    QuerySessionFollowUpCreate,
    QuerySessionHandoffRead,
    QuerySessionRead,
    QuerySessionSummaryRead,
    QuerySuggestionRead,
)
from app.models.task_schemas import (
    QuerySessionApprovalTaskResponse,
)

router = APIRouter()
build_request_context = _build_request_context


def get_query_command_use_cases() -> QueryCommandUseCases:
    return query_service_registry.query_commands


def get_query_read_use_cases() -> QueryReadUseCases:
    return query_service_registry.query_sessions


def get_query_feedback_use_cases() -> QueryFeedbackUseCases:
    return query_service_registry.query_feedback


def get_query_suggestion_use_cases() -> QuerySuggestionUseCases:
    return query_service_registry.query_suggestions


def get_query_export_use_cases() -> QueryExportUseCases:
    return query_service_registry.query_exports


def get_background_task_service() -> BackgroundTaskService:
    return background_task_service


def get_query_event_broker() -> QuerySessionEventBroker:
    return get_query_session_event_broker()

# LLM 重型路由并发限流信号量（asyncio.Semaphore）。
# 惰性初始化：首次请求时在事件循环内创建，避免模块导入时
# loop 不存在；同时限制同时调用 LLM 的请求数上限，避免 remote provider 打靠。
_LLM_CONCURRENCY_LIMIT = int(os.getenv("LLM_CONCURRENCY_LIMIT", "8"))
_llm_semaphore: asyncio.Semaphore | None = None


def _get_llm_semaphore() -> asyncio.Semaphore:
    """惰性获取 asyncio.Semaphore，确保在事件循环启动后初始化。"""
    global _llm_semaphore  # noqa: PLW0603
    if _llm_semaphore is None:
        _llm_semaphore = asyncio.Semaphore(_LLM_CONCURRENCY_LIMIT)
    return _llm_semaphore


@router.get("", response_model=list[QuerySessionSummaryRead])
def list_sessions(
    q: str | None = Query(default=None, description="按原始问题或理解摘要模糊搜索"),
    datasource_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    include_archived: bool = Query(
        default=False,
        description="是否包含 ARCHIVED 软删会话；默认 False（回收站不参与常规列表）",
    ),
    limit: int = Query(default=100, ge=1, le=500, description="每页返回条数"),
    offset: int = Query(default=0, ge=0, description="分页偏移量"),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
) -> list[QuerySessionSummaryRead]:
    return sessions.list_sessions(
        db,
        actor=context,
        keyword=q,
        datasource_id=datasource_id,
        status=status,
        limit=limit,
        offset=offset,
        include_archived=include_archived,
    )


@router.delete("/{session_id}", response_model=QuerySessionRead)
def archive_session(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
) -> QuerySessionRead:
    """软删除查询会话：状态置 ``QuerySessionStatus.ARCHIVED``。

    软删后默认列表不再返回，物理记录保留供 GDPR 数据访问请求与审计回溯。
    业务用户只能删自己的会话；其它角色（admin/analyst）可删本租户所有会话；
    跨租户调用返回 403。重复调用幂等。
    """
    return sessions.archive_session(db, session_id, actor=context)


@router.post("", response_model=QuerySessionRead)
async def create_session(
    payload: QuerySessionCreate,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
) -> QuerySessionRead:
    # async def + await，消除 asyncio.run() 跨循环调用架构债
    async with _get_llm_semaphore():
        with session_scope() as db:
            return await commands.create_session(db, payload, actor=context)


@router.get("/suggestions", response_model=QuerySuggestionRead)
def get_query_suggestions(
    datasource_id: str | None = Query(default=None),
    q: str | None = Query(default=None, description="按标题、问题或标签过滤建议"),
    limit: int = Query(default=8, ge=1, le=20),
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    suggestions: QuerySuggestionUseCases = Depends(get_query_suggestion_use_cases),
) -> QuerySuggestionRead:
    return suggestions.build(db, actor=context, datasource_id=datasource_id, keyword=q, limit=limit)


@router.post("/{session_id}/follow-up-sessions", response_model=QuerySessionRead)
async def create_follow_up_session(
    session_id: str,
    payload: QuerySessionFollowUpCreate,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
) -> QuerySessionRead:
    async with _get_llm_semaphore():
        with session_scope() as db:
            return await commands.create_follow_up_session(
                db, session_id, payload, actor=context
            )


@router.post("/{session_id}/resumptions", response_model=QuerySessionRead)
async def create_session_resumption(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
) -> QuerySessionRead:
    async with _get_llm_semaphore():
        with session_scope() as db:
            return await commands.resume_session(db, session_id, actor=context)


@router.post("/{session_id}/clarification-responses", response_model=QuerySessionRead)
async def create_session_clarification_response(
    session_id: str,
    payload: QuerySessionClarify,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
) -> QuerySessionRead:
    async with _get_llm_semaphore():
        with session_scope() as db:
            return await commands.clarify_session(db, session_id, payload, actor=context)


@router.post("/{session_id}/approval-decisions", response_model=QuerySessionRead)
async def create_session_approval_decision(
    session_id: str,
    payload: QuerySessionApprove,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
) -> QuerySessionRead:
    async with _get_llm_semaphore():
        with session_scope() as db:
            return await commands.approve_session(db, session_id, payload, actor=context)


@router.post("/{session_id}/closures", response_model=QuerySessionRead)
def create_session_closure(
    session_id: str,
    payload: QuerySessionClose,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
) -> QuerySessionRead:
    return commands.close_session(db, session_id, payload, actor=context)


@router.post("/{session_id}/approval-tasks", response_model=QuerySessionApprovalTaskResponse)
def create_session_approval_task(
    session_id: str,
    payload: QuerySessionApprove,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    commands: QueryCommandUseCases = Depends(get_query_command_use_cases),
    task_service: BackgroundTaskService = Depends(get_background_task_service),
) -> QuerySessionApprovalTaskResponse:
    session = commands.prepare_async_approval(db, session_id, payload, actor=context)

    def job(_task_id: str) -> dict[str, str]:
        with session_scope() as task_db:
            try:
                completed_session = asyncio.run(
                    commands.execute_prepared_session(task_db, session_id, context)
                )
                return {"session_id": completed_session.id, "status": completed_session.status}
            except Exception as exc:  # noqa: BLE001
                commands.mark_async_execution_unhandled_failure(
                    task_db, session_id, actor=context, exc=exc
                )
                raise

    task = task_service.submit(
        db,
        task_type=BackgroundTaskType.QUERY_EXECUTION,
        entity_type=AuditEntityType.QUERY_SESSION,
        entity_id=session_id,
        actor=context,
        payload={"session_id": session_id},
        job=job,
        idempotency_key=f"query_execution:{session_id}:{session.version}",
    )
    return QuerySessionApprovalTaskResponse(task=task, session=session)


@router.get("/{session_id}", response_model=QuerySessionRead)
def get_session(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
) -> QuerySessionRead:
    return sessions.get_session(db, session_id, actor=context)


@router.get("/{session_id}/result", response_model=QuerySessionRead)
def get_session_result(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
) -> QuerySessionRead:
    return sessions.get_session(db, session_id, actor=context)


@router.get("/{session_id}/briefing", response_model=QuerySessionBriefingRead)
def get_session_briefing(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
) -> QuerySessionBriefingRead:
    return sessions.get_session_briefing(db, session_id, actor=context)


@router.get("/{session_id}/handoff", response_model=QuerySessionHandoffRead)
def get_session_handoff(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
) -> QuerySessionHandoffRead:
    return sessions.get_session_handoff(db, session_id, actor=context)


@router.get("/{session_id}/feedback", response_model=list[QuerySessionFeedbackRead])
def list_session_feedback(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    feedback: QueryFeedbackUseCases = Depends(get_query_feedback_use_cases),
) -> list[QuerySessionFeedbackRead]:
    return feedback.list_feedback(db, session_id, actor=context)


@router.post("/{session_id}/feedback", response_model=QuerySessionFeedbackRead)
def submit_session_feedback(
    session_id: str,
    payload: QuerySessionFeedbackCreate,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    feedback: QueryFeedbackUseCases = Depends(get_query_feedback_use_cases),
) -> QuerySessionFeedbackRead:
    return feedback.submit_feedback(db, session_id, payload, actor=context)


@router.get("/{session_id}/export/html", response_class=HTMLResponse)
def export_session_html(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    session = exports.get_session(db, session_id, actor=context)
    briefing = exports.get_session_briefing(db, session_id, actor=context)
    handoff = exports.get_session_handoff(db, session_id, actor=context)
    filename = f"insightsql-report-{session.id[:8]}.html"
    html = exports.render_session_html(session, briefing=briefing, handoff=handoff)
    return attachment_response(
        content=exports.redact_session_export_text(html),
        filename=filename,
        media_type="text/html; charset=utf-8",
    )


@router.get(
    "/{session_id}/export/pdf",
    response_class=Response,
    responses=QUERY_SESSION_PDF_RESPONSE,
)
def export_session_pdf(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    session = exports.get_session(db, session_id, actor=context)
    briefing = exports.get_session_briefing(db, session_id, actor=context)
    handoff = exports.get_session_handoff(db, session_id, actor=context)
    filename = f"insightsql-report-{session.id[:8]}.pdf"
    pdf_bytes = exports.render_session_pdf(
        session, briefing=briefing, handoff=handoff
    )
    return attachment_response(
        content=pdf_bytes,
        filename=filename,
        media_type="application/pdf",
    )


@router.get("/{session_id}/export/evidence", response_model=QuerySessionEvidencePackRead)
def export_session_evidence(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    evidence_pack = exports.export_evidence_pack(db, session_id, actor=context)
    return attachment_response(
        content=exports.render_session_export_json(
            jsonable_encoder(evidence_pack),
            compact=True,
        ),
        filename=f"insightsql-evidence-{evidence_pack.session.id[:8]}.json",
        media_type="application/json",
    )


@router.get("/{session_id}/export/handoff", response_model=QuerySessionHandoffRead)
def export_session_handoff(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    handoff = exports.get_session_handoff(db, session_id, actor=context)
    return attachment_response(
        content=exports.render_session_export_json(
            jsonable_encoder(handoff),
            compact=True,
        ),
        filename=f"insightsql-handoff-{handoff.session_id[:8]}.json",
        media_type="application/json",
    )


@router.get(
    "/{session_id}/export/briefing.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def export_session_briefing_markdown(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    briefing = exports.get_session_briefing(db, session_id, actor=context)
    markdown = exports.render_session_briefing_markdown(briefing)
    filename = f"insightsql-briefing-{briefing.session_id[:8]}.md"
    return attachment_response(
        content=exports.redact_session_export_text(markdown),
        filename=filename,
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/{session_id}/export/handoff.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def export_session_handoff_markdown(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    handoff = exports.get_session_handoff(db, session_id, actor=context)
    markdown = exports.render_session_handoff_markdown(handoff)
    filename = f"insightsql-handoff-{handoff.session_id[:8]}.md"
    return attachment_response(
        content=exports.redact_session_export_text(markdown),
        filename=filename,
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/{session_id}/export/share.md",
    response_class=Response,
    responses=OPERATIONAL_MARKDOWN_RESPONSE,
)
def export_session_share_markdown(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    session = exports.get_session(db, session_id, actor=context)
    briefing = exports.get_session_briefing(db, session_id, actor=context)
    handoff = exports.get_session_handoff(db, session_id, actor=context)
    markdown = exports.render_session_share_markdown(session, briefing, handoff)
    filename = f"insightsql-share-{session.id[:8]}.md"
    return attachment_response(
        content=exports.redact_session_export_text(markdown),
        filename=filename,
        media_type="text/markdown; charset=utf-8",
    )


@router.get(
    "/{session_id}/export/archive-manifest",
    response_class=Response,
    responses=QUERY_SESSION_ARCHIVE_MANIFEST_RESPONSE,
)
def export_session_archive_manifest(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    session = exports.get_session(db, session_id, actor=context)
    briefing = exports.get_session_briefing(db, session_id, actor=context)
    handoff = exports.get_session_handoff(db, session_id, actor=context)
    manifest = exports.build_session_archive_manifest(session, briefing, handoff)
    filename = f"insightsql-archive-manifest-{session.id[:8]}.json"
    return attachment_response(
        content=exports.render_session_export_json(manifest, indent=2),
        filename=filename,
        media_type="application/json",
    )


@router.get(
    "/{session_id}/export/archive.zip",
    response_class=Response,
    responses=OPERATIONAL_ARCHIVE_ZIP_RESPONSE,
)
def export_session_archive(
    session_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    exports: QueryExportUseCases = Depends(get_query_export_use_cases),
) -> Response:
    archive_package = exports.build_session_archive(db, session_id, actor=context)
    return attachment_response(
        content=archive_package.content,
        filename=archive_package.filename,
        media_type="application/zip",
    )


@router.websocket("/{session_id}/events")
async def stream_session_events(
    websocket: WebSocket,
    session_id: str,
    sessions: QueryReadUseCases = Depends(get_query_read_use_cases),
    event_broker: QuerySessionEventBroker = Depends(get_query_event_broker),
) -> None:
    await websocket.accept()
    try:
        context = build_request_context_from_headers(
            websocket.headers,
            session_token=websocket.cookies.get(get_settings().auth_session_cookie_name),
        )
    except HTTPException as exc:
        await websocket.send_json({"event_type": "error", "payload": {"message": str(exc.detail)}})
        await websocket.close(code=1008)
        return

    if context.user_role not in {
        UserRole.ADMIN,
        UserRole.ANALYST,
        UserRole.AUDITOR,
        UserRole.BUSINESS_USER,
    }:
        await websocket.send_json(
            {"event_type": "error", "payload": {"message": "当前角色无权访问该会话事件流"}}
        )
        await websocket.close(code=1008)
        return

    with session_scope() as db:
        try:
            session = sessions.get_session(db, session_id, actor=context)
        except HTTPException:
            await websocket.send_json(
                {"event_type": "error", "payload": {"message": "查询会话不存在或无权访问"}}
            )
            await websocket.close(code=1008)
            return
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception(
                "WebSocket 会话查询异常 session_id=%s", session_id
            )
            await websocket.send_json(
                {"event_type": "error", "payload": {"message": "服务暂时不可用"}}
            )
            await websocket.close(code=1011)
            return

    await websocket.send_json(
        {
            "event_type": "snapshot",
            "session_id": session_id,
            "payload": {
                "status": session.status,
                "state_history": session.state_history,
                "repair_attempts": session.repair_attempts,
                "understanding_trace": session.understanding_trace,
                "insight_trace": session.insight_trace,
            },
        }
    )
    subscription = event_broker.subscribe(session_id)
    idle_ticks = 0
    try:
        while True:
            try:
                event = await asyncio.to_thread(subscription.get, True, 1.0)
                await websocket.send_json(event)
                idle_ticks = 0
            except Empty:
                idle_ticks += 1
                # 每 ~30 秒发送一次心跳，防止负载均衡器/代理静默关闭空闲连接
                if idle_ticks >= 30:
                    await websocket.send_json({"event_type": "heartbeat"})
                    idle_ticks = 0
                continue
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        # 普通异常路径关闭 WebSocket，CancelledError(BaseException) 不在此处理
        await websocket.close(code=1011)
    finally:
        # 统一清理订阅，CancelledError / WebSocketDisconnect / 普通异常三条路径均覆盖
        event_broker.unsubscribe(session_id, subscription)
