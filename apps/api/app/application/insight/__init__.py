"""Application contracts for the insight stage."""

from app.application.insight.llm_candidate import InsightLLMCandidateParser
from app.application.insight.service import InsightService

__all__ = ["InsightLLMCandidateParser", "InsightService"]
