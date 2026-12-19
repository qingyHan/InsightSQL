from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from evaluation.runners.run import EvaluationRunner

SUPPORTED_BACKENDS = [
    "heuristic",
    "local_api",
    "local",
    "api",
    "local_hybrid_api",
    "hybrid",
    "openai",
    "deepseek",
    "compatible_api",
]


def _query_service() -> Any:
    # Import lazily so evaluation.runners.run can install its isolated test settings first.
    from app.application.query_service_registry import query_service_registry

    return query_service_registry.query_service


class BackendBenchmarkRunner:
    def __init__(self) -> None:
        self.runner = EvaluationRunner()

    def run(
        self,
        dataset_path: Path,
        *,
        backends: list[str],
        output_path: Path | None = None,
        mode: str = "full",
        skip_unavailable: bool = True,
        limit: int | None = None,
    ) -> dict[str, Any]:
        reports: dict[str, Any] = {}
        comparisons: dict[str, Any] = {}
        skipped_backends: dict[str, str] = {}

        for backend in backends:
            self._validate_backend(backend)
            unavailable_reason = self._backend_unavailable_reason(backend)
            if unavailable_reason and skip_unavailable:
                skipped_backends[backend] = unavailable_reason
                continue
            with self._apply_backend(backend):
                report = self.runner.run(dataset_path, mode=mode, limit=limit)
            summary = dict(report["summary"])
            trace_summary = self._collect_trace_summary(report["cases"])
            summary.update(trace_summary)
            reports[backend] = {
                "mode": mode,
                "summary": summary,
                "case_count": report["case_count"],
                "breakdown": report["breakdown"],
                "dataset_overlap_audit": report.get("dataset_overlap_audit", {}),
            }

        baseline = reports.get("heuristic") or next(iter(reports.values()), None)
        if baseline is not None:
            baseline_summary = baseline["summary"]
            for backend, report in reports.items():
                if report is baseline:
                    continue
                comparisons[backend] = {
                    "delta_vs_baseline": {
                        key: round(
                            float(report["summary"].get(key, 0.0))
                            - float(baseline_summary.get(key, 0.0)),
                            4,
                        )
                        for key in baseline_summary
                        if isinstance(baseline_summary.get(key), (int, float))
                        and isinstance(report["summary"].get(key), (int, float))
                    }
                }

        payload = {
            "dataset_path": str(dataset_path),
            "mode": mode,
            "backends": reports,
            "comparisons": comparisons,
            "skipped_backends": skipped_backends,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            summary_markdown_path = output_path.with_suffix(".md")
            summary_markdown_path.write_text(
                self.render_markdown_summary(payload), encoding="utf-8"
            )
        return payload

    def render_markdown_summary(self, payload: dict[str, Any]) -> str:
        lines = [
            "# Backend Benchmark Summary",
            "",
            f"- Dataset: `{payload['dataset_path']}`",
            f"- Mode: `{payload['mode']}`",
            "",
            "| Backend | Task Completion | Execution Accuracy | Intent | Metric | Dimension | Repair Recovery | Avg Clarify Turns | Fallback Cases |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for backend, report in payload.get("backends", {}).items():
            summary = report.get("summary", {})
            lines.append(
                "| {backend} | {completed:.4f} | {execution:.4f} | {intent:.4f} | {metric:.4f} | {dimension:.4f} | {repair:.4f} | {clarify:.4f} | {fallback} |".format(
                    backend=backend,
                    completed=float(
                        summary.get("task_completion_rate", summary.get("completed_rate", 0.0))
                    ),
                    execution=float(
                        summary.get(
                            "execution_accuracy", summary.get("execution_success_rate", 0.0)
                        )
                    ),
                    intent=float(summary.get("intent_accuracy", 0.0)),
                    metric=float(summary.get("metric_accuracy", 0.0)),
                    dimension=float(summary.get("dimension_accuracy", 0.0)),
                    repair=float(summary.get("repair_recovery_rate", 0.0)),
                    clarify=float(summary.get("avg_clarification_turn_count", 0.0)),
                    fallback=int(summary.get("fallback_case_count", 0)),
                )
            )
        overlap_rows = []
        for backend, report in payload.get("backends", {}).items():
            audit = report.get("dataset_overlap_audit", {})
            if not isinstance(audit, dict):
                audit = {}
            overlap_rows.append(
                "| {backend} | {risk} | {exact} | {unique} | {sources} |".format(
                    backend=backend,
                    risk=str(audit.get("risk_level", "unknown")),
                    exact=int(audit.get("exact_overlap_count", 0) or 0),
                    unique=int(audit.get("exact_overlap_unique_question_count", 0) or 0),
                    sources=int(audit.get("exact_overlap_source_count", 0) or 0),
                )
            )
        if overlap_rows:
            lines.extend(
                [
                    "",
                    "## Dataset Overlap Audit",
                    "",
                    "| Backend | Risk | Exact Overlaps | Unique Questions | Source Hits |",
                    "|---|---:|---:|---:|---:|",
                    *overlap_rows,
                ]
            )
        if payload.get("skipped_backends"):
            lines.extend(["", "## Skipped Backends", ""])
            for backend, reason in payload["skipped_backends"].items():
                lines.append(f"- `{backend}`: {reason}")
        return "\n".join(lines) + "\n"

    def _collect_trace_summary(self, cases: list[dict[str, Any]]) -> dict[str, Any]:
        provider_counts: dict[str, int] = {}
        model_counts: dict[str, int] = {}
        reason_counts: dict[str, int] = {}
        fallback_case_count = 0
        for item in cases:
            observed = item.get("observed", {}) if isinstance(item.get("observed"), dict) else {}
            trace = (
                observed.get("understanding_trace", {})
                if isinstance(observed.get("understanding_trace"), dict)
                else {}
            )
            provider = str(trace.get("provider", "unknown"))
            model = str(trace.get("model", "unknown"))
            reason = str(trace.get("reason", "unknown"))
            provider_counts[provider] = provider_counts.get(provider, 0) + 1
            model_counts[model] = model_counts.get(model, 0) + 1
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
            if bool(trace.get("used_fallback")):
                fallback_case_count += 1
        return {
            "provider_distribution": provider_counts,
            "model_distribution": model_counts,
            "route_reason_distribution": reason_counts,
            "fallback_case_count": fallback_case_count,
        }

    def _validate_backend(self, backend: str) -> None:
        if backend not in SUPPORTED_BACKENDS:
            raise ValueError(f"未知 backend: {backend}，可选值: {', '.join(SUPPORTED_BACKENDS)}")

    def _backend_unavailable_reason(self, backend: str) -> str | None:
        service = _query_service()
        settings = service.settings
        if backend == "api" and not settings.remote_api_configured():
            return "缺少统一远程 API 配置"
        if backend == "local_api" and not (
            settings.local_llm_base_url and settings.local_llm_model
        ):
            return "缺少本地模型服务配置"
        if backend == "openai" and not settings.openai_api_key:
            return "缺少 OpenAI API Key"
        if backend == "deepseek" and not settings.deepseek_api_key:
            return "缺少 DeepSeek API Key"
        if backend == "compatible_api" and not (
            settings.compatible_api_base_url and settings.compatible_api_model
        ):
            return "缺少第三方远程 API provider 配置"
        if backend == "local" and not (settings.local_llm_base_url and settings.local_llm_model):
            return "缺少本地模型服务配置"
        return None

    @contextmanager
    def _apply_backend(self, backend: str) -> Iterator[None]:
        service = _query_service()
        candidate_holders = [
            service.settings,
            getattr(service.understanding_service.llm_service, "settings", None),
            getattr(
                getattr(service.understanding_service.llm_service, "model_router", None),
                "settings",
                None,
            ),
            getattr(
                getattr(service.understanding_service.llm_service, "provider_service", None),
                "settings",
                None,
            ),
            getattr(service.insight_service.llm_service, "settings", None),
            getattr(
                getattr(service.insight_service.llm_service, "model_router", None), "settings", None
            ),
            getattr(
                getattr(service.insight_service.llm_service, "provider_service", None),
                "settings",
                None,
            ),
        ]
        settings_holders = [
            holder
            for holder in candidate_holders
            if holder is not None and hasattr(holder, "llm_backend")
        ]
        originals = [holder.llm_backend for holder in settings_holders]
        try:
            for holder in settings_holders:
                holder.llm_backend = backend
            yield
        finally:
            for holder, original in zip(settings_holders, originals, strict=True):
                holder.llm_backend = original


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark multiple InsightSQL LLM backends on the same evaluation suite."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "sme_test.json"
        ),
        help="Path to evaluation dataset JSON.",
    )
    parser.add_argument(
        "--backends",
        default="heuristic,local_api",
        help="Comma-separated backend list to compare.",
    )
    parser.add_argument(
        "--mode",
        default="full",
        help="Evaluation mode to reuse from evaluation.runners.run.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "backend"
            / "evaluation"
            / "reports"
            / "backend-benchmark-latest.json"
        ),
        help="Where to write benchmark report JSON.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Do not skip unavailable backends; fail instead.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of cases to execute per backend.",
    )
    args = parser.parse_args()

    runner = BackendBenchmarkRunner()
    backends = [item.strip() for item in args.backends.split(",") if item.strip()]
    report = runner.run(
        Path(args.dataset),
        backends=backends,
        output_path=Path(args.output),
        mode=args.mode,
        skip_unavailable=not args.strict,
        limit=args.limit,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
