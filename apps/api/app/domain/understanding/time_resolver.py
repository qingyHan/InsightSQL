from __future__ import annotations

import re
from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.utils.time_parser import detect_comparison_basis, parse_time_range


class UnderstandingTimeResolver:
    """Resolve time evidence and time-slot adoption policy for understanding."""

    time_evidence_patterns = [
        re.compile(r"\d{4}\s*年"),
        re.compile(r"\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?"),
        re.compile(r"\d{1,2}\s*月(?:\d{1,2}\s*[日号])?"),
        re.compile(r"(?:最近|近|过去|连续)\s*\d+\s*(?:天|日|周|月|年|季度|季)"),
        re.compile(r"\b[Qq][1-4]\b"),
        re.compile(
            r"(?:今天|今日|昨天|昨日|前天|本周|这周|上周|下周|本月|这个月|上月|上个月|"
            r"下个月|本季度|这个季度|上季度|今年|本年|去年|明年|同期|同比|环比|"
            r"近期|最近|当前|目前|现在|月度|季度|年度|周度|日度|"
            r"春节|国庆|中秋|元旦|五一|双11|双十一|618)"
        ),
    ]

    def question_has_time_evidence(self, question: str | None) -> bool:
        """Detect whether the user actually expressed a temporal constraint."""
        normalized_question = (question or "").strip()
        if not normalized_question:
            return False
        if parse_time_range(normalized_question) is not None:
            return True
        if detect_comparison_basis(normalized_question) is not None:
            return True
        return any(pattern.search(normalized_question) for pattern in self.time_evidence_patterns)

    def question_has_deterministic_time_range(self, question: str | None) -> bool:
        normalized_question = (question or "").strip()
        return bool(normalized_question and parse_time_range(normalized_question) is not None)

    def should_prefer_heuristic_time_range(
        self,
        question_text: str | None,
        heuristic_time_range: Any,
        llm_time_range: Any,
        *,
        overrides: dict[str, str],
    ) -> bool:
        if overrides.get("time_range_start") and overrides.get("time_range_end"):
            return False
        if overrides.get("time_range"):
            return False
        if not (
            isinstance(heuristic_time_range, dict)
            and heuristic_time_range.get("start")
            and heuristic_time_range.get("end")
        ):
            return False
        if not self.question_has_deterministic_time_range(question_text):
            return False
        if not (
            isinstance(llm_time_range, dict)
            and llm_time_range.get("start")
            and llm_time_range.get("end")
        ):
            return True
        return dict(heuristic_time_range) != dict(llm_time_range)

    def question_requires_time_clarification(
        self, question: str, request: StructuredQueryRequest
    ) -> bool:
        normalized_question = question.strip()
        if request.time_range:
            return False
        if parse_time_range(normalized_question) is not None:
            return False
        if any(pattern.search(normalized_question) for pattern in self.time_evidence_patterns):
            return False
        intent = request.intent_type
        if intent in {IntentType.TREND, IntentType.COMPARISON}:
            return True
        if intent in {IntentType.REASON, IntentType.ANOMALY}:
            return any(
                keyword in question
                for keyword in [
                    "下降",
                    "下滑",
                    "降低",
                    "减少",
                    "增长",
                    "上涨",
                    "提升",
                    "波动",
                    "变化",
                    "异常",
                    "差异",
                    "原因",
                    "为什么",
                ]
            )
        return False

    def request_has_time_context(self, request: StructuredQueryRequest) -> bool:
        time_range = request.time_range
        return bool(
            isinstance(time_range, dict) and time_range.get("start") and time_range.get("end")
        )

    def llm_time_range_allowed(
        self,
        base_request: StructuredQueryRequest,
        *,
        question_text: str | None,
        overrides: dict[str, str] | None = None,
    ) -> bool:
        overrides = overrides or {}
        if overrides.get("time_range_start") and overrides.get("time_range_end"):
            return True
        if overrides.get("time_range"):
            return True
        if self.request_has_time_context(base_request):
            return True
        return self.question_has_time_evidence(question_text or base_request.source_question)

    def assumption_mentions_time_range(self, assumption: str) -> bool:
        return any(
            token in assumption
            for token in ["时间", "日期", "上个月", "最近", "本月", "当月", "完整月"]
        )
