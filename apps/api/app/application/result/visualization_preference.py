from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

logger = logging.getLogger(__name__)

from sqlalchemy.orm import (  # noqa: E402 - environment setup required before project imports
    Session,
    joinedload,
)

from app.application.result.session_result_dataset import (  # noqa: E402
    SessionResultDatasetService,  # noqa: E402 - environment setup required before project imports
)
from app.core.config import (  # noqa: E402
    get_settings,  # noqa: E402 - environment setup required before project imports
)
from app.core.request_context import (  # noqa: E402
    RequestContext,  # noqa: E402 - environment setup required before project imports
)
from app.domain.result.visualization_recommendation import (  # noqa: E402
    VisualizationPreferenceContext,
    VisualizationPreferenceSignal,
    VisualizationRecommendationService,
)
from app.models.db import (  # noqa: E402 - environment setup required before project imports
    QuerySessionFeedbackModel,
    QuerySessionModel,
)
from app.models.enums import (  # noqa: E402
    QuerySessionStatus,  # noqa: E402 - environment setup required before project imports
)
from app.models.query_contracts import (  # noqa: E402
    StructuredQueryRequest,
)
from app.models.result_schemas import (  # noqa: E402
    ExecutionResult,
)


class VisualizationPreferenceService:
    def __init__(
        self,
        session_result_dataset_service: SessionResultDatasetService | None = None,
    ) -> None:
        self.recommendation_service = VisualizationRecommendationService()
        self.session_result_dataset_service = (
            session_result_dataset_service or SessionResultDatasetService(get_settings())
        )

    def build_context(
        self,
        db: Session,
        datasource_id: str,
        actor: RequestContext,
        *,
        per_scope_limit: int = 40,
    ) -> VisualizationPreferenceContext:
        same_user_entries = self._load_feedback_entries(
            db,
            datasource_id=datasource_id,
            actor_user_id=actor.user_id,
            same_user=True,
            limit=per_scope_limit,
        )
        datasource_entries = self._load_feedback_entries(
            db,
            datasource_id=datasource_id,
            actor_user_id=actor.user_id,
            same_user=False,
            limit=per_scope_limit,
        )
        same_user_signals = self._signals_from_feedback_entries(
            same_user_entries, scope="user", db=db
        )
        datasource_signals = self._signals_from_feedback_entries(
            datasource_entries, scope="datasource", db=db
        )
        return VisualizationPreferenceContext(
            signals=[*same_user_signals, *datasource_signals],
            same_user_signal_count=len(same_user_signals),
            datasource_signal_count=len(datasource_signals),
            feedback_entry_count=len(same_user_entries) + len(datasource_entries),
        )

    def _load_feedback_entries(
        self,
        db: Session,
        *,
        datasource_id: str,
        actor_user_id: str,
        same_user: bool,
        limit: int,
    ) -> list[QuerySessionFeedbackModel]:
        query = (
            db.query(QuerySessionFeedbackModel)
            .join(QuerySessionModel, QuerySessionFeedbackModel.session_id == QuerySessionModel.id)
            .options(joinedload(QuerySessionFeedbackModel.session))
            .filter(QuerySessionModel.datasource_id == datasource_id)
            .filter(QuerySessionModel.status == QuerySessionStatus.COMPLETED.value)
            .filter(QuerySessionFeedbackModel.feedback_type == "visualization_preference")
            .filter(QuerySessionFeedbackModel.helpful.is_(True))
            .order_by(QuerySessionFeedbackModel.created_at.desc())
        )
        if same_user:
            query = query.filter(QuerySessionFeedbackModel.actor_user_id == actor_user_id)
        else:
            query = query.filter(QuerySessionFeedbackModel.actor_user_id != actor_user_id)
        return query.limit(limit).all()

    def _signals_from_feedback_entries(
        self,
        feedback_entries: Sequence[QuerySessionFeedbackModel],
        *,
        scope: str,
        db: Session | None = None,
    ) -> list[VisualizationPreferenceSignal]:
        signals: list[VisualizationPreferenceSignal] = []
        for entry in feedback_entries:
            session = entry.session
            if session is None:
                continue
            request = self._coerce_request(session.structured_request_json)
            result = self.session_result_dataset_service.load_execution_result(db, session)
            if request is None or result is None:
                continue

            chart_specs = [
                item for item in (session.chart_specs_json or []) if isinstance(item, dict)
            ]
            chart_map = {
                chart_key: chart_spec
                for chart_spec in chart_specs
                if (chart_key := self._chart_key(chart_spec)) is not None
            }
            overrides = self._read_visualization_overrides(entry.ui_context_json)
            if not overrides:
                continue

            for override in overrides:
                chart_key = override["chart_key"]
                preferred_chart_type = override["chart_type"]
                chart_spec = chart_map.get(chart_key)
                if chart_spec is None:
                    continue
                dataset_step_id = chart_spec.get("dataset_step_id")
                if not isinstance(dataset_step_id, str) or not dataset_step_id:
                    continue
                dataset = next(
                    (item for item in result.datasets if item.step_id == dataset_step_id), None
                )
                if dataset is None or dataset.row_count == 0 or not dataset.columns:
                    continue

                profile = self.recommendation_service.profile_dataset(dataset, request)
                original_chart_type = chart_spec.get("chart_type")
                signals.append(
                    VisualizationPreferenceSignal(
                        preferred_chart_type=preferred_chart_type,
                        original_chart_type=original_chart_type
                        if isinstance(original_chart_type, str)
                        else None,
                        profile_features=self.recommendation_service.build_profile_features(
                            profile
                        ),
                        scope=scope,
                        weight=self._signal_weight(entry.rating, scope),
                        session_id=session.id,
                    )
                )
        return signals

    def _read_visualization_overrides(
        self, ui_context: dict[str, Any] | None
    ) -> list[dict[str, str]]:
        overrides = (
            ((ui_context or {}).get("visualization_overrides", []))
            if isinstance(ui_context, dict)
            else []
        )
        normalized: list[dict[str, str]] = []
        for item in overrides:
            if not isinstance(item, dict):
                continue
            chart_key = item.get("chart_key")
            chart_type = item.get("chart_type")
            if (
                not isinstance(chart_key, str)
                or not chart_key
                or not isinstance(chart_type, str)
                or not chart_type
            ):
                continue
            normalized.append({"chart_key": chart_key, "chart_type": chart_type})
        return normalized

    def _coerce_request(self, payload: dict[str, Any] | None) -> StructuredQueryRequest | None:
        if not isinstance(payload, dict) or not payload:
            return None
        try:
            return StructuredQueryRequest.model_validate(payload)
        except Exception:  # noqa: BLE001
            logger.debug("StructuredQueryRequest 反序列化失败", exc_info=True)
            return None

    def _coerce_result(self, payload: dict[str, Any] | None) -> ExecutionResult | None:
        if not isinstance(payload, dict) or not payload:
            return None
        try:
            return ExecutionResult.model_validate(payload)
        except Exception:  # noqa: BLE001
            logger.debug("ExecutionResult 反序列化失败", exc_info=True)
            return None

    def _chart_key(self, chart_spec: dict[str, Any]) -> str | None:
        dataset_step_id = chart_spec.get("dataset_step_id")
        title = chart_spec.get("title")
        if (
            not isinstance(dataset_step_id, str)
            or not dataset_step_id
            or not isinstance(title, str)
            or not title
        ):
            return None
        return f"{dataset_step_id}-{title}"

    def _signal_weight(self, rating: int | None, scope: str) -> float:
        rating_weight_map = {
            5: 1.0,
            4: 0.88,
            3: 0.7,
            2: 0.52,
            1: 0.4,
        }
        rating_weight = rating_weight_map.get(rating, 0.78) if rating is not None else 0.78
        scope_weight = 1.0 if scope == "user" else 0.68
        return round(rating_weight * scope_weight, 4)
