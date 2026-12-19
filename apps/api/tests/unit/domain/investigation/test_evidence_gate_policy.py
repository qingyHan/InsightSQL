"""Evidence-Gate 门禁策略测试。

覆盖根因论断的证据门禁契约：无证据论断被拒绝、引用缺失或空结论证据被拒绝、
enforce 剔除违规论断、必需证据缺口清单准确。
"""

from __future__ import annotations

from app.domain.investigation.contracts import EvidenceRecord, RootCauseClaim
from app.domain.investigation.evidence_gate_policy import EvidenceGatePolicy

gate = EvidenceGatePolicy()


def _evidence(evidence_id: str, finding: str = "观测到显著位移") -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        description="测试证据",
        sql="SELECT 1",
        bind_params={},
        row_count=1,
        finding=finding,
    )


def test_claim_without_evidence_is_rejected() -> None:
    claim = RootCauseClaim(claim_id="c1", statement="无证据结论", evidence_ids=())
    violations = gate.validate([claim], [])
    assert violations and violations[0]["reason"] == "claim_without_evidence"


def test_claim_with_missing_or_empty_evidence_is_rejected() -> None:
    claims = [
        RootCauseClaim(claim_id="c1", statement="引用缺失证据", evidence_ids=("nonexistent",)),
        RootCauseClaim(claim_id="c2", statement="引用空结论证据", evidence_ids=("empty",)),
    ]
    violations = gate.validate(claims, [_evidence("empty", finding="  ")])
    reasons = {violation["reason"] for violation in violations}
    assert reasons == {"evidence_missing", "evidence_empty_finding"}


def test_enforce_drops_violating_claims_and_keeps_supported_ones() -> None:
    supported = RootCauseClaim(
        claim_id="ok", statement="有证据结论", evidence_ids=("e1",)
    )
    unsupported = RootCauseClaim(claim_id="bad", statement="无证据结论", evidence_ids=())
    accepted, violations = gate.enforce([supported, unsupported], [_evidence("e1")])
    assert [claim.claim_id for claim in accepted] == ["ok"]
    assert {violation["claim_id"] for violation in violations} == {"bad"}


def test_missing_required_evidence_reports_gap() -> None:
    missing = gate.missing_required_evidence(
        ["margin_drop_trend", "cost_rise_segment"],
        [_evidence("margin_drop_trend")],
    )
    assert missing == ["cost_rise_segment"]
