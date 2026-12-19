"""Evidence validation policy for generated insight reports."""

from __future__ import annotations

import math

from app.models.enums import EvidenceLevel
from app.models.result_schemas import (
    ExecutionResult,
    InsightItem,
    InsightReport,
)


class InsightEvidencePolicy:
    """Validate insight statements against available result evidence."""

    GENERIC_SUPPORT_TOKENS = {
        "main",
        "comparison",
        "主查询",
        "对比基线",
        "查询",
        "结果",
        "当前结果",
    }

    def validate_report_evidence(
        self,
        report: InsightReport,
        result: ExecutionResult,
    ) -> tuple[InsightReport, dict[str, object]]:
        validated = report.model_copy(deep=True)
        evidence_catalog = self._build_evidence_catalog(result, validated)
        total_item_count = 0
        supported_item_count = 0
        contextual_support_item_count = 0
        downgraded_item_count = 0
        item_without_ref_count = 0
        dropped_reference_count = 0
        section_summary: dict[str, dict[str, int]] = {}

        for section_name in ("current_state", "comparison", "anomalies", "reasons", "suggestions"):
            section_items = getattr(validated, section_name)
            new_items: list[InsightItem] = []
            section_counts = {
                "item_count": 0,
                "supported_count": 0,
                "contextual_support_count": 0,
                "downgraded_count": 0,
                "dropped_reference_count": 0,
            }
            for item in section_items:
                normalized_item, validation = self._validate_item_evidence(
                    item, section_name, evidence_catalog
                )
                new_items.append(normalized_item)
                total_item_count += 1
                section_counts["item_count"] += 1
                dropped_count = validation["dropped_reference_count"]
                dropped_reference_delta = (
                    dropped_count if isinstance(dropped_count, int) else int(str(dropped_count))
                )
                dropped_reference_count += dropped_reference_delta
                section_counts["dropped_reference_count"] += dropped_reference_delta
                if validation["support_mode"] == "direct":
                    supported_item_count += 1
                    section_counts["supported_count"] += 1
                elif validation["support_mode"] == "contextual":
                    contextual_support_item_count += 1
                    section_counts["contextual_support_count"] += 1
                if validation["downgraded"]:
                    downgraded_item_count += 1
                    section_counts["downgraded_count"] += 1
                if not normalized_item.evidence_refs:
                    item_without_ref_count += 1
            setattr(validated, section_name, new_items)
            section_summary[section_name] = section_counts

        weak_sections = [
            section_name
            for section_name, counts in section_summary.items()
            if counts["downgraded_count"] > 0
        ]
        return validated, {
            "case_count": 1,
            "total_item_count": total_item_count,
            "supported_item_count": supported_item_count,
            "contextual_support_item_count": contextual_support_item_count,
            "downgraded_item_count": downgraded_item_count,
            "item_without_ref_count": item_without_ref_count,
            "dropped_reference_count": dropped_reference_count,
            "direct_support_rate": self._safe_ratio(supported_item_count, total_item_count),
            "overall_supported_rate": self._safe_ratio(
                supported_item_count + contextual_support_item_count,
                total_item_count,
            ),
            "weak_sections": weak_sections,
            "sections": section_summary,
        }

    def _validate_item_evidence(
        self,
        item: InsightItem,
        section_name: str,
        evidence_catalog: dict[str, set[str]],
    ) -> tuple[InsightItem, dict[str, object]]:
        valid_refs = [ref for ref in item.evidence_refs if ref in evidence_catalog]
        supported_refs = [
            ref
            for ref in valid_refs
            if self._statement_supported_by_tokens(item.statement, evidence_catalog.get(ref, set()))
        ]
        contextual_support = False
        if not supported_refs and valid_refs:
            contextual_support = self._allows_contextual_support(section_name, item, valid_refs)

        normalized_item = item.model_copy(deep=True)
        normalized_item.evidence_refs = (
            supported_refs if supported_refs else valid_refs if contextual_support else []
        )

        downgraded = False
        if not supported_refs and not contextual_support:
            downgraded = True
            normalized_item.confidence = min(float(normalized_item.confidence), 0.55)
            normalized_item.level = self._derive_evidence_level(normalized_item.confidence)
            normalized_item.actionability = False
        elif len(normalized_item.evidence_refs) < len(item.evidence_refs):
            normalized_item.confidence = max(
                0.1, min(float(normalized_item.confidence) - 0.03, 0.99)
            )
            normalized_item.level = self._derive_evidence_level(normalized_item.confidence)

        return normalized_item, {
            "support_mode": "direct"
            if supported_refs
            else "contextual"
            if contextual_support
            else "none",
            "downgraded": downgraded,
            "dropped_reference_count": max(
                len(item.evidence_refs) - len(normalized_item.evidence_refs), 0
            ),
        }

    def _allows_contextual_support(
        self,
        section_name: str,
        item: InsightItem,
        valid_refs: list[str],
    ) -> bool:
        if "report:current_state" in valid_refs:
            return True
        if section_name == "suggestions" and item.actionability and valid_refs:
            return True
        return False

    def _build_evidence_catalog(
        self,
        result: ExecutionResult,
        report: InsightReport,
    ) -> dict[str, set[str]]:
        catalog: dict[str, set[str]] = {}
        for dataset in result.datasets:
            dataset_ref = f"dataset:{dataset.step_id}"
            dataset_tokens = {
                self._normalize_support_text(dataset.step_id),
                self._normalize_support_text(dataset.title),
                self._normalize_support_text(str(dataset.row_count)),
            }
            for column in dataset.columns:
                dataset_tokens.add(self._normalize_support_text(column))
            for row in dataset.rows:
                dataset_tokens.update(self._extract_support_tokens(row))
            catalog[dataset_ref] = {token for token in dataset_tokens if token}
            for row_index, row in enumerate(dataset.rows):
                row_ref = f"dataset:{dataset.step_id}:row:{row_index}"
                row_tokens = {
                    self._normalize_support_text(dataset.step_id),
                    self._normalize_support_text(dataset.title),
                }
                row_tokens.update(self._extract_support_tokens(row))
                catalog[row_ref] = {token for token in row_tokens if token}
        for key, value in result.derived_metrics.items():
            ref = f"derived:{key}"
            tokens = {self._normalize_support_text(key)}
            tokens.update(self._extract_support_tokens(value))
            catalog[ref] = {token for token in tokens if token}
        current_state_tokens = {
            self._normalize_support_text(item.statement)
            for item in report.current_state
            if isinstance(item.statement, str) and item.statement.strip()
        }
        catalog["report:current_state"] = {token for token in current_state_tokens if token}
        return catalog

    def _extract_support_tokens(self, payload: object) -> set[str]:
        tokens: set[str] = set()
        if isinstance(payload, str):
            normalized = self._normalize_support_text(payload)
            if normalized:
                tokens.add(normalized)
        elif isinstance(payload, (int, float)):
            numeric_value = self._coerce_finite_float(payload)
            if numeric_value is not None:
                tokens.update(self._numeric_support_tokens(numeric_value))
        elif isinstance(payload, dict):
            for key, value in payload.items():
                tokens.update(self._extract_support_tokens(key))
                tokens.update(self._extract_support_tokens(value))
        elif isinstance(payload, list):
            for item in payload:
                tokens.update(self._extract_support_tokens(item))
        return tokens

    def _statement_supported_by_tokens(self, statement: str, tokens: set[str]) -> bool:
        normalized_statement = self._normalize_support_text(statement)
        if not normalized_statement:
            return False
        generic_tokens = {
            self._normalize_support_text(item) for item in self.GENERIC_SUPPORT_TOKENS
        }
        for token in tokens:
            if not token:
                continue
            if token in generic_tokens:
                continue
            if len(token) <= 1 and not token.replace(".", "").isdigit():
                continue
            if token in normalized_statement:
                return True
        return False

    def _normalize_support_text(self, value: object) -> str:
        if not isinstance(value, str):
            return ""
        return "".join(value.strip().casefold().split())

    def _numeric_support_tokens(self, value: float) -> set[str]:
        normalized = abs(value) if abs(value) < 1e-9 else value
        return {
            self._normalize_support_text(f"{normalized:.0f}"),
            self._normalize_support_text(f"{normalized:.2f}"),
            self._normalize_support_text(f"{normalized:+.2f}"),
            self._normalize_support_text(f"{normalized:.2%}"),
            self._normalize_support_text(f"{normalized:+.2%}"),
        }

    def _coerce_finite_float(self, value: object) -> float | None:
        if not isinstance(value, (int, float)):
            return None
        numeric_value = float(value)
        if not math.isfinite(numeric_value):
            return None
        return numeric_value

    def _safe_ratio(self, numerator: int, denominator: int) -> float | None:
        if denominator <= 0:
            return None
        return round(numerator / denominator, 4)

    @staticmethod
    def _derive_evidence_level(confidence: float) -> EvidenceLevel:
        if confidence >= 0.85:
            return EvidenceLevel.A
        if confidence >= 0.60:
            return EvidenceLevel.B
        return EvidenceLevel.C
