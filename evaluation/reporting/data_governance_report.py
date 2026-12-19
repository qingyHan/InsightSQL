from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.datasets.dataset_format import load_evaluation_cases

ROOT = Path(__file__).resolve().parents[2]


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _count_holdout_dataset(path: Path) -> int:
    if not path.exists():
        return 0
    _meta, cases = load_evaluation_cases(path)
    return len(cases)


class DataGovernanceReportBuilder:
    def build(
        self,
        *,
        training_data_report_path: Path,
        mapping_validation_report_path: Path,
        real_holdout_review_validation_path: Path,
        demo_holdout_review_validation_path: Path,
        real_holdout_manifest_path: Path,
        real_holdout_dataset_path: Path,
        demo_holdout_manifest_path: Path,
        demo_holdout_dataset_path: Path,
        contracts_dir: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        training_report = _read_json(training_data_report_path)
        mapping_report = _read_json(mapping_validation_report_path)
        real_review_validation = _read_json(real_holdout_review_validation_path)
        demo_review_validation = _read_json(demo_holdout_review_validation_path)
        real_manifest = _read_json(real_holdout_manifest_path)
        demo_manifest = _read_json(demo_holdout_manifest_path)

        contracts = []
        for path in sorted(contracts_dir.glob("*.json")):
            payload = _read_json(path)
            contracts.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "title": payload.get("title", ""),
                    "version": payload.get("version", payload.get("$schema_version", "")),
                }
            )

        summary = {
            "contract_count": len(contracts),
            "synthetic_record_count": training_report.get("summary", {}).get(
                "synthetic_record_count", 0
            ),
            "session_record_count": training_report.get("summary", {}).get(
                "session_record_count", 0
            ),
            "runtime_feedback_record_count": training_report.get("summary", {}).get(
                "runtime_feedback_record_count", 0
            ),
            "demo_enterprise_record_count": training_report.get("summary", {}).get(
                "demo_enterprise_record_count", 0
            ),
            "combined_record_count": training_report.get("summary", {}).get(
                "combined_record_count", 0
            ),
            "real_holdout_candidate_count": training_report.get("summary", {}).get(
                "real_holdout_candidate_count", 0
            ),
            "real_holdout_reviewed_count": training_report.get("summary", {}).get(
                "real_holdout_reviewed_count", 0
            ),
            "real_holdout_approved_count": max(
                int(training_report.get("summary", {}).get("real_holdout_approved_count", 0) or 0),
                _count_holdout_dataset(real_holdout_dataset_path),
            ),
            "real_holdout_invalid_approved_count": real_review_validation.get("summary", {}).get(
                "invalid_approved_count", 0
            ),
            "demo_holdout_candidate_count": training_report.get("summary", {}).get(
                "demo_enterprise_holdout_candidate_count", 0
            ),
            "demo_holdout_reviewed_count": training_report.get("summary", {}).get(
                "demo_enterprise_holdout_reviewed_count", 0
            ),
            "demo_holdout_approved_count": max(
                int(
                    training_report.get("summary", {}).get(
                        "demo_enterprise_holdout_approved_count", 0
                    )
                    or 0
                ),
                _count_holdout_dataset(demo_holdout_dataset_path),
            ),
            "demo_holdout_invalid_approved_count": demo_review_validation.get("summary", {}).get(
                "invalid_approved_count", 0
            ),
            "mapping_raw_coverage_rate": mapping_report.get("summary", {}).get(
                "raw_coverage_rate", 0.0
            ),
            "mapping_analytics_coverage_rate": mapping_report.get("summary", {}).get(
                "analytics_coverage_rate", 0.0
            ),
        }

        payload = {
            "training_data_report_path": str(training_data_report_path),
            "mapping_validation_report_path": str(mapping_validation_report_path),
            "real_holdout_review_validation_path": str(real_holdout_review_validation_path),
            "demo_holdout_review_validation_path": str(demo_holdout_review_validation_path),
            "real_holdout_manifest_path": str(real_holdout_manifest_path),
            "demo_holdout_manifest_path": str(demo_holdout_manifest_path),
            "contracts": contracts,
            "summary": summary,
            "holdout_status": {
                "real": {
                    "review_validation": real_review_validation,
                    "manifest": real_manifest,
                    "dataset_path": str(real_holdout_dataset_path),
                },
                "demo_enterprise": {
                    "review_validation": demo_review_validation,
                    "manifest": demo_manifest,
                    "dataset_path": str(demo_holdout_dataset_path),
                },
            },
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload["summary"]
        lines = [
            "# 数据治理报告",
            "",
            "## 摘要",
            "",
            f"- 契约数量: `{summary['contract_count']}`",
            f"- 合成导出: `{summary['synthetic_record_count']}`",
            f"- 真实会话导出: `{summary['session_record_count']}`",
            f"- 运行反馈导出: `{summary['runtime_feedback_record_count']}`",
            f"- Demo 企业导出: `{summary['demo_enterprise_record_count']}`",
            f"- 合并导出: `{summary['combined_record_count']}`",
            f"- 真实留出集已批准: `{summary['real_holdout_approved_count']}`",
            f"- 真实留出集异常批准: `{summary['real_holdout_invalid_approved_count']}`",
            f"- Demo 留出集已批准: `{summary['demo_holdout_approved_count']}`",
            f"- Demo 留出集异常批准: `{summary['demo_holdout_invalid_approved_count']}`",
            f"- 原始映射覆盖率: `{summary['mapping_raw_coverage_rate']}`",
            f"- 分析层映射覆盖率: `{summary['mapping_analytics_coverage_rate']}`",
            "",
            "## 契约清单",
            "",
            "| 契约 | 版本 | 路径 |",
            "|---|---|---|",
        ]
        for contract in payload["contracts"]:
            lines.append(
                f"| `{contract['name']}` | `{contract['version'] or '-'}` | `{contract['path']}` |"
            )
        lines.extend(
            [
                "",
                "## 留出集状态",
                "",
                f"- 真实留出集清单: `{payload['real_holdout_manifest_path']}`",
                f"- 真实留出集审核校验: `{payload['real_holdout_review_validation_path']}`",
                f"- Demo 留出集清单: `{payload['demo_holdout_manifest_path']}`",
                f"- Demo 留出集审核校验: `{payload['demo_holdout_review_validation_path']}`",
                "",
            ]
        )
        return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a unified data governance report for InsightSQL."
    )
    parser.add_argument(
        "--training-data-report",
        default=str(ROOT / "modeling" / "reports" / "training-data-report-latest.json"),
    )
    parser.add_argument(
        "--mapping-validation-report",
        default=str(
            ROOT / "modeling" / "reports" / "demo-enterprise-mapping-validation-latest.json"
        ),
    )
    parser.add_argument(
        "--real-holdout-manifest",
        default=str(ROOT / "configs" / "evaluation" / "real_shadow_holdout_manifest.json"),
    )
    parser.add_argument(
        "--real-holdout-review-validation",
        default=str(ROOT / "modeling" / "reports" / "real-holdout-review-validation-latest.json"),
    )
    parser.add_argument(
        "--real-holdout-dataset",
        default=str(ROOT / "configs" / "evaluation" / "real_shadow_holdout.json"),
    )
    parser.add_argument(
        "--demo-holdout-manifest",
        default=str(
            ROOT / "configs" / "evaluation" / "demo_enterprise_shadow_holdout_manifest.json"
        ),
    )
    parser.add_argument(
        "--demo-holdout-review-validation",
        default=str(
            ROOT / "modeling" / "reports" / "demo-enterprise-holdout-review-validation-latest.json"
        ),
    )
    parser.add_argument(
        "--demo-holdout-dataset",
        default=str(ROOT / "configs" / "evaluation" / "demo_enterprise_shadow_holdout.json"),
    )
    parser.add_argument(
        "--contracts-dir",
        default=str(ROOT / "datasets" / "manifests" / "contracts"),
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "data-governance-report-latest.json"),
    )
    args = parser.parse_args()

    payload = DataGovernanceReportBuilder().build(
        training_data_report_path=Path(args.training_data_report),
        mapping_validation_report_path=Path(args.mapping_validation_report),
        real_holdout_review_validation_path=Path(args.real_holdout_review_validation),
        demo_holdout_review_validation_path=Path(args.demo_holdout_review_validation),
        real_holdout_manifest_path=Path(args.real_holdout_manifest),
        real_holdout_dataset_path=Path(args.real_holdout_dataset),
        demo_holdout_manifest_path=Path(args.demo_holdout_manifest),
        demo_holdout_dataset_path=Path(args.demo_holdout_dataset),
        contracts_dir=Path(args.contracts_dir),
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
