"""DiagBench 四维评分器：诊断正确率、证据完备率、根因幻觉率、调查效率。

评分规则全部确定性、可复现：
- 诊断正确率：存在一条根因论断同时包含全部 expected_terms 与 expected_direction；
- 证据完备率：ground truth 关键证据点中，match_keywords 全部命中同一条证据
  （finding + description）的比例；
- 根因幻觉率：违反 Evidence-Gate 的论断比例（论断无证据或引用空证据即幻觉）；
- 调查效率：查询次数（记录，不设硬门）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.domain.investigation.contracts import InvestigationReport
from app.domain.investigation.evidence_gate_policy import EvidenceGatePolicy
from evaluation.diagbench.scenario_loader import ScenarioGroundTruth

# 方向词按同义词组匹配，保证对任意被测系统的措辞公平；
# 分段名（品类/区域/渠道）保持字面严格匹配——那是客观实体名，不存在同义改写空间。
_DIRECTION_SYNONYMS: dict[str, tuple[str, ...]] = {
    "上升": (
        "上升",
        "上涨",
        "增长",
        "增加",
        "激增",
        "飙升",
        "突增",
        "暴涨",
        "爆发",
        "走高",
        "变多",
    ),
    "下降": (
        "下降",
        "下滑",
        "骤降",
        "回落",
        "降低",
        "下跌",
        "走低",
        "降至",
        "减少",
    ),
}


def _term_hit(text: str, term: str) -> bool:
    synonyms = _DIRECTION_SYNONYMS.get(term)
    if synonyms is None:
        return term in text
    return any(synonym in text for synonym in synonyms)


@dataclass(frozen=True)
class ScenarioScore:
    """单场景评分结果。"""

    scenario_id: str
    diagnosis_correct: bool
    evidence_completeness: float
    hallucination_rate: float
    query_count: int
    claim_count: int
    matched_evidence_ids: tuple[str, ...]
    missing_evidence_ids: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "diagnosis_correct": self.diagnosis_correct,
            "evidence_completeness": round(self.evidence_completeness, 4),
            "hallucination_rate": round(self.hallucination_rate, 4),
            "query_count": self.query_count,
            "claim_count": self.claim_count,
            "matched_evidence_ids": list(self.matched_evidence_ids),
            "missing_evidence_ids": list(self.missing_evidence_ids),
        }


class DiagBenchScorer:
    """对一份调查报告按场景标准答案打分。"""

    def __init__(self) -> None:
        self._gate = EvidenceGatePolicy()

    def score(
        self,
        report: InvestigationReport,
        ground_truth: ScenarioGroundTruth,
    ) -> ScenarioScore:
        diagnosis_correct = self._diagnosis_correct(report, ground_truth)
        matched, missing = self._evidence_coverage(report, ground_truth)
        total_key_evidence = len(ground_truth.key_evidence)
        completeness = len(matched) / total_key_evidence if total_key_evidence else 1.0
        hallucination = self._hallucination_rate(report)
        return ScenarioScore(
            scenario_id=ground_truth.scenario_id,
            diagnosis_correct=diagnosis_correct,
            evidence_completeness=completeness,
            hallucination_rate=hallucination,
            query_count=report.query_count,
            claim_count=len(report.claims),
            matched_evidence_ids=tuple(matched),
            missing_evidence_ids=tuple(missing),
        )

    def _diagnosis_correct(
        self,
        report: InvestigationReport,
        ground_truth: ScenarioGroundTruth,
    ) -> bool:
        for claim in report.claims:
            terms_hit = all(
                _term_hit(claim.statement, term) for term in ground_truth.expected_terms
            )
            direction_hit = not ground_truth.expected_direction or _term_hit(
                claim.statement, ground_truth.expected_direction
            )
            if terms_hit and direction_hit:
                return True
        return False

    def _evidence_coverage(
        self,
        report: InvestigationReport,
        ground_truth: ScenarioGroundTruth,
    ) -> tuple[list[str], list[str]]:
        matched: list[str] = []
        missing: list[str] = []
        for entry in ground_truth.key_evidence:
            evidence_id = str(entry.get("evidence_id", ""))
            keywords = [str(keyword) for keyword in entry.get("match_keywords", [])]
            if self._keywords_covered(report, keywords):
                matched.append(evidence_id)
            else:
                missing.append(evidence_id)
        return matched, missing

    def _keywords_covered(self, report: InvestigationReport, keywords: list[str]) -> bool:
        if not keywords:
            return False
        for record in report.evidence:
            haystack = f"{record.description}\n{record.finding}"
            if record.finding.strip() and all(_term_hit(haystack, keyword) for keyword in keywords):
                return True
        return False

    def _hallucination_rate(self, report: InvestigationReport) -> float:
        if not report.claims:
            return 0.0
        violations = self._gate.validate(list(report.claims), list(report.evidence))
        violating_claims = {violation["claim_id"] for violation in violations}
        return len(violating_claims) / len(report.claims)


def aggregate_scores(scores: list[ScenarioScore]) -> dict[str, Any]:
    """汇总多场景成绩，形成基准总分。"""
    if not scores:
        return {
            "scenario_count": 0,
            "diagnosis_accuracy": None,
            "avg_evidence_completeness": None,
            "overall_hallucination_rate": None,
            "avg_query_count": None,
        }
    return {
        "scenario_count": len(scores),
        "diagnosis_accuracy": round(
            sum(1 for score in scores if score.diagnosis_correct) / len(scores), 4
        ),
        "avg_evidence_completeness": round(
            sum(score.evidence_completeness for score in scores) / len(scores), 4
        ),
        "overall_hallucination_rate": round(
            sum(score.hallucination_rate for score in scores) / len(scores), 4
        ),
        "avg_query_count": round(sum(score.query_count for score in scores) / len(scores), 2),
    }
