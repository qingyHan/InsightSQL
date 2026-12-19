"""洞察证据策略测试。

覆盖支持证据引用保留、unsupported 降级和可行动建议的上下文准入。"""

from app.domain.result.insight_evidence_policy import InsightEvidencePolicy
from app.models.enums import EvidenceLevel
from app.models.schemas import ExecutionDataset, ExecutionResult, InsightItem, InsightReport


def _result() -> ExecutionResult:
    return ExecutionResult(
        status="success",
        datasets=[
            ExecutionDataset(
                step_id="main",
                title="主查询",
                columns=["门店", "营收"],
                rows=[
                    {"门店": "海淀店", "营收": 31900.0},
                    {"门店": "朝阳店", "营收": 29300.0},
                ],
                row_count=2,
            )
        ],
        derived_metrics={"comparison_delta": -1200.0},
    )


def test_insight_evidence_policy_keeps_direct_supported_refs() -> None:
    policy = InsightEvidencePolicy()
    report = InsightReport(
        summary="test",
        reasons=[
            InsightItem(
                level=EvidenceLevel.A,
                statement="海淀店在营收上表现最高。",
                evidence_refs=["dataset:main:row:0", "illegal:ref"],
                confidence=0.9,
                actionability=True,
            )
        ],
    )

    validated, trace = policy.validate_report_evidence(report, _result())

    item = validated.reasons[0]
    assert item.evidence_refs == ["dataset:main:row:0"]
    assert item.confidence == 0.87
    assert item.level == EvidenceLevel.A
    assert trace["supported_item_count"] == 1
    assert trace["dropped_reference_count"] == 1


def test_insight_evidence_policy_downgrades_unsupported_items() -> None:
    policy = InsightEvidencePolicy()
    report = InsightReport(
        summary="test",
        anomalies=[
            InsightItem(
                level=EvidenceLevel.A,
                statement="北京店排名第一。",
                evidence_refs=["dataset:main:row:0"],
                confidence=0.93,
                actionability=True,
            )
        ],
    )

    validated, trace = policy.validate_report_evidence(report, _result())

    item = validated.anomalies[0]
    assert item.evidence_refs == []
    assert item.level == EvidenceLevel.C
    assert item.confidence == 0.55
    assert item.actionability is False
    assert trace["downgraded_item_count"] == 1
    assert trace["weak_sections"] == ["anomalies"]


def test_insight_evidence_policy_allows_actionable_contextual_suggestion() -> None:
    policy = InsightEvidencePolicy()
    report = InsightReport(
        summary="test",
        suggestions=[
            InsightItem(
                level=EvidenceLevel.B,
                statement="建议继续补充外部经营背景。",
                evidence_refs=["dataset:main"],
                confidence=0.72,
                actionability=True,
            )
        ],
    )

    validated, trace = policy.validate_report_evidence(report, _result())

    item = validated.suggestions[0]
    assert item.evidence_refs == ["dataset:main"]
    assert item.level == EvidenceLevel.B
    assert item.actionability is True
    assert trace["contextual_support_item_count"] == 1
    assert trace["overall_supported_rate"] == 1.0
