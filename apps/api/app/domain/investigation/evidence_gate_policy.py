"""Evidence-Gate 门禁策略：无证据支撑的根因论断必须被拒绝输出。

这是 Evidence-Gated Investigation 机制的强制边界：
- 每条根因论断必须引用至少一条存在且带有非空观测结论的证据；
- 引用了缺失/空证据的论断被剔除并记录违规；
- 报告要求的关键证据缺失时给出缺口清单。
门禁是硬约束：调用方必须使用 enforce 的输出，不允许绕过。
"""

from __future__ import annotations

from app.domain.investigation.contracts import EvidenceRecord, RootCauseClaim


class EvidenceGatePolicy:
    """根因论断的证据门禁。"""

    def validate(
        self,
        claims: list[RootCauseClaim],
        evidence: list[EvidenceRecord],
    ) -> list[dict[str, str]]:
        """返回违规清单；空列表表示全部论断均有有效证据支撑。"""
        evidence_map = {record.evidence_id: record for record in evidence}
        violations: list[dict[str, str]] = []
        for claim in claims:
            if not claim.evidence_ids:
                violations.append(
                    {
                        "claim_id": claim.claim_id,
                        "reason": "claim_without_evidence",
                        "detail": "根因论断未引用任何证据",
                    }
                )
                continue
            for evidence_id in claim.evidence_ids:
                record = evidence_map.get(evidence_id)
                if record is None:
                    violations.append(
                        {
                            "claim_id": claim.claim_id,
                            "reason": "evidence_missing",
                            "detail": f"引用的证据不存在：{evidence_id}",
                        }
                    )
                elif not record.finding.strip():
                    violations.append(
                        {
                            "claim_id": claim.claim_id,
                            "reason": "evidence_empty_finding",
                            "detail": f"引用的证据无观测结论：{evidence_id}",
                        }
                    )
        return violations

    def enforce(
        self,
        claims: list[RootCauseClaim],
        evidence: list[EvidenceRecord],
    ) -> tuple[list[RootCauseClaim], list[dict[str, str]]]:
        """剔除违规论断，返回（通过门禁的论断, 违规清单）。"""
        violations = self.validate(claims, evidence)
        violating_claim_ids = {violation["claim_id"] for violation in violations}
        accepted = [claim for claim in claims if claim.claim_id not in violating_claim_ids]
        return accepted, violations

    def missing_required_evidence(
        self,
        required_evidence_ids: list[str],
        evidence: list[EvidenceRecord],
    ) -> list[str]:
        """报告级完整性检查：要求的关键证据中缺失或无结论的部分。"""
        available = {
            record.evidence_id for record in evidence if record.finding.strip()
        }
        return [
            evidence_id for evidence_id in required_evidence_ids if evidence_id not in available
        ]
