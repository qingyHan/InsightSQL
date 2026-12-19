from __future__ import annotations

import argparse
import json
import os
import re
import signal
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, cast

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None  # type: ignore[assignment]


from evaluation.runners.runtime_bootstrap import configure_evaluation_runtime

_runtime = configure_evaluation_runtime(__file__)
ROOT_DIR = _runtime.root_dir
RUNTIME_DIR = _runtime.runtime_dir

from app.application.query_service_registry import query_service_registry  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.db import SemanticModel  # noqa: E402
from evaluation.datasets.dataset_format import load_evaluation_cases  # noqa: E402
from evaluation.datasets.demo_environment import DEFAULT_SEMANTIC_CONFIG  # noqa: E402
from evaluation.datasets.overlap_audit import build_dataset_overlap_audit  # noqa: E402
from evaluation.metrics.case_classification import is_complex_gate_case  # noqa: E402
from evaluation.metrics.case_outcome import evaluate_case_outcome  # noqa: E402
from evaluation.metrics.contract_gates import ContractGateEvaluator  # noqa: E402
from evaluation.metrics.failure_taxonomy import repair_categories  # noqa: E402
from evaluation.metrics.observability import (  # noqa: E402
    summarize_grounding_evidence_context,
    summarize_repair_taxonomy_attempts,
    summarize_session_stage_timings,
    summarize_trusted_query_observability_contract,
)
from evaluation.metrics.result_quality import (  # noqa: E402
    summarize_result_quality_context,
)
from evaluation.metrics.result_validation import summarize_result_validation_context  # noqa: E402
from evaluation.metrics.slot_level import (  # noqa: E402
    build_slot_level_match_summary,
    summarize_arbitration_rejection_trace,
    summarize_native_slot_decision_consistency_trace,
    summarize_slot_decision_trace,
)
from evaluation.metrics.slot_level import (  # noqa: E402
    expected_reference_ir as resolve_expected_reference_ir,
)
from evaluation.metrics.slot_level import (  # noqa: E402
    expected_slot_payload as resolve_expected_slot_payload,
)
from evaluation.metrics.slot_level import (  # noqa: E402
    expected_time_range as resolve_expected_time_range,
)
from evaluation.metrics.sql_generation_provenance import (  # noqa: E402
    summarize_sql_generation_provenance_steps,
)
from evaluation.metrics.sql_ir_preview import summarize_sql_ir_preview_steps  # noqa: E402
from evaluation.metrics.sql_result_matcher import SQLResultMatchEvaluator  # noqa: E402
from evaluation.reporting.case_report import (  # noqa: E402
    EvaluationCaseReportAssembler,
    EvaluationCaseReportInput,
)
from evaluation.reporting.run_report_writer import EvaluationRunReportWriter  # noqa: E402
from evaluation.reporting.run_summary import EvaluationRunSummaryBuilder  # noqa: E402
from evaluation.runners.case_execution import EvaluationCaseExecutor  # noqa: E402
from evaluation.runners.environment import EvaluationEnvironmentPreparer  # noqa: E402
from evaluation.runners.mode_patches import (  # noqa: E402
    AVAILABLE_MODES,
    apply_evaluation_mode,
)
from evaluation.runners.semantic_config import (  # noqa: E402
    apply_case_semantic_overrides,
    build_semantic_synonym_map,
    load_environment_semantic_config,
    resolve_dataset_path,
    semantic_config_for_mode,
)
from evaluation.runners.session_payload import EvaluationSessionPayload  # noqa: E402
from tests.utils.client import TestClient  # noqa: E402

PLACEHOLDER_PATTERN = re.compile(r"<[^<>]+>")


class EvaluationRunner:
    def __init__(self) -> None:
        self.runtime_dir = RUNTIME_DIR
        self._environment_semantic_base: dict[str, Any] | None = None
        self._semantic_synonym_map: dict[str, str] = {}
        self._contract_gates = ContractGateEvaluator()
        self._case_executor = EvaluationCaseExecutor()
        self._environment_preparer = EvaluationEnvironmentPreparer(
            runtime_dir=self.runtime_dir,
            root_dir=ROOT_DIR,
        )
        self._run_summary = EvaluationRunSummaryBuilder()
        self._case_report_assembler = EvaluationCaseReportAssembler(self._run_summary)
        self._report_writer = EvaluationRunReportWriter()
        self._sql_result_matcher = SQLResultMatchEvaluator()

    def run(
        self,
        dataset_path: Path,
        *,
        output_path: Path | None = None,
        mode: str = "full",
        case_ids: set[str] | None = None,
        complex_suite: bool = False,
        limit: int | None = None,
        case_timeout_seconds: float | None = None,
        abort_after_consecutive_timeouts: int = 1,
    ) -> dict[str, Any]:
        """Run the evaluation suite.

        ``abort_after_consecutive_timeouts``: 连续多少个 case 超时后中断本轮评测。
        - ``1``（默认）：采用保守中断策略，单个 case 超时即停，避免复用可能崩坏的
          评测环境。适合本地快速验证。
        - ``≥2``：适合 CI 全量评测，容忍偶发单 case 超时，不丢失整个
          shard 剩余 case（修复 2026-05-10 评测 158/183 损伤问题）。
        - ``0`` 或负值：永不中断，全部超时也继续跑。
        """
        self._validate_mode(mode)
        self._environment_semantic_base = None
        dataset_meta, dataset = self._load_dataset(dataset_path)
        dataset = self._filter_dataset_cases(
            dataset,
            case_ids=case_ids,
            complex_suite=complex_suite,
        )
        if limit is not None:
            if limit < 0:
                raise ValueError("limit must be greater than or equal to 0")
            dataset = dataset[:limit]
        dataset_overlap_audit = build_dataset_overlap_audit(dataset, root_dir=ROOT_DIR)

        with self._apply_mode(mode):
            with TestClient(app) as client:
                datasource = self._prepare_environment(
                    client,
                    mode=mode,
                    dataset_path=dataset_path,
                    environment=dataset_meta.get("environment")
                    if isinstance(dataset_meta.get("environment"), dict)
                    else None,
                )
                total = len(dataset)
                cases: list[dict[str, Any]] = []
                iterator = enumerate(dataset, start=1)
                run_start = time.perf_counter()
                failure_count = 0
                if tqdm is not None:
                    pbar = tqdm(iterator, total=total, desc="评测进度", unit="case", ncols=120)
                else:
                    pbar = iterator  # type: ignore[assignment]
                    print(f"[INFO] 开始评测 {total} 个 case ...")
                consecutive_timeouts = 0
                for index, item in pbar:
                    question_preview = str(item.get("question", ""))[:25]
                    if tqdm is not None:
                        elapsed_total = time.perf_counter() - run_start
                        pbar.set_postfix_str(  # type: ignore[union-attr]
                            f"{question_preview} | fail:{failure_count} | {elapsed_total:.0f}s",
                            refresh=True,
                        )
                    else:
                        if index % 10 == 1 or index == total:
                            elapsed_total = time.perf_counter() - run_start
                            print(
                                f"  [{index}/{total}] {question_preview}...  (elapsed: {elapsed_total:.0f}s, failures: {failure_count})"
                            )
                    t0 = time.perf_counter()
                    case_timed_out = False
                    try:
                        with self._case_timeout(case_timeout_seconds):
                            case_report = self._run_case(client, datasource, item, index, mode=mode)
                    except Exception as exc:
                        # CancelledError, TimeoutError 等不应导致整个评测崩溃
                        elapsed = time.perf_counter() - t0
                        case_timed_out = isinstance(exc, TimeoutError)
                        case_report = {
                            "id": item.get("id", f"case_{index}"),
                            "question": str(item.get("question", "")),
                            "completed": False,
                            "error": f"{type(exc).__name__}: {exc}",
                            "timeout": case_timed_out,
                            "failure_root_cause": "T-timeout" if case_timed_out else "E-evaluation",
                            "first_blocking_stage": "timeout" if case_timed_out else "evaluation_error",
                            "case_elapsed_s": round(elapsed, 2),
                        }
                        print(f"\n[WARN] Case {index} 异常跳过: {type(exc).__name__}: {exc}")
                    elapsed = time.perf_counter() - t0
                    case_report["case_elapsed_s"] = round(elapsed, 2)
                    if not case_report.get("completed"):
                        failure_count += 1
                    cases.append(case_report)
                    # 每 10 个 case 增量保存，防止崩溃丢失全部进度
                    if output_path is not None and index % 10 == 0:
                        self._report_writer.write_partial_snapshot(
                            output_path,
                            cases=cases,
                            dataset_path=dataset_path,
                            mode=mode,
                            dataset_meta=dataset_meta,
                        )
                    # 超时中断策略：默认单 case 超时立即 break；CI 可配置为
                    # 连续 N 个 case 超时后才中断，容忍偶发问题。
                    if case_timed_out:
                        consecutive_timeouts += 1
                    else:
                        consecutive_timeouts = 0
                    if (
                        abort_after_consecutive_timeouts > 0
                        and consecutive_timeouts >= abort_after_consecutive_timeouts
                    ):
                        print(
                            f"[WARN] 连续 {consecutive_timeouts} 个 case 超时，达到"
                            f" abort_after_consecutive_timeouts={abort_after_consecutive_timeouts}"
                            " 阈值，中断本轮评测以避免复用可能崩坏的评测环境。"
                        )
                        break
                if tqdm is None:
                    total_elapsed = time.perf_counter() - run_start
                    print(
                        f"[INFO] 评测完成，共 {total} 个 case，耗时 {total_elapsed:.1f}s，失败 {failure_count} 个。"
                    )

        summary = self._run_summary.summarize(cases)
        summary["dataset_exact_overlap_count"] = dataset_overlap_audit["exact_overlap_count"]
        summary["dataset_exact_overlap_unique_question_count"] = dataset_overlap_audit[
            "exact_overlap_unique_question_count"
        ]
        summary["dataset_exact_overlap_source_count"] = dataset_overlap_audit[
            "exact_overlap_source_count"
        ]
        breakdown = self._run_summary.summarize_breakdowns(cases)
        report = {
            "dataset_path": str(dataset_path),
            "mode": mode,
            "case_count": len(cases),
            "summary": summary,
            "breakdown": breakdown,
            "cases": cases,
            "dataset_meta": dataset_meta,
            "dataset_overlap_audit": dataset_overlap_audit,
            "filters": {
                "case_ids": sorted(case_ids or []),
                "complex_suite": bool(complex_suite),
                "limit": limit,
                "case_timeout_seconds": case_timeout_seconds,
                "abort_after_consecutive_timeouts": abort_after_consecutive_timeouts,
            },
        }
        if output_path is not None:
            self._report_writer.write_report(output_path, report)
        return report

    @contextmanager
    def _case_timeout(self, seconds: float | None) -> Iterator[None]:
        if seconds is None or seconds <= 0 or not hasattr(signal, "SIGALRM"):
            yield
            return

        def _raise_timeout(signum: int, frame: Any) -> None:
            del signum, frame
            raise TimeoutError(f"evaluation case exceeded {seconds:g}s")

        previous_handler = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, _raise_timeout)
        signal.setitimer(signal.ITIMER_REAL, seconds)
        try:
            yield
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous_handler)

    def run_ablation(
        self,
        dataset_path: Path,
        *,
        modes: list[str] | None = None,
        output_path: Path | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        dataset_meta, dataset = self._load_dataset(dataset_path)

        selected_modes = modes or list(AVAILABLE_MODES)
        for mode in selected_modes:
            self._validate_mode(mode)

        reports = {mode: self.run(dataset_path, mode=mode, limit=limit) for mode in selected_modes}
        baseline = reports.get("full")
        comparisons = {}
        if baseline is not None:
            baseline_summary = baseline["summary"]
            for mode, report in reports.items():
                if mode == "full":
                    continue
                comparisons[mode] = {
                    "summary": report["summary"],
                    "delta_vs_full": self._run_summary.build_summary_delta(
                        report["summary"], baseline_summary
                    ),
                }

        aggregate_report = {
            "dataset_path": str(dataset_path),
            "case_count": len(dataset),
            "modes": reports,
            "comparisons": comparisons,
            "dataset_meta": dataset_meta,
        }
        if output_path is not None:
            self._report_writer.write_report(output_path, aggregate_report)
        return aggregate_report

    def _load_dataset(self, dataset_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return cast(tuple[dict[str, Any], list[dict[str, Any]]], load_evaluation_cases(dataset_path))

    def _filter_dataset_cases(
        self,
        dataset: list[dict[str, Any]],
        *,
        case_ids: set[str] | None = None,
        complex_suite: bool = False,
    ) -> list[dict[str, Any]]:
        filtered = list(dataset)
        if case_ids:
            filtered = [item for item in filtered if str(item.get("id") or "") in case_ids]
        if complex_suite:
            filtered = [item for item in filtered if self._case_is_complex_gate_case(item)]
        return filtered

    def _case_is_complex_gate_case(self, item: dict[str, Any]) -> bool:
        return bool(is_complex_gate_case(item))

    def _prepare_environment(
        self,
        client: TestClient,
        *,
        mode: str,
        dataset_path: Path,
        environment: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        prepared = self._environment_preparer.prepare(
            client,
            mode=mode,
            dataset_path=dataset_path,
            environment=environment,
            base_semantic_config=self._base_semantic_config,
            upsert_semantic_config=self._upsert_semantic_config,
        )
        self._environment_semantic_base = prepared.environment_semantic_base
        self._semantic_synonym_map = prepared.semantic_synonym_map
        return prepared.datasource

    def _build_semantic_synonym_map(self, semantic_config: dict[str, Any]) -> dict[str, str]:
        return build_semantic_synonym_map(semantic_config)

    def _normalize_semantic_names(self, names: list[str]) -> list[str]:
        """Normalize a list of metric/dimension names through the synonym map."""
        return [self._semantic_synonym_map.get(n, n) for n in names]

    def _run_case(
        self,
        client: TestClient,
        datasource: dict[str, Any],
        item: dict[str, Any],
        index: int,
        *,
        mode: str,
    ) -> dict[str, Any]:
        datasource_id = (
            str(datasource.get("id", "")) if isinstance(datasource, dict) else str(datasource or "")
        )
        question = str(item.get("question", ""))
        expected_raw = item.get("expected")
        expected: dict[str, Any] = expected_raw if isinstance(expected_raw, dict) else {}
        execute = bool(item.get("execute", True))
        semantic_config = self._case_semantic_config(item, mode=mode)
        # 初始化 _prepare_environment 已校验过基线 semantic config，
        # per-case 仅写入相同或微调的配置，无需重复完整 schema 校验
        self._upsert_semantic_config(
            client,
            datasource_id,
            semantic_config,
            allow_invalid=True,
        )

        case_execution = self._case_executor.execute(
            client,
            datasource_id=datasource_id,
            question=question,
            clarification_answers=(
                item.get("clarification_answers")
                if isinstance(item.get("clarification_answers"), dict)
                else {}
            ),
            execute=execute,
        )
        session = case_execution.session
        initial_status = case_execution.initial_status

        session_payload = EvaluationSessionPayload.from_session(session)
        request = session_payload.request
        plan = session_payload.plan
        understanding_trace = session_payload.understanding_trace
        execution_result = session_payload.execution_result
        repair_attempts = session_payload.repair_attempts
        logical_node_types = session_payload.logical_node_types
        sql_draft_payload = session_payload.sql_draft_payload
        sql_draft_steps = session_payload.sql_draft_steps
        sql_ir_preview_summary = summarize_sql_ir_preview_steps(sql_draft_payload)
        sql_generation_provenance_summary = summarize_sql_generation_provenance_steps(
            sql_draft_payload
        )
        slot_decision_summary = summarize_slot_decision_trace(understanding_trace)
        arbitration_rejection_summary = summarize_arbitration_rejection_trace(
            understanding_trace
        )
        native_slot_decision_consistency_summary = (
            summarize_native_slot_decision_consistency_trace(understanding_trace)
        )
        observed_plan_node_types = self._contract_gates.observed_plan_node_types(
            logical_node_types, sql_draft_payload
        )
        logical_plan_guard_codes = session_payload.logical_plan_guard_codes
        repair_category_set = repair_categories(repair_attempts)
        compiler_contract_drift_detected = any(
            code
            in {
                "compiled_dependency_contract_drift",
                "compiled_cross_step_input_drift",
                "compiled_source_step_graph_drift",
                "compiled_wrapper_chain_drift",
                "compiled_post_node_chain_drift",
                "compiled_step_graph_drift",
                "compiled_plan_segment_drift",
            }
            for code in logical_plan_guard_codes
        )
        runtime_dependency_drift_detected = (
            str(execution_result.get("error_type") or "").strip() == "DEPENDENCY_CONTRACT_DRIFT"
        )

        metrics = self._normalize_semantic_names(
            request.get("metrics", []) if isinstance(request.get("metrics"), list) else []
        )
        dimensions = self._normalize_semantic_names(
            request.get("dimensions", []) if isinstance(request.get("dimensions"), list) else []
        )
        grounded_context = session_payload.grounded_context
        token_stats = session_payload.token_stats
        grounding_evidence_summary = summarize_grounding_evidence_context(grounded_context)
        follow_up_context = session_payload.follow_up_context
        result_quality_summary = summarize_result_quality_context(follow_up_context)
        clarification_questions = session_payload.clarification_questions
        clarification_answers_payload = session_payload.clarification_answers
        execution_elapsed_ms = session_payload.execution_elapsed_ms
        stage_timings = summarize_session_stage_timings(
            session,
            execution_elapsed_ms=execution_elapsed_ms,
        )
        planning_completed = session["status"] in {"approval_pending", "completed"}
        execution_evaluated = execute and bool(execution_result)
        placeholder_input_detected = bool(PLACEHOLDER_PATTERN.search(question))
        expected_metrics = self._normalize_semantic_names(
            expected.get("metrics", []) if isinstance(expected.get("metrics"), list) else []
        )
        expected_dimensions = self._normalize_semantic_names(
            expected.get("dimensions", []) if isinstance(expected.get("dimensions"), list) else []
        )
        reference_ir = resolve_expected_reference_ir(item)
        expected_time_range = resolve_expected_time_range(item, expected)
        observed_time_range = (
            request.get("time_range") if isinstance(request.get("time_range"), dict) else None
        )
        expected_filters = resolve_expected_slot_payload(item, expected, reference_ir, "filters")
        observed_filters = request.get("filters") if isinstance(request.get("filters"), list) else []
        expected_metric_filters = resolve_expected_slot_payload(
            item, expected, reference_ir, "metric_filters"
        )
        observed_metric_filters = (
            request.get("metric_filters")
            if isinstance(request.get("metric_filters"), list)
            else []
        )
        repair_attempt_count = len(repair_attempts)
        repair_attempted = repair_attempt_count > 0
        repair_taxonomy_summary = summarize_repair_taxonomy_attempts(repair_attempts)
        trusted_observability_summary = summarize_trusted_query_observability_contract(
            trace_events=session_payload.trace_events,
            semantic_context=session_payload.semantic_context,
            safety_decisions=session_payload.safety_decisions,
            repair_attempts=session_payload.normalized_repair_attempts,
            sql_generation_provenance_summary=sql_generation_provenance_summary,
        )
        sql_result_match, sql_result_detail = self._sql_result_matcher.evaluate(
            item=item,
            datasource=datasource,
            execution_result=execution_result,
            semantic_synonym_map=self._semantic_synonym_map,
        )
        result_validation_summary = summarize_result_validation_context(
            sql_result_match=sql_result_match,
            sql_result_detail=sql_result_detail,
            execution_result=execution_result,
            grounded_context=grounded_context,
            semantic_context=session_payload.semantic_context,
        )
        contract_gate_evaluation = self._contract_gates.evaluate_case_contracts(
            item=item,
            observed_plan_node_types=observed_plan_node_types,
            grounded_context=grounded_context,
            sql_draft_payload=session.get("sql_draft"),
        )
        slot_level_match_summary = build_slot_level_match_summary(
            expected_metrics=expected_metrics,
            expected_dimensions=expected_dimensions,
            observed_metrics=metrics,
            observed_dimensions=dimensions,
            expected_time_range=expected_time_range,
            observed_time_range=observed_time_range,
            expected_filters=expected_filters,
            observed_filters=observed_filters,
            expected_metric_filters=expected_metric_filters,
            observed_metric_filters=observed_metric_filters,
            understanding_trace=understanding_trace,
            semantic_synonym_map=self._semantic_synonym_map,
        )
        case_outcome = evaluate_case_outcome(
            request=request,
            plan=plan,
            expected=expected,
            metrics=metrics,
            dimensions=dimensions,
            expected_metrics=expected_metrics,
            expected_dimensions=expected_dimensions,
            initial_status=initial_status,
            final_status=session["status"],
            planning_completed=planning_completed,
            sql_draft_payload=sql_draft_payload,
            sql_draft_steps=sql_draft_steps,
            sql_result_match=sql_result_match,
            sql_result_detail=sql_result_detail,
            clarification_answer_expected=bool(item.get("clarification_answers")),
            contract_gate_evaluation=contract_gate_evaluation,
        )
        return self._case_report_assembler.build(
            EvaluationCaseReportInput(
                item=item,
                index=index,
                question=question,
                mode=mode,
                expected=expected,
                session=session,
                initial_status=initial_status,
                execute=execute,
                request=request,
                plan=plan,
                understanding_trace=understanding_trace,
                execution_result=execution_result,
                grounded_context=grounded_context,
                token_stats=token_stats,
                metrics=metrics,
                dimensions=dimensions,
                logical_node_types=logical_node_types,
                observed_plan_node_types=observed_plan_node_types,
                clarification_questions=clarification_questions,
                clarification_answers=clarification_answers_payload,
                planning_completed=planning_completed,
                execution_evaluated=execution_evaluated,
                placeholder_input_detected=placeholder_input_detected,
                repair_attempt_count=repair_attempt_count,
                repair_attempted=repair_attempted,
                repair_category_set=repair_category_set,
                compiler_contract_drift_detected=compiler_contract_drift_detected,
                runtime_dependency_drift_detected=runtime_dependency_drift_detected,
                execution_elapsed_ms=execution_elapsed_ms,
                max_wrapper_chain_length=self._contract_gates.max_compiled_chain_length(
                    session.get("sql_draft"),
                    "compiled_wrapper_chain",
                ),
                max_post_node_chain_length=self._contract_gates.max_compiled_chain_length(
                    session.get("sql_draft"),
                    "compiled_post_node_chain",
                ),
                sql_result_match=sql_result_match,
                sql_result_detail=sql_result_detail,
                result_validation_summary=result_validation_summary,
                sql_ir_preview_summary=sql_ir_preview_summary,
                sql_generation_provenance_summary=sql_generation_provenance_summary,
                slot_decision_summary=slot_decision_summary,
                arbitration_rejection_summary=arbitration_rejection_summary,
                grounding_evidence_summary=grounding_evidence_summary,
                result_quality_summary=result_quality_summary,
                native_slot_decision_consistency_summary=(
                    native_slot_decision_consistency_summary
                ),
                slot_level_match_summary=slot_level_match_summary,
                repair_taxonomy_summary=repair_taxonomy_summary,
                trusted_observability_summary=trusted_observability_summary,
                stage_timings=stage_timings,
                contract_gate_evaluation=contract_gate_evaluation,
                case_outcome=case_outcome,
            )
        )

    def _validate_mode(self, mode: str) -> None:
        if mode not in AVAILABLE_MODES:
            raise ValueError(f"未知评测模式: {mode}，可选值: {', '.join(AVAILABLE_MODES)}")

    def _base_semantic_config(self, mode: str) -> dict[str, Any]:
        return semantic_config_for_mode(DEFAULT_SEMANTIC_CONFIG, mode)

    def _semantic_config_base(self, mode: str) -> dict[str, Any]:
        if self._environment_semantic_base is not None:
            base_config = self._environment_semantic_base
        else:
            base_config = DEFAULT_SEMANTIC_CONFIG
        return semantic_config_for_mode(base_config, mode)

    def _case_semantic_config(self, item: dict[str, Any], *, mode: str) -> dict[str, Any]:
        return apply_case_semantic_overrides(self._semantic_config_base(mode), item)

    def _upsert_semantic_config(
        self,
        client: TestClient,
        datasource_id: str,
        config: dict[str, Any],
        *,
        allow_invalid: bool = False,
    ) -> None:
        semantic_response = client.put(
            f"/api/semantic-models/{datasource_id}",
            json={"config": config},
        )
        if semantic_response.is_success:
            return
        if allow_invalid and semantic_response.status_code == 400:
            self._force_seed_semantic_config(datasource_id, config)
            return
        detail = semantic_response.text
        raise RuntimeError(
            f"评测语义配置写入失败: status={semantic_response.status_code}, datasource_id={datasource_id}, detail={detail}"
        )

    def _force_seed_semantic_config(self, datasource_id: str, config: dict[str, Any]) -> None:
        with SessionLocal() as db:
            model = (
                db.query(SemanticModel).filter(SemanticModel.datasource_id == datasource_id).first()
            )
            if model is None:
                model = SemanticModel(
                    tenant_id="default", datasource_id=datasource_id, config_json=config
                )
                db.add(model)
            else:
                model.config_json = config
                model.tenant_id = model.tenant_id or "default"
            db.commit()

    def _load_environment_semantic_config(
        self,
        dataset_path: Path,
        environment: dict[str, Any],
        *,
        mode: str,
    ) -> dict[str, Any]:
        return load_environment_semantic_config(
            dataset_path,
            environment,
            mode=mode,
            default_config=self._base_semantic_config(mode),
            root_dir=ROOT_DIR,
        )

    def _resolve_dataset_path(self, dataset_path: Path, raw_path: Any) -> Path:
        return resolve_dataset_path(dataset_path, raw_path, root_dir=ROOT_DIR)

    def _apply_mode(self, mode: str):
        return apply_evaluation_mode(query_service_registry.query_service, mode)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run InsightSQL evaluation locally without Docker."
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
        default=None,
        help="Path to write evaluation report JSON.",
    )
    parser.add_argument(
        "--mode",
        default="full",
        choices=AVAILABLE_MODES,
        help="Single evaluation mode to run.",
    )
    parser.add_argument(
        "--case-ids",
        default="",
        help="Comma-separated case ids to run as a targeted subset.",
    )
    parser.add_argument(
        "--complex-suite",
        action="store_true",
        help="Run only join/having/window/CTE/subquery/complex contract gate cases.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of cases to execute after filters.",
    )
    parser.add_argument(
        "--case-timeout-seconds",
        type=float,
        default=float(os.environ.get("INSIGHTSQL_EVAL_CASE_TIMEOUT_SECONDS", "0") or 0),
        help="Optional wall-clock timeout per case; 0 disables the timeout.",
    )
    parser.add_argument(
        "--abort-after-consecutive-timeouts",
        type=int,
        default=int(
            os.environ.get("INSIGHTSQL_EVAL_ABORT_AFTER_CONSECUTIVE_TIMEOUTS", "1") or 1
        ),
        help=(
            "连续多少个 case 超时后中断本轮评测。默认 1（单个超时即停，采用保守策略）。"
            " CI 全量评测推荐设为 3，容忍单个 outlier case。设为 0 或负值则永不中断。"
        ),
    )
    parser.add_argument(
        "--ablation",
        action="store_true",
        help="Run all ablation modes and generate a comparative report.",
    )
    parser.add_argument(
        "--modes",
        default=",".join(AVAILABLE_MODES),
        help="Comma-separated mode list for ablation runs.",
    )
    args = parser.parse_args()

    runner = EvaluationRunner()
    reports_dir = Path(__file__).resolve().parents[1] / "reports"
    default_output = (
        reports_dir / "ablation-latest.json"
        if args.ablation
        else reports_dir / "latest.json"
    )
    output_path = Path(args.output) if args.output else default_output
    if args.ablation:
        modes = [item.strip() for item in args.modes.split(",") if item.strip()]
        report = runner.run_ablation(
            Path(args.dataset), modes=modes, output_path=output_path, limit=args.limit
        )
        baseline = report["modes"].get("full", {})
        print(
            json.dumps(
                {"full": baseline.get("summary", {}), "comparisons": report["comparisons"]},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        case_ids = {item.strip() for item in args.case_ids.split(",") if item.strip()}
        report = runner.run(
            Path(args.dataset),
            output_path=output_path,
            mode=args.mode,
            case_ids=case_ids or None,
            complex_suite=bool(args.complex_suite),
            limit=args.limit,
            case_timeout_seconds=args.case_timeout_seconds or None,
            abort_after_consecutive_timeouts=args.abort_after_consecutive_timeouts,
        )
        print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
