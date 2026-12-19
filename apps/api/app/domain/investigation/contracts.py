"""调查领域契约：问题、预算、证据、根因论断与诊断报告。

Evidence-Gated Investigation 的核心数据结构：根因论断（RootCauseClaim）必须
引用证据记录（EvidenceRecord），报告（InvestigationReport）承载完整证据链，
供 Evidence-Gate 门禁校验与外部审计回放。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class InvestigationQuestion:
    """一次调查的输入：自然语言问题 + 分析时间窗（ISO 日期，左闭右开）。"""

    text: str
    analysis_start: str
    analysis_end: str


@dataclass(frozen=True)
class InvestigationBudget:
    """调查预算：查询次数与单查询行数上限，超出即强制中止。"""

    max_queries: int = 12
    max_rows_per_query: int = 500


@dataclass(frozen=True)
class EvidenceRecord:
    """一条可回放证据：执行过的 SQL、绑定参数、数据摘要与观测结论。"""

    evidence_id: str
    description: str
    sql: str
    bind_params: dict[str, Any]
    row_count: int
    finding: str
    metrics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RootCauseClaim:
    """一条根因论断：陈述必须由 evidence_ids 引用的证据支撑。"""

    claim_id: str
    statement: str
    evidence_ids: tuple[str, ...]
    confidence: float = 0.0


@dataclass(frozen=True)
class InvestigationReport:
    """诊断报告：问题、采用的 playbook、根因论断、完整证据链与预算使用。"""

    question: InvestigationQuestion
    playbook_id: str
    claims: tuple[RootCauseClaim, ...]
    evidence: tuple[EvidenceRecord, ...]
    narrative: str
    query_count: int
    gate_violations: tuple[dict[str, str], ...] = ()

    def evidence_by_id(self) -> dict[str, EvidenceRecord]:
        return {record.evidence_id: record for record in self.evidence}
