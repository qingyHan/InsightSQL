"""LLM output contract for SQL generation fallback."""

from __future__ import annotations

from typing import Any

from app.domain.sql.llm_generation_guard import SQLLLMGenerationGuard
from app.infrastructure.llm.provider import LLMProviderResponse
from app.infrastructure.llm.routing import ModelRoutingDecision
from app.utils.llm_json import extract_json_payload


class SQLLLMGenerationParser:
    def __init__(
        self,
        *,
        allowed_tables: list[str],
        policy_audit: dict[str, Any],
        guard: SQLLLMGenerationGuard | None = None,
    ) -> None:
        self.allowed_tables = allowed_tables
        self.policy_audit = policy_audit
        self.guard = guard or SQLLLMGenerationGuard()

    def parse_stage_response(
        self,
        system_prompt: str,
        user_prompt: str,
        decision: ModelRoutingDecision,
        attempt_no: int,
        provider_response: LLMProviderResponse | None,
    ) -> dict[str, Any]:
        del system_prompt, user_prompt, attempt_no
        if decision.provider == "heuristic" or provider_response is None:
            raise ValueError("sql_generation_requires_llm_provider")
        payload = extract_json_payload(provider_response.content or "") or {}
        sql = payload.get("sql")
        if not isinstance(sql, str) or not sql.strip():
            raise ValueError("sql_generation_missing_sql")
        sql = self.guard.sanitize_sql(sql)
        ok, reason = self.guard.guard_sql(sql, self.allowed_tables)
        if not ok:
            raise ValueError(f"sql_generation_guard_failed:{reason}")
        return {"sql": sql, "payload": payload, "policy_audit": self.policy_audit}
