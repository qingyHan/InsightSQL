from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.application.insight.service import InsightService
from app.models.result_schemas import (
    ExecutionResult,
    InsightReport,
)
from evaluation.reporting.display_labels import (
    format_insight_evidence_calibration_case_label,
    format_insight_evidence_validation_field_label,
)
from evaluation.reporting.report_metadata import stamp_report_metadata

ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _safe_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_float(value: Any) -> float | None:
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


class InsightEvidenceCalibrationBuilder:
    def __init__(self) -> None:
        self.insight_service = InsightService()

    def build(
        self,
        *,
        dataset_path: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        cases = _read_json(dataset_path)
        case_reports: list[dict[str, Any]] = []
        passed_case_count = 0
        total_supported_item_count = 0
        total_item_count = 0
        total_downgraded_item_count = 0

        for case in cases:
            result = ExecutionResult.model_validate(case.get("result", {}))
            report = InsightReport.model_validate(case.get("report", {}))
            validated_report, validation = self.insight_service.validate_report_evidence(
                report, result
            )
            expected = case.get("expected", {})
            mismatches: list[dict[str, Any]] = []
            for key in (
                "supported_item_count",
                "contextual_support_item_count",
                "downgraded_item_count",
                "dropped_reference_count",
            ):
                if key not in expected:
                    continue
                expected_value = expected.get(key)
                actual_value = validation.get(key)
                if actual_value != expected_value:
                    mismatches.append(
                        {
                            "key": key,
                            "expected": expected_value,
                            "actual": actual_value,
                        }
                    )
            case_ok = not mismatches
            if case_ok:
                passed_case_count += 1
            total_supported_item_count += _safe_int(validation.get("supported_item_count"))
            total_item_count += _safe_int(validation.get("total_item_count"))
            total_downgraded_item_count += _safe_int(validation.get("downgraded_item_count"))
            case_reports.append(
                {
                    "id": str(case.get("id", f"case_{len(case_reports) + 1:03d}")),
                    "title": str(case.get("title", "insight_evidence_case")),
                    "ok": case_ok,
                    "expected": expected,
                    "validation": validation,
                    "mismatches": mismatches,
                    "validated_report": validated_report.model_dump(mode="json"),
                }
            )

        payload = {
            "summary": {
                "case_count": len(case_reports),
                "passed_case_count": passed_case_count,
                "pass_rate": _safe_float(passed_case_count / len(case_reports))
                if case_reports
                else None,
                "supported_item_count": total_supported_item_count,
                "total_item_count": total_item_count,
                "overall_supported_rate": _safe_float(total_supported_item_count / total_item_count)
                if total_item_count
                else None,
                "downgraded_item_count": total_downgraded_item_count,
            },
            "cases": case_reports,
            "dataset_path": str(dataset_path),
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            stamp_report_metadata(output_path, report_kind="insight_evidence_calibration_report")
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload.get("summary", {})
        cases = payload.get("cases", [])
        lines = [
            "# 洞察证据校准",
            "",
            "## 摘要",
            "",
            f"- 用例数: `{summary.get('case_count', 0)}`",
            f"- 通过用例: `{summary.get('passed_case_count', 0)}`",
            f"- 通过率: `{summary.get('pass_rate')}`",
            f"- 支持项: `{summary.get('supported_item_count', 0)}` / `{summary.get('total_item_count', 0)}`",
            f"- 降级项: `{summary.get('downgraded_item_count', 0)}`",
            "",
            "## 用例明细",
            "",
        ]
        for case in cases:
            case_id = str(case.get("id", "case"))
            case_label = format_insight_evidence_calibration_case_label(case_id)
            status_label = "通过" if case.get("ok") else "需复核"
            lines.append(f"- {case_label}: {status_label}")
            mismatches = case.get("mismatches", [])
            if mismatches:
                mismatch_text = ", ".join(
                    f"{format_insight_evidence_validation_field_label(str(item.get('key') or 'unknown'))} "
                    f"期望=`{item.get('expected')}` 实际=`{item.get('actual')}`"
                    for item in mismatches
                    if isinstance(item, dict)
                )
                lines.append(f"  - {mismatch_text}")
        lines.append("")
        return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build insight evidence calibration report.")
    parser.add_argument(
        "--dataset",
        default=str(ROOT / "configs" / "evaluation" / "insight_evidence_calibration.json"),
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "insight-evidence-calibration-latest.json"),
    )
    args = parser.parse_args()

    payload = InsightEvidenceCalibrationBuilder().build(
        dataset_path=Path(args.dataset),
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
