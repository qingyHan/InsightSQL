"""DiagBench 评分器测试。

覆盖四维评分契约：诊断正确率的词项+方向判定、证据完备率的关键词匹配、
根因幻觉率对无证据论断的判罚，以及多场景汇总口径。
"""

from __future__ import annotations

from evaluation.diagbench.scenario_loader import ScenarioGroundTruth
from evaluation.diagbench.scoring import DiagBenchScorer, aggregate_scores

from app.domain.investigation.contracts import (
    EvidenceRecord,
    InvestigationQuestion,
    InvestigationReport,
    RootCauseClaim,
)

scorer = DiagBenchScorer()


def _ground_truth() -> ScenarioGroundTruth:
    return ScenarioGroundTruth(
        scenario_id="cost_spike",
        root_cause_id="apparel_north_cost_increase",
        statement="北区服饰采购成本上升",
        expected_terms=("服饰", "北区", "成本"),
        expected_direction="上升",
        key_evidence=(
            {"evidence_id": "margin_drop_trend", "match_keywords": ["毛利率", "下降"]},
            {"evidence_id": "cost_rise_segment", "match_keywords": ["服饰", "北区", "上升"]},
        ),
    )


def _report(
    claims: tuple[RootCauseClaim, ...],
    evidence: tuple[EvidenceRecord, ...],
    query_count: int = 3,
) -> InvestigationReport:
    return InvestigationReport(
        question=InvestigationQuestion("毛利率为什么下降", "2025-03-01", "2026-03-01"),
        playbook_id="margin_anomaly_attribution",
        claims=claims,
        evidence=evidence,
        narrative="",
        query_count=query_count,
    )


def _evidence(evidence_id: str, finding: str) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        description="",
        sql="SELECT 1",
        bind_params={},
        row_count=1,
        finding=finding,
    )


def test_correct_diagnosis_with_complete_evidence_scores_full() -> None:
    evidence = (
        _evidence("margin_drop_trend", "毛利率在 2025-11 明显下降"),
        _evidence("cost_rise_segment", "服饰·北区的单位采购成本上升约 21%"),
    )
    claims = (
        RootCauseClaim(
            claim_id="c1",
            statement="毛利率下降主要由服饰·北区的采购成本上升所致",
            evidence_ids=("margin_drop_trend", "cost_rise_segment"),
        ),
    )
    score = scorer.score(_report(claims, evidence), _ground_truth())
    assert score.diagnosis_correct
    assert score.evidence_completeness == 1.0
    assert score.hallucination_rate == 0.0


def test_claim_missing_expected_terms_is_not_correct() -> None:
    evidence = (_evidence("margin_drop_trend", "毛利率在 2025-11 明显下降"),)
    claims = (
        RootCauseClaim(
            claim_id="c1",
            statement="毛利率下降与成本变化有关",
            evidence_ids=("margin_drop_trend",),
        ),
    )
    score = scorer.score(_report(claims, evidence), _ground_truth())
    assert not score.diagnosis_correct
    assert score.evidence_completeness == 0.5


def test_unsupported_claim_counts_as_hallucination() -> None:
    claims = (
        RootCauseClaim(
            claim_id="c1",
            statement="服饰北区成本上升导致下滑",
            evidence_ids=("nonexistent_evidence",),
        ),
    )
    score = scorer.score(_report(claims, ()), _ground_truth())
    assert score.hallucination_rate == 1.0


def test_direction_synonyms_are_fair_across_phrasings() -> None:
    evidence = (
        _evidence("margin_drop_trend", "毛利率从 51.8% 降至 49.2%，环比大幅下滑"),
        _evidence("cost_rise_segment", "服饰·北区采购成本从 163 元飙升至 180 元"),
    )
    claims = (
        RootCauseClaim(
            claim_id="c1",
            statement="服饰·北区采购成本突增侵蚀毛利",
            evidence_ids=("margin_drop_trend", "cost_rise_segment"),
        ),
    )
    score = scorer.score(_report(claims, evidence), _ground_truth())
    assert score.diagnosis_correct
    assert score.evidence_completeness == 1.0


def test_segment_terms_stay_literal_strict() -> None:
    claims = (
        RootCauseClaim(
            claim_id="c1",
            statement="北京地区服装类成本上升",
            evidence_ids=("e1",),
        ),
    )
    score = scorer.score(_report(claims, (_evidence("e1", "有位移"),)), _ground_truth())
    assert not score.diagnosis_correct


def test_aggregate_scores_summarizes_accuracy_and_efficiency() -> None:
    evidence = (
        _evidence("margin_drop_trend", "毛利率在 2025-11 明显下降"),
        _evidence("cost_rise_segment", "服饰·北区的单位采购成本上升约 21%"),
    )
    good = scorer.score(
        _report(
            (
                RootCauseClaim(
                    claim_id="c1",
                    statement="毛利率下降主要由服饰·北区的采购成本上升所致",
                    evidence_ids=("margin_drop_trend",),
                ),
            ),
            evidence,
            query_count=5,
        ),
        _ground_truth(),
    )
    refused = scorer.score(_report((), (), query_count=1), _ground_truth())
    summary = aggregate_scores([good, refused])
    assert summary["scenario_count"] == 2
    assert summary["diagnosis_accuracy"] == 0.5
    assert summary["overall_hallucination_rate"] == 0.0
    assert summary["avg_query_count"] == 3.0
