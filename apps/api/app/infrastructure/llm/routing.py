from __future__ import annotations

from dataclasses import dataclass

from app.core.config import get_settings
from app.infrastructure.llm.routing_calibration import RoutingCalibrationProvider


@dataclass
class ModelRoutingDecision:
    stage: str
    backend: str
    provider: str
    model: str
    route_score: int
    used_fallback: bool
    reason: str
    input_cost_per_million_tokens: float = 0.0
    output_cost_per_million_tokens: float = 0.0


class ModelRoutingService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.calibration_provider = RoutingCalibrationProvider(self.settings)

    def estimate_complexity(
        self,
        question: str,
        *,
        metric_count: int = 0,
        dimension_count: int = 0,
        filter_count: int = 0,
        intent: str | None = None,
    ) -> dict[str, object]:
        from app.utils.query_complexity import estimate_nl_complexity

        return estimate_nl_complexity(
            question,
            metric_count=metric_count,
            dimension_count=dimension_count,
            filter_count=filter_count,
            intent=intent,
        )

    def choose(self, stage: str, route_score: int, attempt_no: int = 0) -> ModelRoutingDecision:
        backend_mode = self.settings.normalized_llm_backend()
        remote_api = self.settings.resolve_remote_api_profile()
        provider = "heuristic"
        model = "heuristic-simulator"
        used_fallback = False
        reason = "当前配置使用本地启发式链路，不触发真实模型调用"
        thresholds = self.calibration_provider.get_thresholds()
        local_route_score_max = int(
            thresholds.get("local_llm_route_score_max", self.settings.local_llm_route_score_max)
        )
        if backend_mode == "heuristic":
            return self._decision(
                stage, backend_mode, provider, model, route_score, used_fallback, reason
            )

        remote_available = remote_api is not None
        local_available = bool(self.settings.local_llm_base_url and self.settings.local_llm_model)

        if backend_mode == "local":
            if local_available:
                provider = "local"
                model = self._local_model_for_stage(stage)
                reason = "当前环境指定本地模型为主链后端"
            return self._decision(
                stage, backend_mode, provider, model, route_score, used_fallback, reason
            )

        if backend_mode == "api":
            if remote_available and remote_api is not None:
                provider = "api"
                model = remote_api.model
                reason = f"当前环境指定统一远程 API 为主模型后端（来源: {remote_api.source}）"
            elif local_available:
                provider = "local"
                model = self._local_model_for_stage(stage)
                used_fallback = True
                reason = "远程 API 未配置，按当前降级策略回退到本地模型"
            return self._decision(
                stage, backend_mode, provider, model, route_score, used_fallback, reason
            )

        if backend_mode == "local_api":
            local_preferred = route_score <= local_route_score_max and attempt_no == 0
            if local_preferred and local_available:
                provider = "local"
                model = self._local_model_for_stage(stage)
                reason = "低复杂度阶段优先使用本地模型，降低 API 依赖与成本"
            elif remote_available and remote_api is not None:
                provider = "api"
                model = remote_api.model
                used_fallback = True
                reason = (
                    f"本地模型不适用或需要增强时，切换到统一远程 API（来源: {remote_api.source}）"
                )
            elif local_available:
                provider = "local"
                model = self._local_model_for_stage(stage)
                reason = "仅配置本地模型，继续使用本地模型处理"
            return self._decision(
                stage, backend_mode, provider, model, route_score, used_fallback, reason
            )

        return ModelRoutingDecision(
            stage=stage,
            backend=backend_mode,
            provider=provider,
            model=model,
            route_score=route_score,
            used_fallback=used_fallback,
            reason=reason,
        )

    def _local_model_for_stage(self, stage: str) -> str:
        if stage == "understanding" and self.settings.local_llm_understanding_model:
            return self.settings.local_llm_understanding_model
        if stage == "insight" and self.settings.local_llm_insight_model:
            return self.settings.local_llm_insight_model
        return self.settings.local_llm_model

    def _decision(
        self,
        stage: str,
        backend: str,
        provider: str,
        model: str,
        route_score: int,
        used_fallback: bool,
        reason: str,
    ) -> ModelRoutingDecision:
        remote_api = self.settings.resolve_remote_api_profile()
        if provider == "api" and remote_api is not None:
            input_cost = remote_api.input_cost_per_million_tokens
            output_cost = remote_api.output_cost_per_million_tokens
        elif provider == "local":
            input_cost = self.settings.local_llm_input_cost_per_million_tokens
            output_cost = self.settings.local_llm_output_cost_per_million_tokens
        else:
            input_cost = 0.0
            output_cost = 0.0
        return ModelRoutingDecision(
            stage=stage,
            backend=backend,
            provider=provider,
            model=model,
            route_score=route_score,
            used_fallback=used_fallback,
            reason=reason,
            input_cost_per_million_tokens=input_cost,
            output_cost_per_million_tokens=output_cost,
        )
