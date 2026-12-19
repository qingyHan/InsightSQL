from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from evaluation.datasets.dataset_format import load_evaluation_cases
from evaluation.metrics.provider_classification import is_model_backed_provider
from evaluation.reporting.display_labels import (
    format_runtime_feedback_provider_distribution,
    format_runtime_feedback_type_distribution,
    format_training_data_source_label,
)


def _display_optional(value: Any) -> str:
    text = str(value or "").strip()
    return text if text else "未记录"


def _count_jsonl_rows(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        payload = json.loads(line)
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _count_evaluation_cases(path: Path) -> int:
    if not path.exists():
        return 0
    _meta, cases = load_evaluation_cases(path)
    return len(cases)


def _combined_training_record_count(combined_manifest: dict[str, Any]) -> int:
    combined_files = combined_manifest.get("files", [])
    if not isinstance(combined_files, list):
        return 0
    row_counts = [
        int(item.get("row_count", 0) or 0)
        for item in combined_files
        if isinstance(item, dict)
        and str(item.get("name", "")).endswith(".jsonl")
        and str(item.get("name", "")) != "error_repair.jsonl"
    ]
    return max(row_counts, default=0)


class TrainingDataReportBuilder:
    def build(
        self,
        *,
        exports_dir: Path,
        session_exports_dir: Path,
        runtime_feedback_exports_dir: Path | None = None,
        demo_enterprise_exports_dir: Path | None = None,
        combined_exports_dir: Path | None = None,
        evaluation_dir: Path | None = None,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        export_manifest_path = exports_dir / "manifest.json"
        export_manifest = self._read_json(export_manifest_path)
        session_manifest_path = session_exports_dir / "session_manifest.json"
        session_manifest = self._read_json(session_manifest_path)
        runtime_feedback_exports_dir = (
            runtime_feedback_exports_dir or exports_dir / "runtime_feedback"
        )
        runtime_feedback_manifest = self._read_json(
            runtime_feedback_exports_dir / "runtime_feedback_manifest.json"
        )
        demo_enterprise_exports_dir = demo_enterprise_exports_dir or exports_dir / "demo_enterprise"
        demo_enterprise_manifest = self._read_json(demo_enterprise_exports_dir / "manifest.json")
        combined_exports_dir = combined_exports_dir or exports_dir / "combined"
        combined_manifest = self._read_json(combined_exports_dir / "manifest.json")
        evaluation_dir = evaluation_dir or exports_dir.parents[1] / "configs" / "evaluation"

        payload = {
            "exports_dir": str(exports_dir),
            "session_exports_dir": str(session_exports_dir),
            "runtime_feedback_exports_dir": str(runtime_feedback_exports_dir),
            "demo_enterprise_exports_dir": str(demo_enterprise_exports_dir),
            "combined_exports_dir": str(combined_exports_dir),
            "datasets": {
                "synthetic_exports": self._build_synthetic_section(exports_dir, export_manifest),
                "session_exports": self._build_session_section(
                    session_exports_dir, session_manifest
                ),
                "runtime_feedback_exports": self._build_runtime_feedback_section(
                    runtime_feedback_exports_dir, runtime_feedback_manifest
                ),
                "demo_enterprise_exports": self._build_demo_enterprise_section(
                    demo_enterprise_exports_dir, demo_enterprise_manifest
                ),
                "combined_exports": self._build_combined_section(
                    combined_exports_dir, combined_manifest
                ),
                "derived_assets": self._build_derived_assets_section(exports_dir),
                "real_holdout_assets": self._build_real_holdout_section(evaluation_dir),
                "demo_enterprise_holdout_assets": self._build_demo_enterprise_holdout_section(
                    evaluation_dir
                ),
            },
            "summary": self._build_summary(
                exports_dir,
                session_exports_dir,
                runtime_feedback_exports_dir,
                demo_enterprise_exports_dir,
                combined_exports_dir,
                export_manifest,
                session_manifest,
                runtime_feedback_manifest,
                demo_enterprise_manifest,
                combined_manifest,
                evaluation_dir,
            ),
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
        synthetic = payload["datasets"]["synthetic_exports"]
        session = payload["datasets"]["session_exports"]
        runtime_feedback = payload["datasets"]["runtime_feedback_exports"]
        enterprise = payload["datasets"]["demo_enterprise_exports"]
        combined = payload["datasets"]["combined_exports"]
        derived = payload["datasets"]["derived_assets"]
        real_holdout = payload["datasets"]["real_holdout_assets"]
        enterprise_holdout = payload["datasets"]["demo_enterprise_holdout_assets"]
        summary = payload["summary"]
        lines = [
            "# 训练数据报告",
            "",
            "## 摘要",
            "",
            f"- 合成导出记录: `{summary['synthetic_record_count']}`",
            f"- 真实会话导出记录: `{summary['session_record_count']}`",
            f"- 运行反馈记录: `{summary['runtime_feedback_record_count']}`",
            f"- Demo 企业导出记录: `{summary['demo_enterprise_record_count']}`",
            f"- 合并导出记录: `{summary['combined_record_count']}`",
            f"- 蒸馏候选: `{summary['distillation_candidate_count']}`",
            f"- 蒸馏 NL->IR 样本: `{summary['distilled_record_count']}`",
            f"- 运行反馈偏好样本: `{summary['runtime_feedback_preference_count']}`",
            f"- 运行反馈修订样本: `{summary['runtime_feedback_revision_count']}`",
            f"- 运行反馈指令混合样本: `{summary['runtime_feedback_instruction_mix_count']}`",
            f"- 运行反馈对话混合样本: `{summary['runtime_feedback_chat_mix_count']}`",
            f"- 运行反馈监督混合样本: `{summary['runtime_feedback_supervised_mix_count']}`",
            f"- 错误修复记录: `{summary['error_repair_record_count']}`",
            "",
            "## 合成导出",
            "",
            f"- 源数据集: `{_display_optional(synthetic.get('source_dataset'))}`",
            f"- 用例数: `{synthetic.get('case_count', 0)}`",
            "",
            "| 文件 | 行数 | 说明 |",
            "|---|---:|---|",
        ]
        for item in synthetic.get("files", []):
            lines.append(f"| `{item['name']}` | {item['row_count']} | {item['description']} |")

        lines.extend(
            [
                "",
                "## 会话导出",
                "",
                f"- 完成会话数: `{session.get('session_count', 0)}`",
                f"- 洞察样本数: `{session.get('insight_sample_count', 0)}`",
                "",
                "### 供应商分布",
                "",
            ]
        )
        provider_distribution = session.get("provider_distribution", {})
        if provider_distribution:
            for item in format_runtime_feedback_provider_distribution(
                provider_distribution
            ).split(" · "):
                lines.append(f"- {item}")
        else:
            lines.append("- 暂无会话导出")

        lines.extend(
            [
                "",
                "## 运行反馈导出",
                "",
                f"- 反馈记录: `{runtime_feedback.get('record_count', 0)}`",
                f"- 模型驱动反馈记录: `{runtime_feedback.get('model_backed_record_count', 0)}`",
                f"- 有帮助反馈: `{runtime_feedback.get('helpful_count', 0)}`",
                f"- 无帮助反馈: `{runtime_feedback.get('unhelpful_count', 0)}`",
                f"- 有评论反馈: `{runtime_feedback.get('has_comments', 0)}`",
                "",
                "### 反馈类型分布",
                "",
            ]
        )
        feedback_type_distribution = runtime_feedback.get("feedback_type_distribution", {})
        if feedback_type_distribution:
            for item in format_runtime_feedback_type_distribution(
                feedback_type_distribution
            ).split(" · "):
                lines.append(f"- {item}")
        else:
            lines.append("- 暂无运行反馈导出")

        lines.extend(
            [
                "",
                "## Demo 企业导出",
                "",
                f"- 源数据集: `{_display_optional(enterprise.get('source_dataset'))}`",
                f"- 用例数: `{enterprise.get('case_count', 0)}`",
                "",
                "| 文件 | 行数 | 说明 |",
                "|---|---:|---|",
            ]
        )
        for item in enterprise.get("files", []):
            lines.append(f"| `{item['name']}` | {item['row_count']} | {item['description']} |")

        lines.extend(
            [
                "",
                "## 合并导出",
                "",
                f"- 去重文件数: `{combined.get('file_count', 0)}`",
                "",
                "| 文件 | 行数 | 来源计数 |",
                "|---|---:|---|",
            ]
        )
        for item in combined.get("files", []):
            source_counts = ", ".join(
                f"{format_training_data_source_label(name)}:{count}"
                for name, count in sorted(item.get("source_counts", {}).items())
            )
            lines.append(f"| `{item['name']}` | {item['row_count']} | {source_counts or '-'} |")

        lines.extend(
            [
                "",
                "## 派生产物",
                "",
            ]
        )
        for item in derived.get("files", []):
            lines.append(f"- `{item['name']}`: {item['row_count']} 行")
        lines.extend(
            [
                "",
                "## 真实留出集进展",
                "",
                f"- 候选数: `{real_holdout.get('candidate_count', 0)}`",
                f"- 已复核记录: `{real_holdout.get('reviewed_count', 0)}`",
                f"- 已批准留出用例: `{real_holdout.get('approved_count', 0)}`",
                "",
                "## Demo 企业留出集进展",
                "",
                f"- 候选数: `{enterprise_holdout.get('candidate_count', 0)}`",
                f"- 已复核记录: `{enterprise_holdout.get('reviewed_count', 0)}`",
                f"- 已批准留出用例: `{enterprise_holdout.get('approved_count', 0)}`",
            ]
        )
        lines.append("")
        return "\n".join(lines)

    def _build_synthetic_section(
        self, exports_dir: Path, export_manifest: dict[str, Any]
    ) -> dict[str, Any]:
        descriptions = {
            "nl_ir": "由本地 SME 评测集和期望标签构建的 NL -> IR 标准样本",
            "nl_ir_instruction": "指令风格的 NL -> IR 训练样本",
            "nl_ir_chat": "对话风格的 NL -> IR 训练样本",
            "ir_sql": "基于目标 IR、语义定位和编译器导出的 IR -> SQL 样本",
            "error_repair": "由执行错误、修复策略与最终修复结果构建的错误修复样本",
        }
        files = []
        for key, description in descriptions.items():
            path = self._path_from_manifest(
                exports_dir, export_manifest, key, default_name=f"{key}.jsonl"
            )
            files.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "row_count": _count_jsonl_rows(path),
                    "description": description,
                }
            )
        return {
            "source_dataset": export_manifest.get("dataset_path"),
            "case_count": int(export_manifest.get("case_count", 0) or 0),
            "files": files,
        }

    def _build_demo_enterprise_section(
        self, exports_dir: Path, export_manifest: dict[str, Any]
    ) -> dict[str, Any]:
        descriptions = {
            "nl_ir": "基于 Demo 企业 analytics 评测集导出的 NL -> IR 标准样本",
            "nl_ir_instruction": "指令风格的 Demo 企业 NL -> IR 训练样本",
            "nl_ir_chat": "对话风格的 Demo 企业 NL -> IR 训练样本",
            "ir_sql": "基于 Demo 企业 IR、语义定位和编译器导出的 IR -> SQL 样本",
            "error_repair": "基于 Demo 企业执行反馈构造的错误修复样本",
        }
        files = []
        for key, description in descriptions.items():
            path = self._path_from_manifest(
                exports_dir, export_manifest, key, default_name=f"{key}.jsonl"
            )
            files.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "row_count": _count_jsonl_rows(path),
                    "description": description,
                }
            )
        return {
            "source_dataset": export_manifest.get("dataset_path"),
            "case_count": int(export_manifest.get("case_count", 0) or 0),
            "files": files,
        }

    def _build_combined_section(
        self, exports_dir: Path, manifest: dict[str, Any]
    ) -> dict[str, Any]:
        files = []
        for item in manifest.get("files", []):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name", "unknown"))
            output_path = item.get("output_path")
            files.append(
                {
                    "name": name,
                    "path": str(output_path or (exports_dir / name)),
                    "row_count": int(item.get("row_count", 0) or 0),
                    "source_counts": dict(item.get("source_counts", {}) or {}),
                }
            )
        return {
            "file_count": len(files),
            "files": files,
        }

    def _build_session_section(
        self, session_exports_dir: Path, session_manifest: dict[str, Any]
    ) -> dict[str, Any]:
        files = []
        for key, default_name in (
            ("session_nl_ir", "session_nl_ir.jsonl"),
            ("session_ir_sql", "session_ir_sql.jsonl"),
            ("session_result_insight", "session_result_insight.jsonl"),
        ):
            path = self._path_from_manifest(
                session_exports_dir, session_manifest, key, default_name=default_name
            )
            files.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "row_count": _count_jsonl_rows(path),
                }
            )
        provider_distribution = dict(session_manifest.get("provider_distribution", {}) or {})
        model_distribution = dict(session_manifest.get("model_distribution", {}) or {})
        fallback_session_count = int(session_manifest.get("fallback_session_count", 0) or 0)
        derived = self._derive_session_trace_distribution(
            session_exports_dir / "session_nl_ir.jsonl"
        )
        if not provider_distribution:
            provider_distribution = derived["provider_distribution"]
        if not model_distribution:
            model_distribution = derived["model_distribution"]
        if not fallback_session_count:
            fallback_session_count = derived["fallback_session_count"]
        return {
            "session_count": int(session_manifest.get("session_count", 0) or 0),
            "insight_sample_count": int(session_manifest.get("insight_sample_count", 0) or 0),
            "provider_distribution": provider_distribution,
            "model_distribution": model_distribution,
            "fallback_session_count": fallback_session_count,
            "files": files,
        }

    def _build_runtime_feedback_section(
        self, exports_dir: Path, manifest: dict[str, Any]
    ) -> dict[str, Any]:
        feedback_path = exports_dir / "runtime_feedback.jsonl"
        rows = _read_jsonl(feedback_path)
        feedback_type_distribution: dict[str, int] = {}
        runtime_backend_distribution: dict[str, int] = {}
        provider_distribution: dict[str, int] = {}
        model_backed_record_count = 0
        for row in rows:
            feedback_type = str(row.get("feedback_type", "unknown"))
            feedback_type_distribution[feedback_type] = (
                feedback_type_distribution.get(feedback_type, 0) + 1
            )
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            runtime_backend = str(trace.get("runtime_backend", "unknown"))
            runtime_backend_distribution[runtime_backend] = (
                runtime_backend_distribution.get(runtime_backend, 0) + 1
            )
            understanding_trace = (
                trace.get("understanding_trace", {})
                if isinstance(trace.get("understanding_trace"), dict)
                else {}
            )
            provider = str(understanding_trace.get("provider", "unknown"))
            provider_distribution[provider] = provider_distribution.get(provider, 0) + 1
            if is_model_backed_provider(provider):
                model_backed_record_count += 1
        return {
            "record_count": int(
                manifest.get("record_count", _count_jsonl_rows(feedback_path)) or 0
            ),
            "has_comments": int(manifest.get("has_comments", 0) or 0),
            "helpful_count": int(manifest.get("helpful_count", 0) or 0),
            "unhelpful_count": int(manifest.get("unhelpful_count", 0) or 0),
            "model_backed_record_count": model_backed_record_count,
            "non_model_backed_record_count": max(0, len(rows) - model_backed_record_count),
            "model_backed_provider_count": sum(
                1 for provider in provider_distribution if is_model_backed_provider(provider)
            ),
            "feedback_type_distribution": feedback_type_distribution,
            "runtime_backend_distribution": runtime_backend_distribution,
            "provider_distribution": provider_distribution,
            "files": [
                {
                    "name": feedback_path.name,
                    "path": str(feedback_path),
                    "row_count": _count_jsonl_rows(feedback_path),
                }
            ],
        }

    def _build_derived_assets_section(self, exports_dir: Path) -> dict[str, Any]:
        derived_paths = [
            exports_dir / "distillation_candidates.jsonl",
            exports_dir / "nl_ir_distilled.jsonl",
            exports_dir / "runtime_feedback" / "runtime_feedback_preference.jsonl",
            exports_dir / "runtime_feedback" / "runtime_feedback_revision.jsonl",
            exports_dir
            / "runtime_feedback"
            / "training_pack"
            / "runtime_feedback_instruction_mix.jsonl",
            exports_dir / "runtime_feedback" / "training_pack" / "runtime_feedback_chat_mix.jsonl",
            exports_dir
            / "runtime_feedback"
            / "training_pack"
            / "runtime_feedback_supervised_mix.jsonl",
        ]
        files = [
            {
                "name": path.name,
                "path": str(path),
                "row_count": _count_jsonl_rows(path),
            }
            for path in derived_paths
        ]
        return {"files": files}

    def _build_real_holdout_section(self, evaluation_dir: Path) -> dict[str, Any]:
        candidates_path = evaluation_dir / "real_holdout_candidates.json"
        reviewed_path = evaluation_dir / "real_holdout_candidates.reviewed.json"
        approved_path = evaluation_dir / "real_shadow_holdout.json"
        candidate_count = len(self._read_json(candidates_path).get("candidates", []) or [])
        reviewed_count = len(self._read_json(reviewed_path).get("candidates", []) or [])
        approved_count = _count_evaluation_cases(approved_path)
        return {
            "candidate_count": candidate_count,
            "reviewed_count": reviewed_count,
            "approved_count": approved_count,
            "files": {
                "candidates": str(candidates_path),
                "reviewed": str(reviewed_path),
                "approved": str(approved_path),
            },
        }

    def _build_demo_enterprise_holdout_section(self, evaluation_dir: Path) -> dict[str, Any]:
        candidates_path = evaluation_dir / "demo_enterprise_holdout_candidates.json"
        reviewed_path = evaluation_dir / "demo_enterprise_holdout_candidates.reviewed.json"
        approved_path = evaluation_dir / "demo_enterprise_shadow_holdout.json"
        candidate_count = len(self._read_json(candidates_path).get("candidates", []) or [])
        reviewed_count = len(self._read_json(reviewed_path).get("candidates", []) or [])
        approved_count = _count_evaluation_cases(approved_path)
        return {
            "candidate_count": candidate_count,
            "reviewed_count": reviewed_count,
            "approved_count": approved_count,
            "files": {
                "candidates": str(candidates_path),
                "reviewed": str(reviewed_path),
                "approved": str(approved_path),
            },
        }

    def _build_summary(
        self,
        exports_dir: Path,
        session_exports_dir: Path,
        runtime_feedback_exports_dir: Path,
        demo_enterprise_exports_dir: Path,
        combined_exports_dir: Path,
        export_manifest: dict[str, Any],
        session_manifest: dict[str, Any],
        runtime_feedback_manifest: dict[str, Any],
        demo_enterprise_manifest: dict[str, Any],
        combined_manifest: dict[str, Any],
        evaluation_dir: Path,
    ) -> dict[str, Any]:
        synthetic_count = int(export_manifest.get("case_count", 0) or 0)
        session_count = int(session_manifest.get("session_count", 0) or 0)
        demo_enterprise_count = int(demo_enterprise_manifest.get("case_count", 0) or 0)
        combined_count = _combined_training_record_count(combined_manifest)
        derived_session_trace = self._derive_session_trace_distribution(
            session_exports_dir / "session_nl_ir.jsonl"
        )
        runtime_feedback_section = self._build_runtime_feedback_section(
            runtime_feedback_exports_dir, runtime_feedback_manifest
        )
        return {
            "synthetic_record_count": synthetic_count,
            "session_record_count": session_count,
            "runtime_feedback_record_count": int(
                runtime_feedback_manifest.get(
                    "record_count",
                    _count_jsonl_rows(runtime_feedback_exports_dir / "runtime_feedback.jsonl"),
                )
                or 0
            ),
            "runtime_feedback_model_backed_record_count": int(
                runtime_feedback_section.get("model_backed_record_count", 0) or 0
            ),
            "runtime_feedback_model_backed_provider_count": int(
                runtime_feedback_section.get("model_backed_provider_count", 0) or 0
            ),
            "demo_enterprise_record_count": demo_enterprise_count,
            "combined_record_count": combined_count,
            "distillation_candidate_count": _count_jsonl_rows(
                exports_dir / "distillation_candidates.jsonl"
            ),
            "distilled_record_count": _count_jsonl_rows(exports_dir / "nl_ir_distilled.jsonl"),
            "runtime_feedback_preference_count": _count_jsonl_rows(
                exports_dir / "runtime_feedback" / "runtime_feedback_preference.jsonl"
            ),
            "runtime_feedback_revision_count": _count_jsonl_rows(
                exports_dir / "runtime_feedback" / "runtime_feedback_revision.jsonl"
            ),
            "runtime_feedback_instruction_mix_count": _count_jsonl_rows(
                exports_dir
                / "runtime_feedback"
                / "training_pack"
                / "runtime_feedback_instruction_mix.jsonl"
            ),
            "runtime_feedback_chat_mix_count": _count_jsonl_rows(
                exports_dir
                / "runtime_feedback"
                / "training_pack"
                / "runtime_feedback_chat_mix.jsonl"
            ),
            "runtime_feedback_supervised_mix_count": _count_jsonl_rows(
                exports_dir
                / "runtime_feedback"
                / "training_pack"
                / "runtime_feedback_supervised_mix.jsonl"
            ),
            "error_repair_record_count": _count_jsonl_rows(exports_dir / "error_repair.jsonl"),
            "demo_enterprise_error_repair_record_count": _count_jsonl_rows(
                demo_enterprise_exports_dir / "error_repair.jsonl"
            ),
            "real_holdout_candidate_count": len(
                self._read_json(evaluation_dir / "real_holdout_candidates.json").get(
                    "candidates", []
                )
                or []
            ),
            "real_holdout_reviewed_count": len(
                self._read_json(evaluation_dir / "real_holdout_candidates.reviewed.json").get(
                    "candidates", []
                )
                or []
            ),
            "real_holdout_approved_count": _count_evaluation_cases(
                evaluation_dir / "real_shadow_holdout.json"
            ),
            "demo_enterprise_holdout_candidate_count": len(
                self._read_json(evaluation_dir / "demo_enterprise_holdout_candidates.json").get(
                    "candidates", []
                )
                or []
            ),
            "demo_enterprise_holdout_reviewed_count": len(
                self._read_json(
                    evaluation_dir / "demo_enterprise_holdout_candidates.reviewed.json"
                ).get("candidates", [])
                or []
            ),
            "demo_enterprise_holdout_approved_count": _count_evaluation_cases(
                evaluation_dir / "demo_enterprise_shadow_holdout.json"
            ),
            "has_session_provider_trace": bool(derived_session_trace["provider_distribution"]),
            "session_fallback_count": derived_session_trace["fallback_session_count"],
            "total_named_assets": len(
                [
                    path
                    for path in [
                        exports_dir,
                        session_exports_dir,
                        demo_enterprise_exports_dir,
                        combined_exports_dir,
                    ]
                    if path.exists()
                ]
            ),
        }

    def _derive_session_trace_distribution(self, path: Path) -> dict[str, Any]:
        provider_distribution: dict[str, int] = {}
        model_distribution: dict[str, int] = {}
        fallback_session_count = 0
        for row in _read_jsonl(path):
            trace = row.get("trace", {}) if isinstance(row.get("trace"), dict) else {}
            provider = str(trace.get("provider", "unknown"))
            model = str(trace.get("model", "unknown"))
            provider_distribution[provider] = provider_distribution.get(provider, 0) + 1
            model_distribution[model] = model_distribution.get(model, 0) + 1
            if bool(trace.get("used_fallback")):
                fallback_session_count += 1
        return {
            "provider_distribution": provider_distribution,
            "model_distribution": model_distribution,
            "fallback_session_count": fallback_session_count,
        }

    def _path_from_manifest(
        self,
        base_dir: Path,
        manifest: dict[str, Any],
        key: str,
        *,
        default_name: str,
    ) -> Path:
        raw_path = (manifest.get("files", {}) or {}).get(key)
        if isinstance(raw_path, str) and raw_path:
            candidate = Path(raw_path)
            if candidate.is_absolute():
                return candidate
            return (base_dir / candidate.name).resolve()
        return (base_dir / default_name).resolve()

    def _read_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build a summary report for InsightSQL training datasets."
    )
    parser.add_argument(
        "--exports-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports"),
        help="Path to synthetic export directory.",
    )
    parser.add_argument(
        "--session-exports-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "sessions"),
        help="Path to session export directory.",
    )
    parser.add_argument(
        "--runtime-feedback-exports-dir",
        default=str(
            Path(__file__).resolve().parents[2] / "modeling" / "exports" / "runtime_feedback"
        ),
        help="Path to runtime feedback export directory.",
    )
    parser.add_argument(
        "--demo-enterprise-exports-dir",
        default=str(
            Path(__file__).resolve().parents[2] / "modeling" / "exports" / "demo_enterprise"
        ),
        help="Path to demo_enterprise synthetic export directory.",
    )
    parser.add_argument(
        "--combined-exports-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "combined"),
        help="Path to deduplicated combined export directory.",
    )
    parser.add_argument(
        "--evaluation-dir",
        default=str(Path(__file__).resolve().parents[2] / "configs" / "evaluation"),
        help="Path to evaluation asset directory.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "reports"
            / "training-data-report-latest.json"
        ),
        help="Where to write the JSON report.",
    )
    args = parser.parse_args()

    report = TrainingDataReportBuilder().build(
        exports_dir=Path(args.exports_dir),
        session_exports_dir=Path(args.session_exports_dir),
        runtime_feedback_exports_dir=Path(args.runtime_feedback_exports_dir),
        demo_enterprise_exports_dir=Path(args.demo_enterprise_exports_dir),
        combined_exports_dir=Path(args.combined_exports_dir),
        evaluation_dir=Path(args.evaluation_dir),
        output_path=Path(args.output),
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
