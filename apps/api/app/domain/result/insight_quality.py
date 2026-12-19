from __future__ import annotations

from typing import Any

from app.models.result_schemas import (
    ExecutionResult,
    InsightReport,
)


class InsightQualityService:
    """Builds evidence and confidence diagnostics for generated insight reports."""

    def build_summary(
        self,
        report: InsightReport,
        trace: dict[str, object],
        result: ExecutionResult | None = None,
    ) -> dict[str, Any]:
        sections = {
            "current_state": report.current_state,
            "comparison": report.comparison,
            "anomalies": report.anomalies,
            "reasons": report.reasons,
            "suggestions": report.suggestions,
        }
        section_counts = {section: len(items) for section, items in sections.items()}
        statements = [item for items in sections.values() for item in items]
        evidence_ref_count = sum(len(item.evidence_refs) for item in statements)
        actionable_count = sum(1 for item in statements if item.actionability)
        actionable_suggestion_count = sum(1 for item in report.suggestions if item.actionability)
        non_actionable_suggestion_count = max(
            0,
            section_counts["suggestions"] - actionable_suggestion_count,
        )
        suggestion_actionability_coverage = (
            round(actionable_suggestion_count / section_counts["suggestions"], 4)
            if section_counts["suggestions"]
            else 0.0
        )
        confidence_values = [item.confidence for item in statements if item.confidence > 0]
        average_confidence = (
            round(sum(confidence_values) / len(confidence_values), 4)
            if confidence_values
            else 0.0
        )
        unsupported_statement_count = sum(
            1 for item in statements if not item.evidence_refs or item.confidence <= 0
        )
        evidence_ref_drift_samples = self._evidence_ref_drift_samples(
            report,
            result,
        )
        evidence_field_ref_drift_samples = self._evidence_field_ref_drift_samples(
            report,
            result,
        )
        warning_codes: list[str] = []
        if not statements:
            warning_codes.append("no_insight_statement")
        if unsupported_statement_count > 0:
            warning_codes.append("unsupported_insight_statement")
        if bool(trace.get("used_fallback")):
            warning_codes.append("insight_fallback_used")
        if evidence_ref_drift_samples:
            warning_codes.append("insight_evidence_ref_drift")
        if evidence_field_ref_drift_samples:
            warning_codes.append("insight_evidence_field_ref_drift")
        if non_actionable_suggestion_count > 0:
            warning_codes.append("insight_suggestion_without_action")
        return {
            "statement_count": len(statements),
            "section_counts": section_counts,
            "suggestion_count": section_counts["suggestions"],
            "actionable_count": actionable_count,
            "actionable_suggestion_count": actionable_suggestion_count,
            "non_actionable_suggestion_count": non_actionable_suggestion_count,
            "suggestion_actionability_coverage": suggestion_actionability_coverage,
            "evidence_ref_count": evidence_ref_count,
            "unsupported_statement_count": unsupported_statement_count,
            "evidence_ref_drift_count": len(evidence_ref_drift_samples),
            "evidence_ref_drift_samples": evidence_ref_drift_samples[:10],
            "evidence_field_ref_drift_count": len(evidence_field_ref_drift_samples),
            "evidence_field_ref_drift_samples": evidence_field_ref_drift_samples[:10],
            "average_confidence": average_confidence,
            "used_fallback": bool(trace.get("used_fallback")),
            "warning_codes": warning_codes,
            "coverage_status": (
                "supported"
                if (
                    statements
                    and unsupported_statement_count == 0
                    and not evidence_ref_drift_samples
                    and not evidence_field_ref_drift_samples
                    and non_actionable_suggestion_count == 0
                )
                else "needs_review"
            ),
        }

    def _evidence_ref_drift_samples(
        self,
        report: InsightReport,
        result: ExecutionResult | None,
    ) -> list[dict[str, str]]:
        if result is None:
            return []
        dataset_ids = {dataset.step_id for dataset in result.datasets if dataset.step_id}
        samples: list[dict[str, str]] = []
        for section_name, items in (
            ("current_state", report.current_state),
            ("comparison", report.comparison),
            ("anomalies", report.anomalies),
            ("reasons", report.reasons),
            ("suggestions", report.suggestions),
        ):
            for item in items:
                for ref in item.evidence_refs:
                    parsed = self._parse_dataset_ref(ref)
                    if parsed is None:
                        continue
                    if parsed["dataset_id"] in dataset_ids:
                        continue
                    samples.append(
                        {
                            "section": section_name,
                            "reference": ref,
                            "statement": item.statement,
                        }
                    )
        return samples

    def _evidence_field_ref_drift_samples(
        self,
        report: InsightReport,
        result: ExecutionResult | None,
    ) -> list[dict[str, str]]:
        if result is None:
            return []
        dataset_columns = {
            dataset.step_id: set(dataset.columns)
            for dataset in result.datasets
            if dataset.step_id and dataset.columns
        }
        samples: list[dict[str, str]] = []
        for section_name, items in (
            ("current_state", report.current_state),
            ("comparison", report.comparison),
            ("anomalies", report.anomalies),
            ("reasons", report.reasons),
            ("suggestions", report.suggestions),
        ):
            for item in items:
                for ref in item.evidence_refs:
                    parsed = self._parse_dataset_ref(ref)
                    if parsed is None or parsed["field"] is None:
                        continue
                    dataset_id = parsed["dataset_id"]
                    field = parsed["field"]
                    if dataset_id is None:
                        continue
                    columns = dataset_columns.get(dataset_id)
                    if columns is None or field in columns:
                        continue
                    samples.append(
                        {
                            "section": section_name,
                            "reference": ref,
                            "dataset_id": dataset_id,
                            "field": field,
                            "statement": item.statement,
                        }
                    )
        return samples

    @staticmethod
    def _parse_dataset_ref(ref: str) -> dict[str, str | None] | None:
        if not ref.startswith("dataset:"):
            return None
        body = ref.removeprefix("dataset:").strip()
        if not body:
            return None
        head = body.split(":", maxsplit=1)[0]
        dataset_id, dot, field = head.partition(".")
        if not dataset_id:
            return None
        if dot:
            return {"dataset_id": dataset_id, "field": field or None}
        parts = body.split(":")
        if len(parts) >= 3 and parts[1] == "field" and parts[2]:
            return {"dataset_id": parts[0], "field": parts[2]}
        return {"dataset_id": parts[0], "field": None}
