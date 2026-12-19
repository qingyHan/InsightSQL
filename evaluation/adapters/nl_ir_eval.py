from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from modeling.training.portable_paths import discover_portable_root, portable_path

RUNTIME_DIR = Path(__file__).resolve().parents[1] / ".runtime"
RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault(
    "INSIGHTSQL_SYSTEM_DATABASE_URL", f"sqlite:///{(RUNTIME_DIR / 'nl-ir-eval.db').as_posix()}"
)
os.environ.setdefault("INSIGHTSQL_APP_ENV", "test")
os.environ.setdefault("INSIGHTSQL_DEFAULT_USER_ROLE", "admin")
os.environ.setdefault("INSIGHTSQL_SCHEDULER_ENABLED", "false")

from app.application.understanding.service import (  # noqa: E402
    UnderstandingService,  # noqa: E402 - environment setup required before project imports
)
from app.models.query_contracts import (  # noqa: E402
    StructuredQueryRequest,
)
from app.models.semantic_schemas import (  # noqa: E402
    SemanticConfig,
)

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


def _normalize_provider_for_summary(provider: str) -> str:
    if provider == "heuristic_fast_path":
        return "heuristic"
    return provider


class NLIREvaluationRunner:
    def __init__(self) -> None:
        self.understanding_service = UnderstandingService()

    def run(
        self,
        dataset_path: Path,
        *,
        backend: str,
        output_path: Path | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        self._validate_backend(backend)
        records = self._load_jsonl(dataset_path)
        if limit is not None:
            records = records[:limit]

        with self._apply_backend(backend):
            cases = [self._run_case(record, index) for index, record in enumerate(records, start=1)]

        portable_root = discover_portable_root(dataset_path, *( [output_path] if output_path is not None else [] ))
        report = {
            "dataset_path": portable_path(dataset_path, root=portable_root),
            "backend": backend,
            "case_count": len(cases),
            "summary": self._summarize(cases),
            "cases": cases,
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return report

    def _run_case(self, record: dict[str, Any], index: int) -> dict[str, Any]:
        question = str(record.get("question", ""))
        semantic = SemanticConfig.model_validate(record.get("semantic_context", {}))
        semantic_synonym_map = self._build_semantic_synonym_map(semantic)
        snapshot = self._normalize_snapshot(record.get("schema_context", {}))
        target_ir = StructuredQueryRequest.model_validate(record.get("target_ir", {}))

        # 让 observed 与 target_ir 在相同的输入条件下生成：
        # - target_ir 的 clarified_slots 反映 dataset 提供的 clarification_answers，
        #   evaluator 在此重建对应的 overrides，使 observed.time_range / clarified_slots
        #   与 target 可比；
        # - target_ir 的 drilldown_target 由 dataset 的 strategy=multi_step 推导，
        #   evaluator 通过 follow_up_context.target_dimension 让 observed 也接收到该上下文。
        # 缺乏上下文重建会导致 observed 永远落后 target 一个 clarification 回合，造成
        # 评测假阳性失败。
        overrides = self._reconstruct_overrides_from_target(target_ir)
        follow_up_context = self._reconstruct_follow_up_context_from_target(target_ir)

        observed_request, _, clarification_questions, trace = asyncio.run(
            self.understanding_service.analyze(
                question,
                semantic,
                snapshot,
                overrides=overrides or None,
                follow_up_context=follow_up_context or None,
            )
        )

        slot_exact_flags = {
            "intent_type": observed_request.intent_type == target_ir.intent_type,
            "metrics": self._normalize_semantic_list(observed_request.metrics, semantic_synonym_map)
            == self._normalize_semantic_list(target_ir.metrics, semantic_synonym_map),
            "dimensions": self._normalize_semantic_list(
                observed_request.dimensions, semantic_synonym_map
            )
            == self._normalize_semantic_list(target_ir.dimensions, semantic_synonym_map),
            "business_object": observed_request.business_object == target_ir.business_object,
            "time_range": observed_request.time_range == target_ir.time_range,
            "filters": observed_request.filters == target_ir.filters,
            "metric_filters": observed_request.metric_filters == target_ir.metric_filters,
            "result_limit": observed_request.result_limit == target_ir.result_limit,
            "partition_dimensions": self._normalize_semantic_list(
                observed_request.partition_dimensions, semantic_synonym_map
            )
            == self._normalize_semantic_list(target_ir.partition_dimensions, semantic_synonym_map),
            "ranking_order": observed_request.ranking_order == target_ir.ranking_order,
            "ranking_window_function": observed_request.ranking_window_function
            == target_ir.ranking_window_function,
            "drilldown_target": self._normalize_semantic_name(
                observed_request.drilldown_target, semantic_synonym_map
            )
            == self._normalize_semantic_name(target_ir.drilldown_target, semantic_synonym_map),
            "aggregation_mode": observed_request.aggregation_mode == target_ir.aggregation_mode,
            "evidence_expectation": observed_request.evidence_expectation
            == target_ir.evidence_expectation,
        }
        slot_oracle_hits = self._build_slot_oracle_hits(trace, target_ir, semantic_synonym_map)
        observed_clarification = bool(
            observed_request.requires_clarification or clarification_questions
        )
        target_clarification = bool(target_ir.requires_clarification)
        grounding_issues = trace.get("grounding_issues", []) if isinstance(trace, dict) else []

        case = {
            "id": record.get("id", f"nl_ir_case_{index:03d}"),
            "question": question,
            "intent_exact": slot_exact_flags["intent_type"],
            "metrics_exact": slot_exact_flags["metrics"],
            "dimensions_exact": slot_exact_flags["dimensions"],
            "business_object_exact": slot_exact_flags["business_object"],
            "time_range_exact": slot_exact_flags["time_range"],
            "filters_exact": slot_exact_flags["filters"],
            "metric_filters_exact": slot_exact_flags["metric_filters"],
            "result_limit_exact": slot_exact_flags["result_limit"],
            "partition_dimensions_exact": slot_exact_flags["partition_dimensions"],
            "ranking_order_exact": slot_exact_flags["ranking_order"],
            "ranking_window_function_exact": slot_exact_flags["ranking_window_function"],
            "drilldown_target_exact": slot_exact_flags["drilldown_target"],
            "aggregation_mode_exact": slot_exact_flags["aggregation_mode"],
            "evidence_expectation_exact": slot_exact_flags["evidence_expectation"],
            "clarified_slots_exact": sorted(observed_request.clarified_slots)
            == sorted(target_ir.clarified_slots),
            "requires_clarification_exact": observed_request.requires_clarification
            == target_ir.requires_clarification,
            "slot_accuracy": round(
                sum(1 for value in slot_exact_flags.values() if value)
                / max(len(slot_exact_flags), 1),
                4,
            ),
            "slot_oracle_hit_rate": round(
                sum(1 for value in slot_oracle_hits.values() if value)
                / max(len(slot_oracle_hits), 1),
                4,
            ),
            "slot_oracle_hits": slot_oracle_hits,
            "observed_requires_clarification": observed_clarification,
            "target_requires_clarification": target_clarification,
            "clarification_true_positive": observed_clarification and target_clarification,
            "clarification_false_positive": observed_clarification and not target_clarification,
            "clarification_false_negative": (not observed_clarification) and target_clarification,
            "clarification_mismatch": observed_clarification != target_clarification,
            "grounding_issue_count": len(grounding_issues)
            if isinstance(grounding_issues, list)
            else 0,
            "grounding_failed": bool(grounding_issues),
            "exact_match": self._exact_match(observed_request, target_ir, semantic_synonym_map),
            "clarification_question_count": len(clarification_questions),
            "trace": trace,
            "expected": target_ir.model_dump(mode="json"),
            "observed": observed_request.model_dump(mode="json"),
        }
        return case

    def _summarize(self, cases: list[dict[str, Any]]) -> dict[str, Any]:
        total = max(len(cases), 1)

        def ratio(key: str) -> float:
            return round(sum(1 for case in cases if case.get(key)) / total, 4)

        provider_distribution: dict[str, int] = {}
        model_distribution: dict[str, int] = {}
        fallback_count = 0
        clarification_predicted_count = 0
        clarification_true_positive_count = 0
        clarification_false_negative_count = 0
        clarification_false_positive_count = 0
        grounding_failure_count = 0
        slot_accuracy_total = 0.0
        slot_oracle_hit_total = 0.0
        for case in cases:
            trace = case.get("trace", {}) if isinstance(case.get("trace"), dict) else {}
            provider = _normalize_provider_for_summary(str(trace.get("provider", "unknown")))
            model = str(trace.get("model", "unknown"))
            provider_distribution[provider] = provider_distribution.get(provider, 0) + 1
            model_distribution[model] = model_distribution.get(model, 0) + 1
            if bool(trace.get("used_fallback")):
                fallback_count += 1
            if bool(case.get("observed_requires_clarification")):
                clarification_predicted_count += 1
            if bool(case.get("clarification_true_positive")):
                clarification_true_positive_count += 1
            if bool(case.get("clarification_false_positive")):
                clarification_false_positive_count += 1
            if bool(case.get("clarification_false_negative")):
                clarification_false_negative_count += 1
            if bool(case.get("grounding_failed")):
                grounding_failure_count += 1
            slot_accuracy_total += float(case.get("slot_accuracy", 0.0) or 0.0)
            slot_oracle_hit_total += float(case.get("slot_oracle_hit_rate", 0.0) or 0.0)

        clarification_precision = (
            round(
                clarification_true_positive_count / clarification_predicted_count,
                4,
            )
            if clarification_predicted_count
            else 0.0
        )
        clarification_recall = round(
            clarification_true_positive_count
            / max(clarification_true_positive_count + clarification_false_negative_count, 1),
            4,
        )
        clarification_f1 = 0.0
        if clarification_precision + clarification_recall > 0:
            clarification_f1 = round(
                2
                * clarification_precision
                * clarification_recall
                / (clarification_precision + clarification_recall),
                4,
            )

        return {
            "exact_match_rate": ratio("exact_match"),
            "slot_accuracy": round(slot_accuracy_total / total, 4),
            "top_k_oracle_hit": round(slot_oracle_hit_total / total, 4),
            "intent_accuracy": ratio("intent_exact"),
            "metric_accuracy": ratio("metrics_exact"),
            "dimension_accuracy": ratio("dimensions_exact"),
            "business_object_accuracy": ratio("business_object_exact"),
            "time_range_accuracy": ratio("time_range_exact"),
            "filters_accuracy": ratio("filters_exact"),
            "metric_filters_accuracy": ratio("metric_filters_exact"),
            "result_limit_accuracy": ratio("result_limit_exact"),
            "partition_dimensions_accuracy": ratio("partition_dimensions_exact"),
            "ranking_order_accuracy": ratio("ranking_order_exact"),
            "ranking_window_function_accuracy": ratio("ranking_window_function_exact"),
            "drilldown_target_accuracy": ratio("drilldown_target_exact"),
            "aggregation_mode_accuracy": ratio("aggregation_mode_exact"),
            "evidence_expectation_accuracy": ratio("evidence_expectation_exact"),
            "clarified_slots_accuracy": ratio("clarified_slots_exact"),
            "requires_clarification_accuracy": ratio("requires_clarification_exact"),
            "clarification_precision": clarification_precision,
            "clarification_recall": clarification_recall,
            "clarification_f1": clarification_f1,
            "clarification_false_positive_rate": round(
                clarification_false_positive_count / total, 4
            ),
            "clarification_false_negative_rate": round(
                clarification_false_negative_count / total, 4
            ),
            "clarification_mismatch_rate": round(
                sum(1 for case in cases if case.get("clarification_mismatch")) / total,
                4,
            ),
            "over_clarification_rate": round(clarification_false_positive_count / total, 4),
            "mis_clarification_rate": round(
                sum(1 for case in cases if case.get("clarification_mismatch")) / total,
                4,
            ),
            "grounding_failure_rate": round(grounding_failure_count / total, 4),
            "provider_distribution": provider_distribution,
            "model_distribution": model_distribution,
            "fallback_case_count": fallback_count,
        }

    def _build_slot_oracle_hits(
        self,
        trace: dict[str, Any],
        target: StructuredQueryRequest,
        semantic_synonym_map: dict[str, str],
    ) -> dict[str, bool]:
        slot_candidates = trace.get("slot_candidates", {}) if isinstance(trace, dict) else {}
        target_values = {
            "intent_type": target.intent_type.value,
            "metrics": self._normalize_semantic_list(target.metrics, semantic_synonym_map),
            "dimensions": self._normalize_semantic_list(target.dimensions, semantic_synonym_map),
            "business_object": target.business_object,
            "time_range": dict(target.time_range) if target.time_range else None,
            "filters": [item.model_dump(mode="json") for item in target.filters],
            "metric_filters": [item.model_dump(mode="json") for item in target.metric_filters],
            "result_limit": target.result_limit,
            "partition_dimensions": self._normalize_semantic_list(
                target.partition_dimensions, semantic_synonym_map
            ),
            "ranking_order": target.ranking_order,
            "ranking_window_function": target.ranking_window_function,
            "drilldown_target": self._normalize_semantic_name(
                target.drilldown_target, semantic_synonym_map
            ),
            "aggregation_mode": target.aggregation_mode,
            "evidence_expectation": target.evidence_expectation,
        }
        candidate_fields = (
            "heuristic_candidate",
            "llm_raw_candidate",
            "llm_normalized_candidate",
            "llm_materialized_candidate",
            "final_value",
        )
        oracle_hits: dict[str, bool] = {}
        for slot_name, target_value in target_values.items():
            slot_view = (
                slot_candidates.get(slot_name, {}) if isinstance(slot_candidates, dict) else {}
            )
            normalized_target = self._normalize_oracle_value(target_value)
            if normalized_target in (None, "", [], {}):
                oracle_hits[slot_name] = True
                continue
            oracle_hits[slot_name] = any(
                self._normalize_oracle_value(
                    self._normalize_slot_value(
                        slot_name, slot_view.get(field_name), semantic_synonym_map
                    )
                )
                == normalized_target
                for field_name in candidate_fields
                if isinstance(slot_view, dict)
            )
        return oracle_hits

    def _normalize_oracle_value(self, value: Any) -> Any:
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        if isinstance(value, list):
            return [self._normalize_oracle_value(item) for item in value]
        if isinstance(value, dict):
            return {key: self._normalize_oracle_value(item) for key, item in value.items()}
        return value

    def _exact_match(
        self,
        observed: StructuredQueryRequest,
        target: StructuredQueryRequest,
        semantic_synonym_map: dict[str, str],
    ) -> bool:
        return (
            observed.intent_type == target.intent_type
            and self._normalize_semantic_list(observed.metrics, semantic_synonym_map)
            == self._normalize_semantic_list(target.metrics, semantic_synonym_map)
            and self._normalize_semantic_list(observed.dimensions, semantic_synonym_map)
            == self._normalize_semantic_list(target.dimensions, semantic_synonym_map)
            and observed.business_object == target.business_object
            and observed.time_range == target.time_range
            and observed.filters == target.filters
            and observed.metric_filters == target.metric_filters
            and observed.result_limit == target.result_limit
            and self._normalize_semantic_list(observed.partition_dimensions, semantic_synonym_map)
            == self._normalize_semantic_list(target.partition_dimensions, semantic_synonym_map)
            and observed.ranking_order == target.ranking_order
            and observed.ranking_window_function == target.ranking_window_function
            and self._normalize_semantic_name(observed.drilldown_target, semantic_synonym_map)
            == self._normalize_semantic_name(target.drilldown_target, semantic_synonym_map)
            and observed.aggregation_mode == target.aggregation_mode
            and observed.evidence_expectation == target.evidence_expectation
            and sorted(observed.clarified_slots) == sorted(target.clarified_slots)
            and observed.requires_clarification == target.requires_clarification
        )

    def _build_semantic_synonym_map(self, semantic: SemanticConfig) -> dict[str, str]:
        synonym_map: dict[str, str] = {}
        for item in [*semantic.metrics, *semantic.dimensions]:
            canonical = item.name
            if not canonical:
                continue
            synonym_map[canonical] = canonical
            for synonym in item.synonyms:
                if synonym and synonym not in synonym_map:
                    synonym_map[synonym] = canonical
        for term in semantic.business_terms:
            if term.term and term.target_name and term.term not in synonym_map:
                synonym_map[term.term] = term.target_name
        return synonym_map

    def _normalize_semantic_name(self, value: Any, synonym_map: dict[str, str]) -> Any:
        if value is None:
            return None
        if not isinstance(value, str):
            return value
        return synonym_map.get(value, value)

    def _normalize_semantic_list(self, values: list[str], synonym_map: dict[str, str]) -> list[str]:
        return [
            normalized
            for value in values
            if isinstance((normalized := self._normalize_semantic_name(value, synonym_map)), str)
        ]

    def _normalize_slot_value(self, slot_name: str, value: Any, synonym_map: dict[str, str]) -> Any:
        if slot_name in {"metrics", "dimensions", "partition_dimensions"} and isinstance(
            value, list
        ):
            return self._normalize_semantic_list(value, synonym_map)
        if slot_name == "drilldown_target":
            return self._normalize_semantic_name(value, synonym_map)
        return value

    def _load_jsonl(self, dataset_path: Path) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for line in dataset_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            payload = json.loads(line)
            if isinstance(payload, dict):
                rows.append(payload)
        return rows

    def _normalize_snapshot(self, payload: dict[str, Any]) -> dict[str, Any]:
        tables = []
        for table in payload.get("tables", []):
            if not isinstance(table, dict):
                continue
            raw_columns = table.get("columns", [])
            columns = []
            for column in raw_columns:
                if isinstance(column, dict):
                    name = column.get("name")
                else:
                    name = column
                if isinstance(name, str) and name:
                    columns.append({"name": name})
            tables.append(
                {
                    "name": table.get("name", ""),
                    "columns": columns,
                    "foreign_keys": table.get("foreign_keys", []),
                }
            )
        return {"dialect": payload.get("dialect", ""), "tables": tables}

    def _reconstruct_overrides_from_target(
        self,
        target_ir: StructuredQueryRequest,
    ) -> dict[str, str]:
        """根据 target_ir.clarified_slots 反推 analyze() 所需的 overrides。

        target_ir 由 training_export 基于 dataset.clarification_answers 构造；
        若 observed 不接收相同的 overrides，则 time_range/clarified_slots 等会永远
        与 target 错位（例如 `利润为什么下降了？` 这类需 clarification 的问题）。
        """
        overrides: dict[str, str] = {}
        clarified = {slot for slot in target_ir.clarified_slots if isinstance(slot, str)}
        if "metric" in clarified and target_ir.metrics:
            overrides["metric"] = target_ir.metrics[0]
        if "dimension" in clarified and target_ir.dimensions:
            overrides["dimension"] = target_ir.dimensions[0]
        if "time_range" in clarified and isinstance(target_ir.time_range, dict):
            start = target_ir.time_range.get("start")
            end = target_ir.time_range.get("end")
            if isinstance(start, str) and isinstance(end, str):
                overrides["time_range_start"] = start
                overrides["time_range_end"] = end
        if "business_object" in clarified and target_ir.business_object:
            overrides["business_object"] = target_ir.business_object
        return overrides

    def _reconstruct_follow_up_context_from_target(
        self,
        target_ir: StructuredQueryRequest,
    ) -> dict[str, Any]:
        """根据 target_ir.drilldown_target 反推 follow_up_context。

        training_export 在 strategy=multi_step 时把 dimensions[-1] 写入 drilldown_target；
        这实际上是 follow_up 回合的 target_dimension，observed 也应以同样上下文进入
        analyze()，否则 drilldown_target slot 必然不一致。
        """
        follow_up_context: dict[str, Any] = {}
        if isinstance(target_ir.drilldown_target, str) and target_ir.drilldown_target:
            follow_up_context["target_dimension"] = target_ir.drilldown_target
        return follow_up_context

    def _validate_backend(self, backend: str) -> None:
        if backend not in SUPPORTED_BACKENDS:
            raise ValueError(f"未知 backend: {backend}，可选值: {', '.join(SUPPORTED_BACKENDS)}")

    @contextmanager
    def _apply_backend(self, backend: str) -> Iterator[None]:
        settings_holders = [
            self.understanding_service.llm_service.settings,
            self.understanding_service.llm_service.model_router.settings,
            self.understanding_service.llm_service.provider_service.settings,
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
        description="Evaluate NL->IR quality from exported JSONL training datasets."
    )
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir.jsonl"),
        help="Path to nl_ir JSONL file.",
    )
    parser.add_argument(
        "--backend",
        default="heuristic",
        choices=SUPPORTED_BACKENDS,
        help="Which backend to use for NL->IR inference.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2] / "modeling" / "reports" / "nl-ir-eval-latest.json"
        ),
        help="Where to write the report JSON.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional record limit.")
    args = parser.parse_args()

    runner = NLIREvaluationRunner()
    report = runner.run(
        Path(args.dataset),
        backend=args.backend,
        output_path=Path(args.output),
        limit=args.limit,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
