"""LLM output contract for the understanding application stage."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.application.llm.few_shot import FewShotService
from app.application.llm.stage_runner import LLMStageRunner
from app.application.understanding.state import UnderstandingFusionParseError
from app.infrastructure.llm.data_policy import LLMDataPolicyService
from app.infrastructure.llm.provider import LLMProviderResponse
from app.infrastructure.llm.routing import ModelRoutingDecision
from app.infrastructure.llm.runtime import LLMService
from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (
    SemanticConfig,
)
from app.utils.llm_json import extract_json_payload, validate_candidate_schema
from app.utils.time_parser import resolve_local_today


class UnderstandingLLMCandidateParser:
    def parse_stage_response(
        self,
        system_prompt: str,
        user_prompt: str,
        decision: ModelRoutingDecision,
        attempt_no: int,
        provider_response: LLMProviderResponse | None,
    ) -> dict[str, Any]:
        candidate: dict[str, Any] = {}
        trace_context = {
            "system_prompt_preview": system_prompt[:160],
            "user_prompt_preview": user_prompt[:200],
            "provider_response_preview": (
                provider_response.content[:240] if provider_response else ""
            ),
            "attempt_no": attempt_no,
            "model": decision.model,
            "provider": decision.provider,
        }
        if provider_response is not None:
            candidate = extract_json_payload(provider_response.content or "") or {}
            if not candidate:
                raise UnderstandingFusionParseError(
                    "LLM 理解阶段未返回可解析 JSON", trace_context=trace_context
                )

            is_valid, error_msg = validate_candidate_schema(candidate)
            if not is_valid:
                raise UnderstandingFusionParseError(
                    f"LLM 返回的 JSON 结构无效：{error_msg}",
                    trace_context=trace_context,
                )
        return {
            "candidate": candidate,
            **trace_context,
            "llm_fusion_applied": bool(candidate),
        }


class UnderstandingLLMCandidateRunner:
    """Build understanding LLM candidate payloads and fallback traces."""

    def __init__(self, parser: UnderstandingLLMCandidateParser) -> None:
        self.parser = parser

    async def build(
        self,
        question: str,
        semantic: SemanticConfig,
        snapshot: dict[str, Any],
        structured_request: StructuredQueryRequest,
        feedback_signal_trace: dict[str, Any] | None = None,
        heuristic_evidence: dict[str, Any] | None = None,
        *,
        llm_service: LLMService,
        few_shot_service: FewShotService,
        data_policy_service: LLMDataPolicyService,
        timeout_seconds: float,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        semantic_metrics = [
            {
                "name": metric.name,
                "display_name": metric.display_name,
                "synonyms": metric.synonyms,
                "description": metric.description,
                "source_table": metric.source_table,
                "default_time_column": metric.default_time_column,
                "unit": metric.unit,
                "priority": metric.priority,
                "expression": metric.expression,
            }
            for metric in semantic.metrics
        ]
        semantic_dimensions = [
            {
                "name": dimension.name,
                "display_name": dimension.display_name,
                "synonyms": dimension.synonyms,
                "source_table": dimension.source_table,
                "column": dimension.column,
            }
            for dimension in semantic.dimensions
        ]
        schema_summary = [
            {
                "table": table.get("name", ""),
                "columns": [column.get("name", "") for column in table.get("columns", [])[:12]],
            }
            for table in snapshot.get("tables", [])[:12]
        ]
        route_score = self._llm_route_score(structured_request) + (
            1 if self._has_active_feedback_signals(feedback_signal_trace) else 0
        )
        few_shot_examples = few_shot_service.select(
            "understanding",
            question,
            intent=structured_request.intent_type.value,
            semantic_hints=structured_request.model_dump(mode="json"),
        )
        variables = {
            "semantic_metrics": semantic_metrics,
            "semantic_dimensions": semantic_dimensions,
            "schema_summary": schema_summary,
            "table_relationship_hints": self._build_table_relationship_hints(semantic),
            "raw_question": question,
            "current_date": resolve_local_today().isoformat(),
            "current_request": structured_request.model_dump(mode="json"),
            "heuristic_evidence": heuristic_evidence or {},
            "clarification_candidates": [],
            "feedback_signals": feedback_signal_trace or {},
            "allowed_metrics": [metric.name for metric in semantic.metrics],
            "allowed_dimensions": [dimension.name for dimension in semantic.dimensions],
            "allowed_tables": [
                table.get("name", "") for table in snapshot.get("tables", []) if table.get("name")
            ],
            "few_shot_examples": few_shot_examples,
        }
        data_policy_audit = data_policy_service.evaluate_stage_variables(
            "understanding", variables
        )
        if data_policy_audit.get("policy_action") == "block":
            return {}, {
                "stage": "understanding",
                "provider": "policy_guard",
                "model": "blocked",
                "attempts": 0,
                "used_fallback": True,
                "llm_fusion_applied": False,
                "error": "LLM 出站策略阻断：理解阶段 payload 包含禁止外发字段。",
                "data_policy_audit": data_policy_audit,
            }
        timeout_seconds = max(float(timeout_seconds or 0.0), 0.0)
        try:
            stage_runner = LLMStageRunner(llm_service)
            payload, trace, timed_out = await stage_runner.run(
                "understanding",
                route_score=route_score,
                variables=variables,
                executor=self.parser.parse_stage_response,
                timeout_seconds=timeout_seconds,
            )
            if timed_out or payload is None:
                trace["data_policy_audit"] = data_policy_audit
                return {}, trace
            trace["llm_fusion_applied"] = bool(payload.get("candidate"))
            trace["data_policy_audit"] = data_policy_audit
            return payload.get("candidate", {}), trace
        except UnderstandingFusionParseError as exc:
            return {}, {
                "stage": "understanding",
                "provider": str(exc.trace_context.get("provider", "fallback")),
                "model": str(exc.trace_context.get("model", "heuristic")),
                "attempts": int(exc.trace_context.get("attempt_no", 0) or 0),
                "used_fallback": True,
                "llm_fusion_applied": False,
                "error": str(exc),
                "system_prompt_preview": exc.trace_context.get("system_prompt_preview", ""),
                "user_prompt_preview": exc.trace_context.get("user_prompt_preview", ""),
                "provider_response_preview": exc.trace_context.get("provider_response_preview", ""),
                "data_policy_audit": data_policy_audit,
            }
        except Exception as exc:
            return {}, {
                "stage": "understanding",
                "provider": "fallback",
                "model": "heuristic",
                "attempts": 0,
                "used_fallback": True,
                "llm_fusion_applied": False,
                "error": str(exc),
                "data_policy_audit": data_policy_audit,
            }

    @staticmethod
    def _llm_route_score(request: StructuredQueryRequest) -> int:
        score = 0
        if len(request.metrics) > 1:
            score += 1
        if len(request.dimensions) >= 2:
            score += 1
        if request.comparison_basis:
            score += 1
        if request.intent_type in {IntentType.REASON, IntentType.ANOMALY}:
            score += 1
        if request.metric_filters:
            score += 1
        if request.result_limit:
            score += 1
        if request.partition_dimensions:
            score += 1
        if request.ranking_window_function:
            score += 1
        return score

    @staticmethod
    def _has_active_feedback_signals(feedback_signal_trace: dict[str, Any] | None) -> bool:
        if not isinstance(feedback_signal_trace, dict):
            return False
        summary = feedback_signal_trace.get("summary", {})
        return isinstance(summary, dict) and int(summary.get("active_signal_count", 0) or 0) > 0

    @staticmethod
    def _build_table_relationship_hints(semantic: SemanticConfig) -> str:
        lines: list[str] = []
        table_metrics: dict[str, list[str]] = defaultdict(list)
        table_dimensions: dict[str, list[str]] = defaultdict(list)
        for metric in semantic.metrics:
            table_metrics[metric.source_table].append(metric.display_name or metric.name)
        for dimension in semantic.dimensions:
            table_dimensions[dimension.source_table].append(
                dimension.display_name or dimension.name
            )

        if len(table_metrics) + len(table_dimensions) <= 1:
            return "所有指标和维度来自同一张表，无需跨表分析。"

        all_tables = sorted(set(table_metrics.keys()) | set(table_dimensions.keys()))
        for table in all_tables:
            metrics_str = "、".join(table_metrics.get(table, [])) or "无"
            dims_str = "、".join(table_dimensions.get(table, [])) or "无"
            lines.append(f"- {table}：指标=[{metrics_str}]，维度=[{dims_str}]")

        join_relations = semantic.join_relations
        if join_relations:
            lines.append("")
            lines.append("可用的表关联路径：")
            for relation in join_relations:
                on_parts = []
                for col_map in relation.on:
                    on_parts.append(
                        f"{relation.from_table}.{col_map.from_column} = {relation.to_table}.{col_map.to_column}"
                    )
                on_str = " AND ".join(on_parts) if on_parts else "自动关联"
                desc = f"（{relation.description}）" if relation.description else ""
                lines.append(
                    f"- {relation.from_table} {relation.type.upper()} JOIN {relation.to_table} ON {on_str}{desc}"
                )

        return "\n".join(lines) if lines else "无跨表关系信息。"
