from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.request_context import RequestContext
from app.models.db import QuerySessionModel
from app.models.enums import UserRole
from app.models.query_session_schemas import (
    QuerySuggestionItemRead,
    QuerySuggestionRead,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)

if TYPE_CHECKING:
    from app.application.semantic.service import SemanticService


class QuerySuggestionService:
    """Build deterministic query starters from semantic config and recent sessions."""

    def __init__(self, semantic_service: SemanticService) -> None:
        self.semantic_service = semantic_service

    def build(
        self,
        db: Session,
        *,
        actor: RequestContext,
        datasource_id: str | None,
        keyword: str | None = None,
        limit: int = 8,
    ) -> QuerySuggestionRead:
        limit = max(1, min(limit, 20))
        normalized_keyword = self._normalize(keyword)
        suggestions: list[QuerySuggestionItemRead] = []

        if datasource_id:
            semantic = self.semantic_service.get_config(db, datasource_id, actor=actor)
            suggestions.extend(self._semantic_templates(datasource_id, semantic))
        else:
            suggestions.extend(self._generic_templates())

        suggestions.extend(
            self._recent_session_templates(
                db,
                actor=actor,
                datasource_id=datasource_id,
                keyword=normalized_keyword,
                limit=limit,
            )
        )
        suggestions = self._deduplicate(suggestions)
        if normalized_keyword:
            suggestions = [
                item
                for item in suggestions
                if normalized_keyword in self._normalize(item.question)
                or normalized_keyword in self._normalize(item.title)
                or any(normalized_keyword in self._normalize(tag) for tag in item.tags)
            ]

        return QuerySuggestionRead(
            datasource_id=datasource_id,
            query=keyword,
            generated_at=datetime.now(UTC),
            suggestions=suggestions[:limit],
            boundaries=[
                "当前建议为启发式补全，不会触发 LLM 调用或 SQL 生成。",
                "语义模板只依据当前语义层配置生成，不能替代正式 schema grounding。",
                "历史会话建议会遵守业务用户的本人会话边界。",
            ],
        )

    def _semantic_templates(
        self, datasource_id: str, semantic: SemanticConfig
    ) -> list[QuerySuggestionItemRead]:
        metrics = sorted(semantic.metrics, key=lambda item: (item.priority, item.name))[:4]
        dimensions = semantic.dimensions[:4]
        suggestions: list[QuerySuggestionItemRead] = []
        for metric in metrics:
            metric_name = metric.display_name or metric.name
            suggestions.append(
                QuerySuggestionItemRead(
                    id=f"semantic.metric.{metric.name}.trend",
                    title=f"{metric_name}趋势",
                    question=f"最近30天{metric_name}趋势怎么样？",
                    source="semantic_template",
                    reason=f"来自语义指标 {metric.name}",
                    datasource_id=datasource_id,
                    confidence=0.78,
                    tags=["趋势", metric_name],
                )
            )
            for dimension in dimensions[:2]:
                dimension_name = dimension.display_name or dimension.name
                suggestions.append(
                    QuerySuggestionItemRead(
                        id=f"semantic.metric.{metric.name}.by.{dimension.name}",
                        title=f"按{dimension_name}看{metric_name}",
                        question=f"最近30天按{dimension_name}看{metric_name}排名如何？",
                        source="semantic_template",
                        reason=f"组合语义指标 {metric.name} 与维度 {dimension.name}",
                        datasource_id=datasource_id,
                        confidence=0.82,
                        tags=["排名", metric_name, dimension_name],
                    )
                )
                suggestions.append(
                    QuerySuggestionItemRead(
                        id=f"semantic.metric.{metric.name}.drop.{dimension.name}",
                        title=f"{dimension_name}{metric_name}下滑",
                        question=f"上个月哪些{dimension_name}的{metric_name}下滑最明显？",
                        source="semantic_template",
                        reason=f"组合语义指标 {metric.name} 与维度 {dimension.name} 的异常排查模板",
                        datasource_id=datasource_id,
                        confidence=0.8,
                        tags=["下滑", metric_name, dimension_name],
                    )
                )
        if not suggestions:
            return self._generic_templates(datasource_id=datasource_id)
        return suggestions

    def _recent_session_templates(
        self,
        db: Session,
        *,
        actor: RequestContext,
        datasource_id: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[QuerySuggestionItemRead]:
        query = db.query(QuerySessionModel).filter(QuerySessionModel.tenant_id == actor.tenant_id)
        if datasource_id:
            query = query.filter(QuerySessionModel.datasource_id == datasource_id)
        if actor.user_role == UserRole.BUSINESS_USER:
            query = query.filter(QuerySessionModel.user_id == actor.user_id)
        if keyword:
            search_text = f"%{keyword}%"
            query = query.filter(QuerySessionModel.raw_question.ilike(search_text))

        sessions = query.order_by(QuerySessionModel.created_at.desc()).limit(limit).all()
        suggestions: list[QuerySuggestionItemRead] = []
        for session in sessions:
            if not session.raw_question:
                continue
            suggestions.append(
                QuerySuggestionItemRead(
                    id=f"recent.{session.id}",
                    title="复用历史问题",
                    question=session.raw_question,
                    source="recent_session",
                    reason=f"来自最近会话 {session.id[:8]}",
                    datasource_id=session.datasource_id,
                    confidence=0.7,
                    tags=["历史会话"],
                )
            )
        return suggestions

    def _generic_templates(self, datasource_id: str | None = None) -> list[QuerySuggestionItemRead]:
        starters = [
            ("starter.overview", "经营概览", "最近30天核心指标表现怎么样？", ["概览"]),
            ("starter.drop", "异常下滑", "上个月哪个业务对象下滑最明显？", ["异常", "下滑"]),
            ("starter.ranking", "排名对比", "按主要维度看核心指标排名如何？", ["排名"]),
        ]
        return [
            QuerySuggestionItemRead(
                id=item_id,
                title=title,
                question=question,
                source="starter",
                reason="当前缺少可用语义模板时提供的通用问题起点",
                datasource_id=datasource_id,
                confidence=0.52,
                tags=tags,
            )
            for item_id, title, question, tags in starters
        ]

    def _deduplicate(
        self, suggestions: list[QuerySuggestionItemRead]
    ) -> list[QuerySuggestionItemRead]:
        deduped: dict[str, QuerySuggestionItemRead] = {}
        for item in suggestions:
            key = self._normalize(item.question)
            if not key:
                continue
            current = deduped.get(key)
            if current is None or item.confidence > current.confidence:
                deduped[key] = item
        return sorted(
            deduped.values(), key=lambda item: (-item.confidence, item.source, item.title)
        )

    def _normalize(self, value: str | None) -> str:
        if not value:
            return ""
        return "".join(value.strip().casefold().split())
