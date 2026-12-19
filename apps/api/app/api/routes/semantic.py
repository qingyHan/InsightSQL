from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import require_roles
from app.application.semantic import (
    SemanticBootstrapService,
    SemanticConfigValidationError,
    SemanticService,
    SemanticSuggestionService,
)
from app.core.database import get_db
from app.core.request_context import RequestContext
from app.models.db import SemanticModel
from app.models.enums import UserRole
from app.models.semantic_schemas import (
    SemanticBootstrapRead,
    SemanticBootstrapRequest,
    SemanticModelRead,
    SemanticModelUpdate,
    SemanticRevisionDetailRead,
    SemanticRevisionListRead,
    SemanticSuggestionRead,
)

router = APIRouter()
service = SemanticService()
suggestion_service = SemanticSuggestionService()
bootstrap_service = SemanticBootstrapService()


def get_semantic_service() -> SemanticService:
    return service


def get_semantic_suggestion_service() -> SemanticSuggestionService:
    return suggestion_service


def get_semantic_bootstrap_service() -> SemanticBootstrapService:
    return bootstrap_service


@router.get("/{datasource_id}", response_model=SemanticModelRead)
def get_semantic_model(
    datasource_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR, UserRole.BUSINESS_USER)
    ),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
) -> SemanticModelRead:
    config = semantic_service.get_config(db, datasource_id, actor=context)
    model = (
        db.query(SemanticModel)
        .filter(SemanticModel.datasource_id == datasource_id)
        .filter(SemanticModel.tenant_id == context.tenant_id)
        .first()
    )
    updated_at = model.updated_at if model else None
    current_revision = semantic_service.get_current_revision(db, datasource_id, actor=context)
    return SemanticModelRead(
        datasource_id=datasource_id,
        config=config,
        updated_at=updated_at,
        current_revision=current_revision,
    )


@router.delete("/{datasource_id}", status_code=204)
def delete_semantic_model(
    datasource_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
) -> None:
    """删除某个数据源的语义模型（硬删，DB cascade 清理所有版本）。

    ``SemanticModel`` 与数据源一对一，没有"软删"必要——直接 cascade 清掉。
    用户后续可重新 ``PUT /semantic-models/{datasource_id}`` 上传新配置。仅 ADMIN 可调用，
    跨租户调用返回 403。
    """
    semantic_service.delete_config(db, datasource_id, actor=context)
    return None


@router.put("/{datasource_id}", response_model=SemanticModelRead)
def update_semantic_model(
    datasource_id: str,
    payload: SemanticModelUpdate,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
) -> SemanticModelRead:
    try:
        model = semantic_service.upsert_config(db, datasource_id, payload.config, actor=context)
    except SemanticConfigValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "语义配置校验失败",
                "issue_count": len(exc.issues),
                "issues": exc.issues,
            },
        ) from exc
    current_revision = semantic_service.get_current_revision(db, model.datasource_id, actor=context)
    return SemanticModelRead(
        datasource_id=model.datasource_id,
        config=payload.config,
        updated_at=model.updated_at,
        current_revision=current_revision,
    )


@router.get(
    "/{datasource_id}/revisions",
    response_model=SemanticRevisionListRead,
)
def list_semantic_model_revisions(
    datasource_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
) -> SemanticRevisionListRead:
    return semantic_service.list_revisions(db, datasource_id, actor=context)


@router.get(
    "/{datasource_id}/revisions/{revision_id}",
    response_model=SemanticRevisionDetailRead,
)
def get_semantic_model_revision(
    datasource_id: str,
    revision_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
) -> SemanticRevisionDetailRead:
    try:
        return semantic_service.get_revision_detail(db, datasource_id, revision_id, actor=context)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="语义配置版本不存在") from exc


@router.post(
    "/{datasource_id}/revisions/{revision_id}/restorations",
    response_model=SemanticModelRead,
)
def create_semantic_revision_restoration(
    datasource_id: str,
    revision_id: str,
    context: RequestContext = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
) -> SemanticModelRead:
    try:
        model = semantic_service.rollback_to_revision(
            db, datasource_id, revision_id, actor=context
        )
    except SemanticConfigValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "语义配置校验失败",
                "issue_count": len(exc.issues),
                "issues": exc.issues,
            },
        ) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="语义配置版本不存在") from exc
    current_revision = semantic_service.get_current_revision(db, datasource_id, actor=context)
    return SemanticModelRead(
        datasource_id=model.datasource_id,
        config=semantic_service.get_config(db, datasource_id, actor=context),
        updated_at=model.updated_at,
        current_revision=current_revision,
    )


@router.get("/{datasource_id}/suggestions", response_model=SemanticSuggestionRead)
def get_semantic_suggestions(
    datasource_id: str,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
    suggestions: SemanticSuggestionService = Depends(get_semantic_suggestion_service),
) -> SemanticSuggestionRead:
    semantic_service.get_config(db, datasource_id, actor=context)
    return suggestions.build(db, datasource_id)


@router.post("/{datasource_id}/bootstrap-drafts", response_model=SemanticBootstrapRead)
def create_semantic_bootstrap_draft(
    datasource_id: str,
    payload: SemanticBootstrapRequest,
    context: RequestContext = Depends(
        require_roles(UserRole.ADMIN, UserRole.ANALYST, UserRole.AUDITOR)
    ),
    db: Session = Depends(get_db),
    semantic_service: SemanticService = Depends(get_semantic_service),
    bootstrap: SemanticBootstrapService = Depends(get_semantic_bootstrap_service),
) -> SemanticBootstrapRead:
    semantic_service.get_config(db, datasource_id, actor=context)
    return bootstrap.build(
        db,
        datasource_id,
        industry_template=payload.industry_template,
        dictionary_text=payload.dictionary_text,
    )
