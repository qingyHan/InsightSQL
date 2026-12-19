"""Intent detection rules for natural-language understanding."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.models.enums import IntentType
from app.utils.time_parser import detect_comparison_basis


class UnderstandingIntentDetectionPolicy:
    """Resolve coarse query intent from textual evidence and explain the decision."""

    intent_keywords = {
        IntentType.REASON: [
            "原因",
            "为什么",
            "问题",
            "怎么回事",
            "归因",
            "导致",
            "拉低",
            "拖累",
            "拖后腿",
        ],
        IntentType.ANOMALY: ["异常", "风险", "波动", "下滑", "不对劲", "有问题", "掉得厉害"],
        IntentType.COMPARISON: ["同比", "环比", "对比", "相比"],
        IntentType.TREND: ["趋势", "变化", "走势", "走向", "是否发生变化"],
        IntentType.RANKING: ["排名", "top"],
        IntentType.OVERVIEW: ["多少", "怎么样", "概览", "总览", "有哪些", "哪些", "高于"],
    }

    def __init__(self, evidence_resolver: UnderstandingEvidenceResolver | None = None) -> None:
        self.evidence_resolver = evidence_resolver or UnderstandingEvidenceResolver()

    def detect_with_trace(self, question: str) -> tuple[IntentType, list[dict[str, Any]]]:
        intent_candidate_details: list[dict[str, Any]] = []
        result_limit = self.evidence_resolver.extract_result_limit(question)
        anomaly_directions = ["下滑", "下降", "跌", "恶化", "萎缩", "收缩", "减少"]
        is_anomaly_superlative = result_limit is not None and any(
            direction in question for direction in anomaly_directions
        )
        if result_limit is not None and not is_anomaly_superlative:
            intent_candidate_details.append(
                {
                    "intent": IntentType.RANKING.value,
                    "reason_code": "result_limit_detected",
                    "matched_value": result_limit,
                    "selected": True,
                }
            )
            return IntentType.RANKING, intent_candidate_details

        reason_keywords = ["贡献", "构成", "归因", "驱动", "占比"]
        for keyword in reason_keywords:
            if keyword in question and any(s in question for s in ["最大", "最高", "最多"]):
                intent_candidate_details.append(
                    {
                        "intent": IntentType.REASON.value,
                        "reason_code": "reason_superlative",
                        "matched_term": keyword
                        + "+"
                        + next(s for s in ["最大", "最高", "最多"] if s in question),
                        "selected": True,
                    }
                )
                return IntentType.REASON, intent_candidate_details

        for keyword in ["最高", "最低", "最大", "最小"]:
            if keyword in question:
                intent_candidate_details.append(
                    {
                        "intent": IntentType.RANKING.value,
                        "reason_code": "ranking_superlative",
                        "matched_term": keyword,
                        "selected": True,
                    }
                )
                return IntentType.RANKING, intent_candidate_details

        if "最" in question and any(direction in question for direction in anomaly_directions):
            intent_candidate_details.append(
                {
                    "intent": IntentType.ANOMALY.value,
                    "reason_code": "anomaly_superlative",
                    "matched_term": "最+"
                    + next(direction for direction in anomaly_directions if direction in question),
                    "selected": True,
                }
            )
            return IntentType.ANOMALY, intent_candidate_details

        if any(keyword in question for keyword in ["为什么", "原因", "出在哪", "怎么回事"]) and any(
            direction in question
            for direction in ["下降", "下滑", "降低", "减少", "增长", "上涨", "提升", "增加"]
        ):
            intent_candidate_details.append(
                {
                    "intent": IntentType.REASON.value,
                    "reason_code": "change_reason_question",
                    "matched_term": "why+change_direction",
                    "selected": True,
                }
            )
            return IntentType.REASON, intent_candidate_details

        comparison_basis = detect_comparison_basis(question)
        if comparison_basis and re.search(
            r"(?:变化|对比|相比|比|增长|上涨|提升|下降|下滑|降低|减少)",
            question,
        ):
            intent_candidate_details.append(
                {
                    "intent": IntentType.COMPARISON.value,
                    "reason_code": "comparison_basis_with_direction",
                    "matched_term": "explicit_period_basis+" + comparison_basis,
                    "selected": True,
                }
            )
            return IntentType.COMPARISON, intent_candidate_details

        if comparison_basis and "对比" in question:
            intent_candidate_details.append(
                {
                    "intent": IntentType.COMPARISON.value,
                    "reason_code": "explicit_period_pair_comparison",
                    "matched_term": "period_pair+对比",
                    "selected": True,
                }
            )
            return IntentType.COMPARISON, intent_candidate_details

        if "对比" in question and "各" in question and not comparison_basis:
            intent_candidate_details.append(
                {
                    "intent": IntentType.OVERVIEW.value,
                    "reason_code": "contrast_without_baseline",
                    "matched_term": "各+对比",
                    "selected": True,
                }
            )
            return IntentType.OVERVIEW, intent_candidate_details

        for keyword in ["贡献", "构成", "归因", "驱动"]:
            if keyword in question:
                intent_candidate_details.append(
                    {
                        "intent": IntentType.REASON.value,
                        "reason_code": "reason_keyword",
                        "matched_term": keyword,
                        "selected": True,
                    }
                )
                return IntentType.REASON, intent_candidate_details

        if "差异" in question and any(
            keyword in question for keyword in ["主要", "原因", "为什么"]
        ):
            intent_candidate_details.append(
                {
                    "intent": IntentType.REASON.value,
                    "reason_code": "difference_reason_pattern",
                    "matched_term": "差异/原因",
                    "selected": True,
                }
            )
            return IntentType.REASON, intent_candidate_details

        scored: dict[IntentType, int] = defaultdict(int)
        matched_keywords: dict[IntentType, list[str]] = defaultdict(list)
        for intent, keywords in self.intent_keywords.items():
            for keyword in keywords:
                if keyword in question:
                    scored[intent] += 1
                    matched_keywords[intent].append(keyword)
        if not scored:
            if re.search(
                r"(?:高于|超过|大于|低于|小于|少于|不到|不足).{0,12}(?:平均|均值)|(?:平均|均值).{0,8}(?:以上|以下|以内)",
                question,
            ):
                is_low_average = bool(
                    re.search(r"(?:低于|小于|少于|不到|不足).{0,12}(?:平均|均值)", question)
                )
                selected = IntentType.ANOMALY if is_low_average else IntentType.OVERVIEW
                intent_candidate_details.append(
                    {
                        "intent": selected.value,
                        "reason_code": "average_threshold_filter",
                        "matched_term": "平均/均值阈值",
                        "selected": True,
                    }
                )
                return selected, intent_candidate_details
            if re.search(
                r"(?:高于|超过|大于|低于|小于|少于|不到|不足|达到|达成|不超过|不低于|不少于).{0,8}\d|(?:\d[\d,]*(?:\.\d+)?(?:[%％万千亿])?).{0,4}(?:以上|以下|以内|及以上)",
                question,
            ):
                intent_candidate_details.append(
                    {
                        "intent": IntentType.OVERVIEW.value,
                        "reason_code": "metric_threshold_filter",
                        "matched_term": "指标阈值",
                        "selected": True,
                    }
                )
                return IntentType.OVERVIEW, intent_candidate_details
            if "按" in question and any(token in question for token in ["看", "查看", "情况"]):
                intent_candidate_details.append(
                    {
                        "intent": IntentType.OVERVIEW.value,
                        "reason_code": "pattern_default",
                        "matched_term": "按…看/查看/情况",
                        "selected": True,
                    }
                )
                return IntentType.OVERVIEW, intent_candidate_details
            return IntentType.UNKNOWN, intent_candidate_details

        selected_intent = max(scored, key=lambda k: scored[k])
        for intent, score in sorted(scored.items(), key=lambda item: item[1], reverse=True):
            intent_candidate_details.append(
                {
                    "intent": intent.value,
                    "reason_code": "keyword_score",
                    "matched_keywords": list(dict.fromkeys(matched_keywords[intent])),
                    "score": score,
                    "selected": intent == selected_intent,
                }
            )
        return selected_intent, intent_candidate_details

    def question_signals_intent(self, question: str, intent: IntentType) -> bool:
        keywords = self.intent_keywords.get(intent, [])
        return any(keyword in question for keyword in keywords)
