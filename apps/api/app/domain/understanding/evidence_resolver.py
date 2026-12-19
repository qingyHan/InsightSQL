from __future__ import annotations

import re
from typing import Any

from app.models.enums import IntentType
from app.models.query_contracts import (
    MetricFilterCondition,
    StructuredQueryRequest,
)


class UnderstandingEvidenceResolver:
    """Resolve text evidence used by understanding normalization and arbitration.

    This class keeps pure question-evidence rules out of the main understanding
    flow so orchestration logic can depend on explicit, testable decisions.
    """

    metric_filter_operator_aliases = {
        ">=": {">=", "不少于", "不低于", "至少", "最少", "起码", "达到", "达成", "以上", "及以上"},
        ">": {">", "超过", "高于", "大于", "多于"},
        "<=": {"<=", "不超过", "不高于", "至多", "最多", "以内", "以下"},
        "<": {"<", "低于", "小于", "少于", "不到", "不足", "未达"},
        "=": {"=", "等于", "为"},
    }
    metric_filter_value_pattern = r"-?\d[\d,]*(?:\.\d+)?(?:[%％万千亿])?"
    result_limit_patterns = [
        re.compile(r"(?:top|TOP)\s*(\d{1,3})"),
        re.compile(r"(?:top|TOP)\s*([一二两三四五六七八九十百零〇]{1,4})"),
        re.compile(r"排名前\s*(\d{1,3})"),
        re.compile(r"排名前\s*([一二两三四五六七八九十百零〇]{1,4})"),
        re.compile(r"前\s*(\d{1,3})\s*(?:名|个|家|位|条)"),
        re.compile(r"前\s*([一二两三四五六七八九十百零〇]{1,4})\s*(?:名|个|家|位|条)"),
        re.compile(r"倒数\s*(\d{1,3})\s*(?:名|个|家|位|条)"),
        re.compile(r"倒数\s*([一二两三四五六七八九十百零〇]{1,4})\s*(?:名|个|家|位|条)"),
        re.compile(r"后\s*(\d{1,3})\s*(?:名|个|家|位|条)"),
        re.compile(r"后\s*([一二两三四五六七八九十百零〇]{1,4})\s*(?:名|个|家|位|条)"),
        re.compile(r"(?:最高|最低|最大|最小|最多|最少).{0,4}?(\d{1,3})\s*(?:名|个|家|位|条)"),
        re.compile(
            r"(?:最高|最低|最大|最小|最多|最少).{0,4}?([一二两三四五六七八九十百零〇]{1,4})\s*(?:名|个|家|位|条)"
        ),
    ]
    explicit_single_result_patterns = [
        re.compile(r"(?:top|TOP)\s*1\b"),
        re.compile(r"(?:前|后|倒数)\s*1\s*(?:名|个|家|位|条)"),
        re.compile(
            r"(?:并列第一|并列第\s*1|第一名|第\s*1\s*名|排名第一|排第一|只看第一|仅看第一|只返回第一|只要第一|冠军)"
        ),
        re.compile(
            r"(?:最高|最低|最大|最小|最多|最少).{0,4}?(?:一个|一家|一条|一位|1\s*(?:个|家|条|位|名))"
        ),
        re.compile(
            r"(?:只看|仅看|只返回|仅返回|只要|仅要).{0,4}?(?:一个|一家|一条|一位|1\s*(?:个|家|条|位|名))"
        ),
    ]

    def normalize_result_limit(self, raw_value: Any) -> int | None:
        if raw_value is None or raw_value == "":
            return None
        if isinstance(raw_value, bool):
            return None
        if isinstance(raw_value, str):
            raw_value = raw_value.strip()
            if re.search(
                r"(?:哪个|哪家|哪一个|哪位|哪条).{0,16}?(?:最高|最低|最大|最小|最多|最少|最明显|最严重)",
                raw_value,
            ):
                return 1
            if not raw_value.isdigit():
                raw_value = self.parse_chinese_result_limit(raw_value)
                if raw_value is None:
                    return None
            else:
                raw_value = int(raw_value)
        if not isinstance(raw_value, int):
            return None
        if raw_value <= 0:
            return None
        return min(raw_value, 100)

    def parse_chinese_result_limit(self, raw_value: str) -> int | None:
        normalized = raw_value.strip().replace("两", "二").replace("〇", "零")
        if not normalized:
            return None
        digit_map = {
            "零": 0,
            "一": 1,
            "二": 2,
            "三": 3,
            "四": 4,
            "五": 5,
            "六": 6,
            "七": 7,
            "八": 8,
            "九": 9,
        }
        if all(char in digit_map for char in normalized):
            value = 0
            for char in normalized:
                value = value * 10 + digit_map[char]
            return value
        if "百" in normalized:
            left, _, right = normalized.partition("百")
            hundreds = digit_map.get(left, 1) if left else 1
            tail = self.parse_chinese_result_limit(right) if right else 0
            if tail is None:
                return None
            return hundreds * 100 + tail
        if "十" in normalized:
            left, _, right = normalized.partition("十")
            tens = digit_map.get(left, 1) if left else 1
            ones = digit_map.get(right, 0) if right else 0
            return tens * 10 + ones
        return None

    def extract_result_limit(self, question: str) -> int | None:
        if re.search(
            r"(?:哪个|哪家|哪一个|哪位|哪条).{0,16}?(?:最高|最低|最大|最小|最多|最少|最明显|最严重)",
            question,
        ):
            return 1
        for pattern in self.result_limit_patterns:
            match = pattern.search(question)
            if not match:
                continue
            return self.normalize_result_limit(match.group(1))
        return None

    def question_explicitly_requests_single_ranking_result(self, question: str) -> bool:
        normalized_question = question.strip()
        return any(
            pattern.search(normalized_question) for pattern in self.explicit_single_result_patterns
        )

    def has_explicit_ranking_evidence(
        self, question_text: str, request: StructuredQueryRequest
    ) -> bool:
        if request.intent_type != IntentType.RANKING:
            return False
        if (
            request.result_limit is not None
            or request.ranking_order
            or request.ranking_window_function
        ):
            return True
        normalized_question = question_text.strip()
        if "排名" in normalized_question:
            return True
        return any(pattern.search(normalized_question) for pattern in self.result_limit_patterns)

    def question_has_metric_filter_evidence(
        self,
        question_text: str,
        metric_filters: list[MetricFilterCondition] | None = None,
    ) -> bool:
        normalized_question = question_text.strip()
        filters = metric_filters or []
        if any(
            str(item.value or "").strip().lower()
            in {"average", "avg", "mean", "平均", "平均值", "均值"}
            for item in filters
        ) and re.search(
            r"(?:高于|超过|大于|低于|小于|少于|不到|不足).{0,8}(?:平均|均值)|(?:平均|均值)",
            normalized_question,
        ):
            return True
        if any(
            str(item.value or "").strip().lower() == "previous_period" for item in filters
        ) and re.search(
            r"(?:下降|下滑|减少|降低|增加|上涨|增长|提升|变多|变少|同比|环比)",
            normalized_question,
        ):
            return True
        if not re.search(r"\d|[一二两三四五六七八九十百零〇]", normalized_question):
            return False
        ranking_only_terms = {"最多", "最少", "最高", "最低", "最大", "最小", "前", "后", "倒数"}
        symbolic_terms = {">", ">=", "<", "<=", "="}
        for aliases in self.metric_filter_operator_aliases.values():
            for term in aliases:
                if term in ranking_only_terms or term in symbolic_terms:
                    continue
                if term and term in normalized_question:
                    return True
        return False
