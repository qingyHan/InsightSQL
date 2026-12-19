from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.infrastructure.llm.routing import ModelRoutingService
from evaluation.reporting.display_labels import (
    MODEL_ROUTE_THRESHOLD_ORDER,
    RUNTIME_FEEDBACK_PROVIDER_LABELS,
    format_model_route_case_label,
    format_model_route_threshold_label,
)
from evaluation.reporting.report_metadata import stamp_report_metadata

ROOT = Path(__file__).resolve().parents[2]


def _read_cases(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, dict)]


def _provider_display_label(provider: Any) -> str:
    provider_text = str(provider or "unknown")
    return RUNTIME_FEEDBACK_PROVIDER_LABELS.get(provider_text, provider_text)


def _redacted_decision_payload(decision: Any) -> dict[str, Any]:
    payload = dict(getattr(decision, "__dict__", {}) or {})
    payload["model"] = _provider_display_label(payload.get("provider"))
    payload.pop("input_cost_per_million_tokens", None)
    payload.pop("output_cost_per_million_tokens", None)
    return payload


def _decision_route_label(decision: dict[str, Any]) -> str:
    provider_label = _provider_display_label(decision.get("provider"))
    model_label = str(decision.get("model") or "").strip()
    if model_label and model_label != provider_label:
        return f"{provider_label}/{model_label}"
    return provider_label


class ModelRouteCalibrationBuilder:
    def __init__(self) -> None:
        self.router = ModelRoutingService()

    def build(self, *, dataset_path: Path, output_path: Path | None = None) -> dict[str, Any]:
        cases = _read_cases(dataset_path)
        case_reports: list[dict[str, Any]] = []
        for index, case in enumerate(cases, start=1):
            stage = str(case.get("stage", "understanding"))
            route_score = int(case.get("route_score", 0) or 0)
            attempt_no = int(case.get("attempt_no", 0) or 0)
            decision = self.router.choose(stage, route_score, attempt_no=attempt_no)
            case_reports.append(
                {
                    "id": str(case.get("id", f"route_case_{index:03d}")),
                    "stage": stage,
                    "route_score": route_score,
                    "attempt_no": attempt_no,
                    "expected_tier": case.get("expected_tier"),
                    "decision": _redacted_decision_payload(decision),
                    "review_notes": self._review_notes(
                        decision.provider, decision.used_fallback, route_score, attempt_no
                    ),
                }
            )

        fallback_case_count = sum(
            1 for item in case_reports if item["decision"].get("used_fallback")
        )
        local_case_count = sum(
            1 for item in case_reports if item["decision"].get("provider") == "local"
        )
        api_case_count = sum(
            1 for item in case_reports if item["decision"].get("provider") == "api"
        )
        thresholds = self.router.calibration_provider.get_thresholds()
        suggested_thresholds = self._suggest_thresholds(cases, thresholds)
        payload = {
            "summary": {
                "case_count": len(case_reports),
                "backend": self.router.settings.normalized_llm_backend(),
                "local_llm_route_score_max": thresholds["local_llm_route_score_max"],
                "hybrid_strong_model_threshold": thresholds["hybrid_strong_model_threshold"],
                "local_hybrid_strong_model_threshold": thresholds[
                    "local_hybrid_strong_model_threshold"
                ],
                "fallback_case_count": fallback_case_count,
                "local_case_count": local_case_count,
                "api_case_count": api_case_count,
            },
            "thresholds": {
                "local_llm_route_score_max": thresholds["local_llm_route_score_max"],
                "hybrid_strong_model_threshold": thresholds["hybrid_strong_model_threshold"],
                "local_hybrid_strong_model_threshold": thresholds[
                    "local_hybrid_strong_model_threshold"
                ],
                "retry_attempt_forces_fallback_review": 1,
            },
            "suggested_thresholds": suggested_thresholds,
            "cases": case_reports,
            "dataset_path": str(dataset_path),
            "boundaries": [
                "该报告只校准路由阈值和 fallback 行为，不证明模型理解或 SQL 生成效果。",
                "provider 选择会受当前环境变量、API 凭证和本地模型配置影响。",
                "fallback_case_count 表示路由层使用回退路径，不等价于业务失败。",
            ],
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            stamp_report_metadata(output_path, report_kind="model_route_calibration_report")
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload.get("summary", {})
        backend = str(summary.get("backend", "unknown"))
        backend_label = RUNTIME_FEEDBACK_PROVIDER_LABELS.get(backend, backend)
        lines = [
            "# 模型路由校准",
            "",
            "## 摘要",
            "",
            f"- 用例数: `{summary.get('case_count', 0)}`",
            f"- 当前后端: `{backend_label}`",
            f"- {format_model_route_threshold_label('local_llm_route_score_max')}: `{summary.get('local_llm_route_score_max')}`",
            f"- {format_model_route_threshold_label('hybrid_strong_model_threshold')}: `{summary.get('hybrid_strong_model_threshold')}`",
            f"- {format_model_route_threshold_label('local_hybrid_strong_model_threshold')}: `{summary.get('local_hybrid_strong_model_threshold')}`",
            f"- 本地模型决策: `{summary.get('local_case_count', 0)}`",
            f"- 统一远程 API 决策: `{summary.get('api_case_count', 0)}`",
            f"- 回退决策: `{summary.get('fallback_case_count', 0)}`",
            "",
            "## 建议阈值",
            "",
        ]
        suggested_thresholds = payload.get("suggested_thresholds", {})
        for threshold_key in MODEL_ROUTE_THRESHOLD_ORDER:
            lines.append(
                f"- {format_model_route_threshold_label(threshold_key)}: "
                f"`{suggested_thresholds.get(threshold_key)}`"
            )
        lines.extend(["", "## 用例明细", ""])
        for case in payload.get("cases", []):
            decision = case.get("decision", {})
            fallback_label = "是" if decision.get("used_fallback") else "否"
            lines.append(
                f"- {format_model_route_case_label(str(case.get('id') or 'unknown'))}: "
                f"路由分数=`{case.get('route_score')}` 尝试次数=`{case.get('attempt_no')}` "
                f"-> {_decision_route_label(decision)} / 回退: {fallback_label}"
            )
        lines.append("")
        return "\n".join(lines)

    def _review_notes(
        self, provider: str, used_fallback: bool, route_score: int, attempt_no: int
    ) -> list[str]:
        notes: list[str] = []
        if route_score >= 4 and provider == "heuristic":
            notes.append("高复杂度样例仍由 heuristic 承接，需确认当前环境是否故意关闭模型调用。")
        if used_fallback:
            notes.append(
                "该样例触发 fallback 路由，需在真实运行中结合 provider health 判断是否正常。"
            )
        if attempt_no > 0:
            notes.append("该样例为重试场景，应重点观察是否符合降级与兜底策略。")
        return notes

    def _suggest_thresholds(
        self, cases: list[dict[str, Any]], thresholds: dict[str, int]
    ) -> dict[str, int]:
        local_scores = [
            int(case.get("route_score", 0) or 0)
            for case in cases
            if str(case.get("expected_tier") or "") == "low_complexity_local_eligible"
        ]
        hybrid_api_scores = [
            int(case.get("route_score", 0) or 0)
            for case in cases
            if str(case.get("expected_tier") or "") in {"fallback_or_api_eligible", "api_preferred"}
            and int(case.get("attempt_no", 0) or 0) == 0
        ]
        local_hybrid_api_scores = [
            int(case.get("route_score", 0) or 0)
            for case in cases
            if str(case.get("expected_tier") or "") in {"api_preferred", "retry_fallback"}
        ]
        return {
            "local_llm_route_score_max": (
                max(local_scores) if local_scores else int(thresholds["local_llm_route_score_max"])
            ),
            "hybrid_strong_model_threshold": (
                min(hybrid_api_scores)
                if hybrid_api_scores
                else int(thresholds["hybrid_strong_model_threshold"])
            ),
            "local_hybrid_strong_model_threshold": (
                min(local_hybrid_api_scores)
                if local_hybrid_api_scores
                else int(thresholds["local_hybrid_strong_model_threshold"])
            ),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build model route calibration report.")
    parser.add_argument(
        "--dataset",
        default=str(ROOT / "configs" / "evaluation" / "model_route_calibration.json"),
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "modeling" / "reports" / "model-route-calibration-latest.json"),
    )
    args = parser.parse_args()
    payload = ModelRouteCalibrationBuilder().build(
        dataset_path=Path(args.dataset), output_path=Path(args.output)
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
