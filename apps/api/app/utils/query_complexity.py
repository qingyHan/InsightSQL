from __future__ import annotations

from typing import Any


def estimate_nl_complexity(
    question: str,
    *,
    metric_count: int = 0,
    dimension_count: int = 0,
    filter_count: int = 0,
    intent: str | None = None,
) -> dict[str, Any]:
    """启发式复杂度评分，供路由 / SQL 分层等后续逻辑复用（不调用模型、不访问数据库）。"""
    score = 0
    reasons: list[str] = []
    q = question.strip()

    if len(q) > 48:
        score += 1
        reasons.append("long_question")
    if metric_count > 1:
        score += 1
        reasons.append("multi_metric")
    if dimension_count > 1:
        score += 1
        reasons.append("multi_dimension")
    if filter_count > 0:
        score += 1
        reasons.append("has_filters")
    tough_tokens = (
        "窗口函数",
        "同比",
        "环比",
        "子查询",
        "嵌套",
        "分位数",
        "累计",
        "去重",
        "CTE",
        "union",
        "占比",
        "贡献",
    )
    if any(token in question for token in tough_tokens):
        score += 1
        reasons.append("tough_lexicon")
    if intent in {"reason", "anomaly"}:
        score += 1
        reasons.append("heavy_intent")

    if score >= 4:
        band = "L3"
    elif score >= 2:
        band = "L2"
    else:
        band = "L1"

    return {"score": score, "band": band, "reasons": reasons}
