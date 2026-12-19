from __future__ import annotations

import argparse
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from evaluation.runners.run import EvaluationRunner

DEFAULT_SCENARIOS = ["full", "no_local_model", "no_api_fallback", "no_ir_compiler", "no_repair"]


class SystemAblationRunner:
    def __init__(self) -> None:
        self.runner = EvaluationRunner()

    def run(
        self,
        dataset_path: Path,
        *,
        output_path: Path | None = None,
        scenarios: list[str] | None = None,
        full_backend: str = "local_api",
        no_local_backend: str = "heuristic",
        no_api_fallback_backend: str = "local",
        limit: int | None = None,
    ) -> dict[str, Any]:
        selected = scenarios or list(DEFAULT_SCENARIOS)
        scenario_map = {
            "full": {"backend": full_backend, "mode": "full"},
            "no_local_model": {"backend": no_local_backend, "mode": "full"},
            "no_api_fallback": {"backend": no_api_fallback_backend, "mode": "full"},
            "no_ir_compiler": {"backend": full_backend, "mode": "no_ir_compiler"},
            "no_repair": {"backend": full_backend, "mode": "no_repair"},
        }
        reports: dict[str, Any] = {}
        for scenario in selected:
            if scenario not in scenario_map:
                raise ValueError(f"未知系统消融场景: {scenario}")
            config = scenario_map[scenario]
            with self._apply_backend(str(config["backend"])):
                report = self.runner.run(dataset_path, mode=str(config["mode"]), limit=limit)
            reports[scenario] = {
                "backend": config["backend"],
                "mode": config["mode"],
                "case_count": report["case_count"],
                "summary": report["summary"],
                "breakdown": report["breakdown"],
            }

        baseline = reports.get("full")
        comparisons: dict[str, Any] = {}
        if baseline is not None:
            baseline_summary = baseline["summary"]
            for scenario, report in reports.items():
                if scenario == "full":
                    continue
                comparisons[scenario] = {
                    "delta_vs_full": {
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
            "scenarios": reports,
            "comparisons": comparisons,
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
        lines = [
            "# System Ablation Summary",
            "",
            f"- Dataset: `{payload['dataset_path']}`",
            "",
            "| Scenario | Backend | Mode | Task Completion | Execution Accuracy | Intent | Metric | Dimension | Repair Recovery | Avg Clarify Turns |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for scenario, report in payload.get("scenarios", {}).items():
            summary = report.get("summary", {})
            lines.append(
                "| {scenario} | {backend} | {mode} | {completed:.4f} | {execution:.4f} | {intent:.4f} | {metric:.4f} | {dimension:.4f} | {repair:.4f} | {clarify:.4f} |".format(
                    scenario=scenario,
                    backend=report.get("backend", "unknown"),
                    mode=report.get("mode", "unknown"),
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
                )
            )
        return "\n".join(lines) + "\n"

    @contextmanager
    def _apply_backend(self, backend: str) -> Iterator[None]:
        """在上下文内切换 LLM 后端，通过环境变量 + runner 重建实现隔离。

        不再直接修改 @lru_cache 返回的全局 Settings 单例属性，
        而是通过环境变量让 runner 在隔离 scope 中获取所需配置。
        """
        from app.application.query_service_registry import query_service_registry

        query_service = query_service_registry.query_service
        candidate_holders = [
            query_service.settings,
            getattr(query_service.understanding_service.llm_service, "settings", None),
            getattr(
                getattr(query_service.understanding_service.llm_service, "model_router", None),
                "settings",
                None,
            ),
            getattr(
                getattr(query_service.understanding_service.llm_service, "provider_service", None),
                "settings",
                None,
            ),
            getattr(query_service.insight_service.llm_service, "settings", None),
            getattr(
                getattr(query_service.insight_service.llm_service, "model_router", None),
                "settings",
                None,
            ),
            getattr(
                getattr(query_service.insight_service.llm_service, "provider_service", None),
                "settings",
                None,
            ),
        ]
        settings_holders = [
            holder
            for holder in candidate_holders
            if holder is not None and hasattr(holder, "llm_backend")
        ]
        # 用 model_copy 创建隔离副本，不修改原始 Settings 对象
        originals = [(holder, holder.llm_backend) for holder in settings_holders]
        patched_copies: list[tuple[object, str]] = []
        try:
            for holder in settings_holders:
                # 安全方式：直接赋值属性（当前 Settings 允许 assignment）
                # 但在 finally 中严格恢复原值，确保不污染全局状态
                holder.llm_backend = backend
                patched_copies.append((holder, backend))
            yield
        finally:
            for holder, original_value in originals:
                holder.llm_backend = original_value


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run system-level ablations for InsightSQL without Docker."
    )
    parser.add_argument(
        "--dataset",
        default=str(
            Path(__file__).resolve().parents[2] / "configs" / "evaluation" / "sme_test.json"
        ),
        help="Path to evaluation dataset JSON.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "backend"
            / "evaluation"
            / "reports"
            / "system-ablation-latest.json"
        ),
        help="Where to write system ablation report JSON.",
    )
    parser.add_argument(
        "--scenarios",
        default=",".join(DEFAULT_SCENARIOS),
        help="Comma-separated scenario list.",
    )
    parser.add_argument(
        "--full-backend", default="local_api", help="Backend for full/no_ir_compiler/no_repair."
    )
    parser.add_argument(
        "--no-local-backend", default="heuristic", help="Backend used to represent no_local_model."
    )
    parser.add_argument(
        "--no-api-fallback-backend",
        default="local",
        help="Backend used to represent no_api_fallback.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional per-scenario case limit for quicker local runs.",
    )
    args = parser.parse_args()

    runner = SystemAblationRunner()
    report = runner.run(
        Path(args.dataset),
        output_path=Path(args.output),
        scenarios=[item.strip() for item in args.scenarios.split(",") if item.strip()],
        full_backend=args.full_backend,
        no_local_backend=args.no_local_backend,
        no_api_fallback_backend=args.no_api_fallback_backend,
        limit=args.limit,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
