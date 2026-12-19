"""理解 evidence resolver 测试。

覆盖中文 topN、显式排名、metric filter 阈值/均值/上期证据和拒绝规则。"""

from __future__ import annotations

from app.domain.understanding.evidence_resolver import UnderstandingEvidenceResolver
from app.models.enums import IntentType
from app.models.schemas import MetricFilterCondition, StructuredQueryRequest


def test_extract_result_limit_supports_chinese_top_n() -> None:
    resolver = UnderstandingEvidenceResolver()

    assert resolver.extract_result_limit("上个月哪些门店营收排名前三但库存量最低？") == 3
    assert resolver.extract_result_limit("各门店营收前十名") == 10
    assert resolver.extract_result_limit("利润倒数二十名") == 20


def test_explicit_single_result_keeps_implicit_global_superlative_out() -> None:
    resolver = UnderstandingEvidenceResolver()

    assert resolver.extract_result_limit("哪个门店营收最高？") == 1
    assert not resolver.question_explicitly_requests_single_ranking_result("哪个门店营收最高？")
    assert resolver.question_explicitly_requests_single_ranking_result("只看营收第一名的门店")
    assert resolver.question_explicitly_requests_single_ranking_result("营收最高的一家门店")


def test_has_explicit_ranking_evidence_requires_ranking_intent() -> None:
    resolver = UnderstandingEvidenceResolver()
    ranking_request = StructuredQueryRequest(
        intent_type=IntentType.RANKING,
        source_question="上个月营收排名前三的门店",
        metrics=["营收"],
        dimensions=["门店"],
    )
    overview_request = ranking_request.model_copy(update={"intent_type": IntentType.OVERVIEW})

    assert resolver.has_explicit_ranking_evidence("上个月营收排名前三的门店", ranking_request)
    assert not resolver.has_explicit_ranking_evidence("上个月营收排名前三的门店", overview_request)


def test_metric_filter_evidence_accepts_threshold_average_and_previous_period() -> None:
    resolver = UnderstandingEvidenceResolver()

    assert resolver.question_has_metric_filter_evidence(
        "营收超过3万的门店",
        [MetricFilterCondition(metric_name="营收", operator=">", value=30000)],
    )
    assert resolver.question_has_metric_filter_evidence(
        "营收高于平均的门店",
        [MetricFilterCondition(metric_name="营收", operator=">", value="average")],
    )
    assert resolver.question_has_metric_filter_evidence(
        "营收环比下降的门店",
        [MetricFilterCondition(metric_name="营收", operator="<", value="previous_period")],
    )


def test_metric_filter_evidence_rejects_ranking_only_terms_without_threshold() -> None:
    resolver = UnderstandingEvidenceResolver()

    assert not resolver.question_has_metric_filter_evidence(
        "营收最高的前三家门店",
        [MetricFilterCondition(metric_name="营收", operator=">", value=0)],
    )
