"""Evaluation runner 编排测试。

覆盖 timeout、summary/report、ablation、contract gate、slot-level metrics 和失败阶段归因。
职责边界：验证 evaluation runner 对 datasets、metrics 和 reporting owner 的调用编排与失败归因。
不覆盖真实后端 API 调用、完整 case 数据集执行或评测样本质量评审。
"""

import json
import signal
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest
from evaluation.datasets.overlap_audit import (
    build_dataset_overlap_audit,
    normalize_question_for_overlap,
)
from evaluation.metrics.contract_gates import (
    ContractGateEvaluator,
    reference_sql_has_semantic_limit,
)
from evaluation.metrics.result_quality import summarize_result_quality_context
from evaluation.metrics.slot_level import (
    build_slot_level_match_summary,
    summarize_slot_decision_trace,
)
from evaluation.metrics.sql_ir_preview import summarize_sql_ir_preview_steps
from evaluation.metrics.sql_result_matcher import (
    SQLResultMatchEvaluator,
    normalize_result_dataset_for_compare,
)
from evaluation.reporting.run_summary import EvaluationRunSummaryBuilder
from evaluation.runners.run import EvaluationRunner

from app.domain.planning.plan_contract import PlanContractService
from tests.utils.demo_db import seed_sqlite_demo

CONTRACT_GATES = ContractGateEvaluator()


def _summarize(cases: list[dict[str, Any]]) -> dict[str, Any]:
    return EvaluationRunSummaryBuilder().summarize(cases)


def test_evaluation_runner_case_timeout_context_raises() -> None:
    if not hasattr(signal, "SIGALRM"):
        pytest.skip("SIGALRM is not available on this platform")

    runner = EvaluationRunner()
    with pytest.raises(TimeoutError, match="evaluation case exceeded"):
        with runner._case_timeout(0.01):
            time.sleep(0.05)


def _make_timeout_dataset(tmp_path: Path, n: int) -> Path:
    """生成连续超时回归测试使用的小型评测数据集。"""
    cases = [
        {
            "id": f"case_{i}",
            "question": "最近30天各品类营收情况怎么样？",
            "execute": True,
            "metadata": {"category": "overview", "complexity": "L1"},
            "expected": {
                "intent_type": "overview",
                "metrics": ["营收"],
                "dimensions": ["品类"],
                "requires_clarification": False,
                "strategy": "single_sql",
            },
        }
        for i in range(1, n + 1)
    ]
    p = tmp_path / "tiny.json"
    p.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    return p


def test_evaluation_run_summary_tracks_trusted_query_observability_contract() -> None:
    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": True,
                "execution_evaluated": True,
                "execution_success": True,
                "sql_result_evaluated": True,
                "sql_result_matched": True,
                "result_end_to_end_matched": True,
                "contract_end_to_end_matched": True,
                "strict_end_to_end_matched": True,
                "end_to_end_matched": True,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "trace_event_observed": True,
                "trace_event_count": 2,
                "trace_failed_stage_count": 1,
                "trace_failed_stage_counts": {"execution": 1},
                "trace_failed_event_samples": [
                    {
                        "trace_id": "trace-2",
                        "stage": "execution",
                        "status": "failed",
                        "message": "SQL execution failed",
                        "error_type": "SQLITE_ERROR",
                        "risk_flags": ["runtime_binding_drift"],
                    }
                ],
                "trace_risk_flag_count": 1,
                "trace_stage_counts": {"grounding": 1, "execution": 1},
                "trace_status_counts": {"succeeded": 1, "failed": 1},
                "safety_decision_observed": True,
                "safety_decision_count": 1,
                "safety_decision_block_count": 1,
                "safety_visible_block_count": 1,
                "safety_policy_counts": {"sensitive_field": 1},
                "safety_risk_level_counts": {"high": 1},
                "normalized_repair_attempt_count": 1,
                "normalized_repair_success_count": 1,
                "normalized_repair_category_counts": {"schema_reference": 1},
                "normalized_repair_error_source_counts": {"schema_reference": 1},
                "evidence_type_distribution": {
                    "repair_attempts": 1,
                    "safety_decisions": 1,
                    "sql_generation_provenance": 2,
                    "trace_events": 2,
                },
                "missing_evidence_distribution": {},
            },
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "trace_event_observed": False,
                "safety_decision_observed": False,
                "evidence_type_distribution": {},
                "missing_evidence_distribution": {
                    "safety_decisions": 1,
                    "semantic_context": 1,
                    "sql_generation_provenance": 1,
                    "trace_events": 1,
                },
            },
        ]
    )

    assert summary["trace_event_observed_case_count"] == 1
    assert summary["trace_event_observed_case_rate"] == 0.5
    assert summary["trace_event_count"] == 2
    assert summary["trace_failed_stage_counts"] == {"sql_execution": 1}
    assert summary["trace_failed_event_samples"] == [
        {
            "trace_id": "trace-2",
            "stage": "execution",
            "failure_stage": "sql_execution",
            "status": "failed",
            "message": "SQL execution failed",
            "error_type": "SQLITE_ERROR",
            "risk_flags": ["runtime_binding_drift"],
        }
    ]
    assert summary["safety_decision_observed_case_count"] == 1
    assert summary["safety_decision_observed_case_rate"] == 0.5
    assert summary["safety_decision_block_count"] == 1
    assert summary["normalized_repair_attempt_count"] == 1
    assert summary["normalized_repair_success_count"] == 1
    assert summary["trusted_observability_evidence_type_distribution"] == {
        "repair_attempts": 1,
        "safety_decisions": 1,
        "sql_generation_provenance": 2,
        "trace_events": 2,
    }
    assert summary["trusted_observability_missing_evidence_distribution"] == {
        "safety_decisions": 1,
        "semantic_context": 1,
        "sql_generation_provenance": 1,
        "trace_events": 1,
    }


def _patch_run_case_timeout_at(
    runner: EvaluationRunner, timeout_indices: set[int]
) -> list[int]:
    """替换 ``_run_case``，验证指定序号触发 TimeoutError 的流程。"""
    observed: list[int] = []

    def _fake(self, client, datasource, item, index, *, mode="full"):  # type: ignore[no-untyped-def]
        observed.append(index)
        if index in timeout_indices:
            raise TimeoutError(f"evaluation case exceeded fake at index {index}")
        return {"id": item.get("id", f"case_{index}"), "completed": True}

    # 绑定为实例方法，保留 EvaluationRunner 调用形态。
    runner._run_case = _fake.__get__(runner, EvaluationRunner)  # type: ignore[method-assign]
    return observed


def test_evaluation_runner_default_aborts_on_single_timeout(tmp_path: Path) -> None:
    """默认 abort_after_consecutive_timeouts=1 采用单 case 超时即停的保守策略。"""
    dataset = _make_timeout_dataset(tmp_path, 5)
    runner = EvaluationRunner()
    observed = _patch_run_case_timeout_at(runner, {2})

    report = runner.run(dataset)

    # 第 2 个 case 超时后应立即中止，后续 3-5 不应被观察到。
    assert observed == [1, 2], (
        f"default behaviour broken: expected break after index 2, observed {observed}"
    )
    assert report["case_count"] == 2
    assert report["filters"]["abort_after_consecutive_timeouts"] == 1


def test_evaluation_runner_tolerates_isolated_timeouts(tmp_path: Path) -> None:
    """Regression: abort_after_consecutive_timeouts=3 时，孤立单 case 超时
    不再中断 shard（修复 2026-05-10 损伤 25/183 问题）。"""
    dataset = _make_timeout_dataset(tmp_path, 6)
    runner = EvaluationRunner()
    observed = _patch_run_case_timeout_at(runner, {2})

    report = runner.run(dataset, abort_after_consecutive_timeouts=3)

    # All 6 cases must run despite the isolated timeout at index 2.
    assert observed == [1, 2, 3, 4, 5, 6], (
        f"isolated timeout incorrectly aborted run, observed {observed}"
    )
    assert report["case_count"] == 6
    assert report["filters"]["abort_after_consecutive_timeouts"] == 3


def test_evaluation_runner_aborts_on_consecutive_timeout_threshold(
    tmp_path: Path,
) -> None:
    """连续 3 次超时应触发 break，避免环境完全崩坏后还硬跑。"""
    dataset = _make_timeout_dataset(tmp_path, 10)
    runner = EvaluationRunner()
    observed = _patch_run_case_timeout_at(runner, {3, 4, 5, 6})

    report = runner.run(dataset, abort_after_consecutive_timeouts=3)

    # Index 1, 2 ok; 3, 4, 5 → 3 consecutive timeouts → break before 6.
    assert observed == [1, 2, 3, 4, 5], (
        f"consecutive-timeout break threshold misfired, observed {observed}"
    )
    assert report["case_count"] == 5


def test_evaluation_runner_never_aborts_when_threshold_zero(tmp_path: Path) -> None:
    """abort_after_consecutive_timeouts=0 表示永不中断，全部超时也跑完。"""
    dataset = _make_timeout_dataset(tmp_path, 4)
    runner = EvaluationRunner()
    observed = _patch_run_case_timeout_at(runner, {1, 2, 3, 4})

    report = runner.run(dataset, abort_after_consecutive_timeouts=0)

    assert observed == [1, 2, 3, 4]
    assert report["case_count"] == 4


def test_evaluation_runner_reports_exact_overlap_with_few_shot_sources() -> None:
    audit = build_dataset_overlap_audit(
        [
            {"id": "case_1", "question": " 利润为什么下降了？ "},
            {"id": "case_2", "question": "完全不同的问题"},
        ],
        root_dir=Path.cwd(),
        overlap_sources=[
            {
                "source_type": "few_shot_example",
                "source_file": "configs/examples/understanding.json",
                "source_id": "known_case",
                "question": "利润为什么下降了？",
                "normalized_question": normalize_question_for_overlap("利润为什么下降了？"),
            }
        ],
    )

    assert audit["has_exact_overlap"] is True
    assert audit["risk_level"] == "high"
    assert audit["exact_overlap_count"] == 1
    assert audit["exact_overlap_unique_question_count"] == 1
    assert audit["exact_overlap_source_count"] == 1
    assert audit["exact_overlaps"][0]["case_id"] == "case_1"
    assert audit["exact_overlaps"][0]["sources"][0]["source_type"] == "few_shot_example"


def test_evaluation_runner_generates_summary_and_output(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    output_path = tmp_path / "report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "case_1",
                    "question": "最近30天各品类营收情况怎么样？",
                    "execute": True,
                    "metadata": {"category": "overview", "complexity": "L1"},
                    "expected": {
                        "intent_type": "overview",
                        "metrics": ["营收"],
                        "dimensions": ["品类"],
                        "requires_clarification": False,
                        "strategy": "single_sql",
                        "plan_nodes": ["aggregate", "group_by", "sort", "limit"],
                    },
                },
                {
                    "id": "case_2",
                    "question": "利润为什么下降了？",
                    "clarification_answers": {"metric": "毛利", "time_range": "上个月"},
                    "execute": True,
                    "metadata": {"category": "clarification", "complexity": "L2"},
                    "expected": {
                        "intent_type": "reason",
                        "metrics": ["毛利"],
                        "dimensions": [],
                        "requires_clarification": True,
                        "strategy": "single_sql",
                        "join_path_tables": ["sales_orders"],
                    },
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = EvaluationRunner()
    report = runner.run(dataset_path, output_path=output_path)

    assert report["case_count"] == 2
    assert output_path.exists()
    assert "completed_rate" in report["summary"]
    assert "task_completion_rate" in report["summary"]
    assert "execution_accuracy" in report["summary"]
    assert "avg_clarification_turn_count" in report["summary"]
    assert "avg_candidate_table_count" in report["summary"]
    assert "plan_node_accuracy" in report["summary"]
    assert "join_path_accuracy" in report["summary"]
    assert "dependency_contract_accuracy" in report["summary"]
    assert "cross_step_input_accuracy" in report["summary"]
    assert "source_step_graph_accuracy" in report["summary"]
    assert "wrapper_chain_accuracy" in report["summary"]
    assert "post_node_chain_accuracy" in report["summary"]
    assert "step_graph_accuracy" in report["summary"]
    assert "plan_segment_accuracy" in report["summary"]
    assert "compiler_contract_drift_case_rate" in report["summary"]
    assert "runtime_dependency_drift_case_rate" in report["summary"]
    assert "runtime_binding_repair_activation_rate" in report["summary"]
    assert "operator_chain_repair_activation_rate" in report["summary"]
    assert "failure_root_cause_rate" in report["summary"]
    assert "first_blocking_stage_rate" in report["summary"]
    assert "first_blocking_stage_count" in report["summary"]
    assert "stage_success_funnel" in report["summary"]
    assert "repair_recovery_rate_by_failure_root_cause" in report["summary"]
    assert "nested_operator_case_rate" in report["summary"]
    assert "avg_wrapper_chain_length" in report["summary"]
    assert "avg_post_node_chain_length" in report["summary"]
    assert "sql_result_match_rate_by_join_bucket" in report["summary"]
    assert "sql_result_match_rate_by_operator_bucket" in report["summary"]
    assert "sql_result_match_rate_by_nested_bucket" in report["summary"]
    assert "clarification_false_positive_rate" in report["summary"]
    assert "clarification_false_negative_rate" in report["summary"]
    assert "clarification_mismatch_rate" in report["summary"]
    assert "over_clarification_rate" in report["summary"]
    assert "mis_clarification_rate" in report["summary"]
    assert "overview" in report["breakdown"]["by_category"]
    assert "by_join_bucket" in report["breakdown"]
    assert "by_operator_bucket" in report["breakdown"]
    assert "by_nested_operator_bucket" in report["breakdown"]
    assert "by_first_blocking_stage" in report["breakdown"]
    assert report["summary"]["clarification_accuracy"] >= 0.5
    assert report["summary"]["over_clarification_rate"] >= 0.0
    assert report["cases"][0]["plan_node_evaluated"] is True
    assert report["cases"][1]["join_path_evaluated"] is True


def test_evaluation_runner_splits_result_and_contract_end_to_end_metrics() -> None:
    base_case = {
        "completed": True,
        "understanding_success": True,
        "planning_success": True,
        "compilation_success": True,
        "repair_success": True,
        "planning_completed": True,
        "execution_requested": True,
        "execution_evaluated": True,
        "execution_success": True,
        "sql_result_evaluated": True,
        "sql_result_matched": True,
        "placeholder_input_detected": False,
        "intent_matched": True,
        "metrics_matched": True,
        "dimensions_matched": True,
        "clarification_matched": True,
        "strategy_matched": True,
        "repair_attempt_count": 0,
        "clarification_turn_count": 0,
        "clarification_question_count": 0,
        "clarification_answer_count": 0,
        "candidate_table_count": 1,
        "required_table_count": 1,
        "join_count": 0,
        "plan_node_evaluated": False,
        "plan_node_matched": False,
        "join_path_evaluated": False,
        "join_path_matched": False,
        "dependency_contract_evaluated": False,
        "dependency_contract_matched": False,
        "cross_step_input_evaluated": False,
        "cross_step_input_matched": False,
        "source_step_graph_evaluated": False,
        "source_step_graph_matched": False,
        "wrapper_chain_evaluated": False,
        "wrapper_chain_matched": False,
        "post_node_chain_evaluated": False,
        "post_node_chain_matched": False,
        "step_graph_evaluated": False,
        "step_graph_matched": False,
        "plan_segment_evaluated": False,
        "plan_segment_matched": False,
        "first_blocking_stage": "pass",
        "failure_root_cause": "PASS",
        "uses_complex_sql": False,
        "uses_multitable": False,
        "uses_having": False,
        "uses_window": False,
        "uses_cte": False,
        "uses_subquery": False,
        "uses_nested_operator_chain": False,
        "max_wrapper_chain_length": 0,
        "max_post_node_chain_length": 0,
        "grounding_estimated_tokens": 0,
        "execution_elapsed_ms": 0,
        "route_score": 0,
        "decomposition_score": 0,
    }
    product_pass_contract_fail = {
        **base_case,
        "result_end_to_end_matched": True,
        "contract_end_to_end_matched": False,
        "strict_end_to_end_matched": False,
        "end_to_end_matched": False,
        "contract_gate_required_count": 1,
        "contract_gate_matched": False,
        "contract_gate_blockers": ["post_node_chain"],
    }
    full_pass = {
        **base_case,
        "result_end_to_end_matched": True,
        "contract_end_to_end_matched": True,
        "strict_end_to_end_matched": True,
        "end_to_end_matched": True,
        "contract_gate_required_count": 1,
        "contract_gate_matched": True,
        "contract_gate_blockers": [],
    }

    summary = _summarize([product_pass_contract_fail, full_pass])

    assert summary["result_end_to_end_accuracy"] == 1.0
    assert summary["contract_end_to_end_accuracy"] == 0.5
    assert summary["strict_end_to_end_accuracy"] == 0.5
    assert summary["baseline_end_to_end_accuracy"] == 0.5
    assert summary["contract_gate_blocked_case_count"] == 1
    assert summary["result_vs_contract_end_to_end_gap"] == 0.5


def test_evaluation_runner_supports_ablation_report(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    output_path = tmp_path / "ablation-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "clarify_case",
                    "question": "利润为什么下降了？",
                    "clarification_answers": {"metric": "毛利", "time_range": "上个月"},
                    "execute": True,
                    "expected": {
                        "intent_type": "reason",
                        "metrics": ["毛利"],
                        "dimensions": [],
                        "requires_clarification": True,
                        "strategy": "single_sql",
                    },
                },
                {
                    "id": "repair_case",
                    "question": "最近30天各门店营收情况怎么样？",
                    "execute": True,
                    "setup": {
                        "semantic_overrides": {
                            "metrics": {
                                "营收": {
                                    "expression": "SUM(order_amunt)",
                                }
                            }
                        }
                    },
                    "expected": {
                        "intent_type": "overview",
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "requires_clarification": False,
                        "strategy": "single_sql",
                    },
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = EvaluationRunner()
    report = runner.run_ablation(
        dataset_path,
        modes=["full", "no_clarification", "no_repair"],
        output_path=output_path,
    )

    assert output_path.exists()
    assert set(report["modes"]) == {"full", "no_clarification", "no_repair"}
    assert report["modes"]["full"]["summary"]["clarification_accuracy"] >= report["modes"]["no_clarification"]["summary"]["clarification_accuracy"]
    assert report["modes"]["full"]["summary"]["completed_rate"] >= report["modes"]["no_repair"]["summary"]["completed_rate"]
    assert "delta_vs_full" in report["comparisons"]["no_repair"]


def test_evaluation_runner_supports_no_ir_compiler_mode(tmp_path: Path) -> None:
    dataset_path = tmp_path / "dataset.json"
    output_path = tmp_path / "report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "case_1",
                    "question": "最近30天各门店营收情况怎么样？",
                    "execute": True,
                    "expected": {
                        "intent_type": "overview",
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "requires_clarification": False,
                        "strategy": "single_sql",
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = EvaluationRunner()
    report = runner.run(dataset_path, output_path=output_path, mode="no_ir_compiler")

    assert output_path.exists()
    assert report["mode"] == "no_ir_compiler"
    assert "completed_rate" in report["summary"]


def test_evaluation_runner_infers_contract_expectations_from_reference_sql() -> None:
    item = {
        "reference_sql": (
            "WITH ranked AS (\n"
            "  SELECT store_name, SUM(order_amount) AS 营收, RANK() OVER (ORDER BY SUM(order_amount) DESC) AS 排名\n"
            "  FROM sales_orders\n"
            "  GROUP BY store_name\n"
            ")\n"
            "SELECT r.store_name AS 门店, r.营收, i.库存量\n"
            "FROM ranked r\n"
            "LEFT JOIN (SELECT store_name, SUM(stock_qty) AS 库存量 FROM inventory_snapshots GROUP BY store_name) i\n"
            "  ON r.store_name = i.store_name\n"
            "ORDER BY i.库存量 ASC\n"
            "LIMIT 200"
        )
    }

    assert CONTRACT_GATES.expected_plan_node_types(item) == [
        "cte",
        "join",
        "aggregate",
        "window",
        "sort",
        "subquery",
    ]
    assert CONTRACT_GATES.expected_join_path_tables(item) == ["sales_orders", "inventory_snapshots"]
    assert CONTRACT_GATES.expected_wrapper_chain_signatures(item) == ["cte -> subquery"]
    assert CONTRACT_GATES.expected_post_node_chain_signatures(item) == ["window -> sort"]
    assert reference_sql_has_semantic_limit("SELECT * FROM t LIMIT 3") is True
    assert reference_sql_has_semantic_limit("SELECT * FROM t LIMIT 200") is False


def test_sql_result_matcher_normalizes_semantic_result_column_aliases() -> None:
    semantic_synonym_map = {
        "品类": "一级品类",
        "一级品类": "一级品类",
        "客户等级": "会员等级",
        "会员等级": "会员等级",
    }

    observed_rows, observed_columns = normalize_result_dataset_for_compare(
        [{"一级品类": "服装", "营收": 100.0}],
        ["一级品类", "营收"],
        semantic_synonym_map=semantic_synonym_map,
    )
    expected_rows, expected_columns = normalize_result_dataset_for_compare(
        [{"品类": "服装", "营收": 100.0}],
        ["品类", "营收"],
        semantic_synonym_map=semantic_synonym_map,
    )

    assert observed_columns == ["一级品类", "营收"]
    assert expected_columns == ["一级品类", "营收"]
    assert observed_rows == expected_rows


def test_sql_result_matcher_executes_reference_sql_with_named_bind_params(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "reference.db"
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("CREATE TABLE sales (store TEXT, amount REAL)")
        connection.executemany(
            "INSERT INTO sales VALUES (?, ?)",
            [("朝阳店", 100.0), ("海淀店", 80.0)],
        )
        connection.commit()
    finally:
        connection.close()

    matched, detail = SQLResultMatchEvaluator().evaluate(
        item={
            "reference_sql": "SELECT amount FROM sales WHERE store = :store",
            "reference_bind_params": {"store": "朝阳店"},
        },
        datasource={"db_type": "sqlite", "database_name": str(database_path)},
        execution_result={
            "datasets": [
                {"step_id": "main", "columns": ["amount"], "rows": [{"amount": 100.0}]}
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["source"] == "reference_sql"


def test_evaluation_runner_matches_equivalent_materialized_wrappers() -> None:
    matched, detail = CONTRACT_GATES.evaluate_wrapper_chain_match(
        ["subquery"],
        {
            "steps": [
                {
                    "derived_spec": {
                        "compiled_wrapper_chain": [{"node_type": "cte"}],
                    }
                }
            ]
        },
    )

    assert matched is True
    assert detail["missing_wrapper_chain_signatures"] == []
    assert "materialized_wrapper" in detail["observed_wrapper_chain_equivalent_signatures"]


def test_evaluation_runner_normalizes_repeated_post_nodes() -> None:
    matched, detail = CONTRACT_GATES.evaluate_post_node_chain_match(
        ["having -> sort"],
        {
            "steps": [
                {
                    "derived_spec": {
                        "compiled_post_node_chain": [
                            {"node_type": "having"},
                            {"node_type": "having"},
                            {"node_type": "sort"},
                        ],
                    }
                }
            ]
        },
    )

    assert matched is True
    assert detail["missing_post_node_chain_signatures"] == []
    assert "having -> sort" in detail["observed_post_node_chain_equivalent_signatures"]


def test_evaluation_runner_allows_observed_post_chain_suffix_match() -> None:
    matched, detail = CONTRACT_GATES.evaluate_post_node_chain_match(
        ["sort"],
        {
            "steps": [
                {
                    "derived_spec": {
                        "compiled_post_node_chain": [
                            {"node_type": "window"},
                            {"node_type": "sort"},
                        ],
                    }
                }
            ]
        },
    )

    assert matched is True
    assert detail["missing_post_node_chain_signatures"] == []
    assert "sort" in detail["observed_post_node_chain_equivalent_signatures"]


def test_plan_contract_post_chain_allows_compiler_display_sort() -> None:
    probe = PlanContractService()

    assert probe._post_chain_signatures_equivalent(
        "having -> having",
        "having -> having -> sort",
    )
    assert probe._post_chain_signatures_equivalent(
        "window -> sort",
        "window -> sort -> limit",
    )


def test_plan_contract_post_chain_still_requires_semantic_nodes() -> None:
    probe = PlanContractService()

    assert not probe._post_chain_signatures_equivalent("having -> sort", "sort")
    assert not probe._post_chain_signatures_equivalent("window -> sort", "sort")


def test_evaluation_runner_observes_compiled_nodes_from_sql_draft() -> None:
    observed = CONTRACT_GATES.observed_plan_node_types(
        ["scan", "join"],
        {
            "steps": [
                {
                    "sql": "WITH src AS (SELECT store_name, SUM(order_amount) AS 营收 FROM sales_orders GROUP BY store_name) SELECT * FROM src ORDER BY 营收 DESC LIMIT 200",
                    "derived_spec": {
                        "compiled_terminal_node_type": "aggregate",
                        "compiled_wrapper_chain": [{"node_type": "cte"}],
                        "compiled_post_node_chain": [{"node_type": "sort"}],
                    },
                }
            ]
        },
    )

    assert {"scan", "join", "aggregate", "cte", "sort"}.issubset(set(observed))


def test_evaluation_runner_summarizes_sql_ir_preview_from_sql_draft() -> None:
    summary = summarize_sql_ir_preview_steps(
        {
            "steps": [
                {
                    "sql": (
                        "SELECT store_name AS 门店, SUM(order_amount) AS 营收 "
                        "FROM sales_orders GROUP BY store_name ORDER BY 营收 DESC"
                    ),
                    "derived_spec": {
                        "sql_ir_preview": {
                            "status": "available",
                            "mode": "single_table_aggregate_preview",
                            "sql": (
                                'SELECT store_name AS "门店", SUM(order_amount) AS "营收"\n'
                                "FROM sales_orders\n"
                                "GROUP BY store_name"
                            ),
                            "bind_params": {},
                        }
                    },
                },
                {
                    "sql": "WITH src AS (SELECT 1) SELECT * FROM src",
                    "derived_spec": {
                        "sql_ir_preview": {
                            "status": "skipped",
                            "mode": "single_table_aggregate_preview",
                            "reason": "Metric 库存量 is not on primary metric source table sales_orders.",
                        }
                    },
                },
            ]
        }
    )

    assert summary["observed"] is True
    assert summary["status"] == "mixed"
    assert summary["available_step_count"] == 1
    assert summary["skipped_step_count"] == 1
    assert summary["diff_step_count"] == 1
    assert summary["matches_production_step_count"] == 0
    assert summary["diff_clause_counts"]["order by"] == 1
    assert summary["diff_samples"][0]["changed_clauses"]
    assert summary["modes"] == ["single_table_aggregate_preview"]
    assert summary["reason_samples"] == [
        "Metric 库存量 is not on primary metric source table sales_orders."
    ]
    assert summary["preview_sql_samples"]
    assert summary["production_sql_samples"]


def test_evaluation_runner_summary_reports_sql_ir_preview_coverage() -> None:
    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "understanding_success": True,
                "planning_success": True,
                "compilation_success": True,
                "sql_ir_preview_observed": True,
                "sql_ir_preview_available": True,
                "sql_ir_preview_status": "available",
                "sql_ir_preview_diff_step_count": 1,
                "sql_ir_preview_diff_clause_counts": {"select": 1, "order by": 1},
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_success": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "uses_nested_operator_chain": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            },
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "understanding_success": True,
                "planning_success": True,
                "compilation_success": True,
                "sql_ir_preview_observed": True,
                "sql_ir_preview_available": False,
                "sql_ir_preview_status": "skipped",
                "sql_ir_preview_diff_step_count": 0,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_success": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 2,
                "join_count": 1,
                "uses_complex_sql": True,
                "uses_multitable": True,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": True,
                "uses_subquery": False,
                "uses_nested_operator_chain": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            },
        ]
    )

    assert summary["sql_ir_preview_observed_case_count"] == 2
    assert summary["sql_ir_preview_observed_case_rate"] == 1.0
    assert summary["sql_ir_preview_available_case_count"] == 1
    assert summary["sql_ir_preview_available_case_rate"] == 0.5
    assert summary["sql_ir_preview_skipped_case_count"] == 1
    assert summary["sql_ir_preview_skipped_case_rate"] == 0.5
    assert summary["sql_ir_preview_diff_case_count"] == 1
    assert summary["sql_ir_preview_diff_case_rate"] == 0.5
    assert summary["sql_ir_preview_diff_clause_counts"] == {"select": 1, "order by": 1}


def test_evaluation_runner_summarizes_slot_decisions_from_understanding_trace() -> None:
    summary = summarize_slot_decision_trace(
        {
            "slot_decisions": {
                "by_slot": {
                    "metrics": {
                        "decision_source": "heuristic",
                        "resolution_code": "heuristic_confirmed",
                        "confidence": 0.91,
                        "evidence": [{"matched_term": "营收"}],
                    },
                    "dimensions": {
                        "decision_source": "llm_candidate",
                        "resolution_code": "llm_adopted",
                        "confidence": 0.61,
                        "evidence": [],
                    },
                }
            }
        }
    )

    assert summary["observed"] is True
    assert summary["slot_count"] == 2
    assert summary["evidence_count"] == 1
    assert summary["evidence_count_by_slot"] == {"metrics": 1, "dimensions": 0}
    assert summary["decision_source_counts"] == {"heuristic": 1, "llm_candidate": 1}
    assert summary["low_confidence_slot_count"] == 1
    assert summary["low_confidence_slots"] == [
        {
            "slot": "dimensions",
            "confidence": 0.61,
            "decision_source": "llm_candidate",
            "resolution_code": "llm_adopted",
        }
    ]


def test_evaluation_runner_slot_decision_summary_returns_empty_summary_for_missing_trace() -> None:
    assert summarize_slot_decision_trace({}) == {
        "observed": False,
        "slot_count": 0,
        "low_confidence_slot_count": 0,
        "low_confidence_slots": [],
        "decision_source_counts": {},
        "evidence_count": 0,
        "evidence_count_by_slot": {},
    }


def test_evaluation_runner_builds_slot_level_match_summary() -> None:
    summary = build_slot_level_match_summary(
        expected_metrics=["营收"],
        expected_dimensions=["门店"],
        observed_metrics=["营收"],
        observed_dimensions=["区域"],
        understanding_trace={
            "slot_decisions": {
                "by_slot": {
                    "metrics": {
                        "final_value": ["营收"],
                        "decision_source": "heuristic",
                        "resolution_code": "heuristic_retained",
                        "confidence": 0.93,
                        "confidence_reasons": [],
                        "evidence": [{"matched_term": "营收"}],
                    },
                    "dimensions": {
                        "final_value": ["区域"],
                        "decision_source": "llm_candidate",
                        "resolution_code": "llm_selected",
                        "confidence": 0.68,
                        "confidence_reasons": ["heuristic_llm_conflict"],
                        "evidence": [],
                    },
                }
            }
        },
    )

    assert summary["observed"] is True
    assert summary["evaluated_slot_count"] == 2
    assert summary["matched_slot_count"] == 1
    assert summary["match_rate"] == 0.5
    assert summary["mismatched_slots"] == ["dimensions"]
    assert summary["slots"]["metrics"]["matched"] is True
    assert summary["slots"]["metrics"]["evidence_count"] == 1
    assert summary["slots"]["dimensions"]["matched"] is False
    assert summary["slots"]["dimensions"]["confidence"] == 0.68


def test_evaluation_runner_builds_time_range_slot_level_match_summary() -> None:
    summary = build_slot_level_match_summary(
        expected_metrics=["营收"],
        expected_dimensions=["门店"],
        observed_metrics=["营收"],
        observed_dimensions=["门店"],
        expected_time_range={"start": "2026-03-01", "end": "2026-04-01"},
        observed_time_range={"start": "2026-03-01", "end": "2026-04-01"},
        understanding_trace={
            "slot_decisions": {
                "by_slot": {
                    "time_range": {
                        "final_value": {"start": "2026-03-01", "end": "2026-04-01"},
                        "decision_source": "heuristic",
                        "resolution_code": "heuristic_retained",
                        "confidence": 0.92,
                        "confidence_reasons": [],
                        "evidence": [{"matched_term": "上个月"}],
                    }
                }
            }
        },
    )

    assert summary["evaluated_slot_count"] == 3
    assert summary["matched_slot_count"] == 3
    assert summary["match_rate"] == 1.0
    assert summary["slots"]["time_range"]["expected"] == {
        "start": "2026-03-01",
        "end": "2026-04-01",
    }
    assert summary["slots"]["time_range"]["matched"] is True
    assert summary["slots"]["time_range"]["evidence_count"] == 1


def test_evaluation_runner_builds_filter_slot_level_match_summary() -> None:
    summary = build_slot_level_match_summary(
        expected_metrics=["营收"],
        expected_dimensions=["门店"],
        observed_metrics=["营收"],
        observed_dimensions=["门店"],
        expected_filters=[
            {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
        ],
        observed_filters=[
            {"dimension_name": "店铺", "operator": "==", "value": "朝阳店"}
        ],
        expected_metric_filters=[
            {"metric_name": "营收", "operator": "<", "value": "previous_period"}
        ],
        observed_metric_filters=[
            {"metric_name": "销售额", "operator": "<", "value": "previous_period"}
        ],
        understanding_trace={
            "slot_decisions": {
                "by_slot": {
                    "filters": {
                        "final_value": [
                            {
                                "dimension_name": "门店",
                                "operator": "=",
                                "value": "朝阳店",
                            }
                        ],
                        "confidence": 0.9,
                        "evidence": [],
                    },
                    "metric_filters": {
                        "final_value": [
                            {
                                "metric_name": "营收",
                                "operator": "<",
                                "value": "previous_period",
                            }
                        ],
                        "confidence": 0.88,
                        "evidence": [],
                    },
                }
            }
        },
        semantic_synonym_map={"店铺": "门店", "销售额": "营收"},
    )

    assert summary["evaluated_slot_count"] == 4
    assert summary["matched_slot_count"] == 4
    assert summary["slots"]["filters"]["matched"] is True
    assert summary["slots"]["metric_filters"]["matched"] is True
    assert summary["slots"]["filters"]["observed_request"] == [
        {"dimension_name": "门店", "operator": "=", "value": "朝阳店"}
    ]


def test_evaluation_runner_summary_reports_slot_decision_observability() -> None:
    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "understanding_success": True,
                "planning_success": True,
                "compilation_success": True,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_success": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "uses_nested_operator_chain": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
                "slot_decision_observed": True,
                "slot_decision_slot_count": 3,
                "slot_decision_evidence_count": 2,
                "slot_decision_low_confidence_slot_count": 1,
                "slot_decision_source_counts": {"heuristic": 2, "llm_candidate": 1},
                "arbitration_rejection_observed": True,
                "arbitration_rejection_event_count": 1,
                "arbitration_rejection_reason_counts": {"implicit_global_top_one": 1},
                "arbitration_rejection_slot_counts": {"result_limit": 1},
                "grounding_evidence_observed": True,
                "grounding_evidence_count": 8,
                "grounding_evidence_scope_counts": {"metric": 1, "dimension": 1, "time": 1},
                "grounding_evidence_status_counts": {"grounded": 3},
                "grounding_sensitive_field_count": 1,
                "grounding_role_scope_applied_filter_count": 1,
                "grounding_evidence_trimmed": False,
                "repair_taxonomy_observed": True,
                "repair_taxonomy_attempt_count": 1,
                "repair_taxonomy_failure_family_counts": {"schema_reference": 1},
                "repair_taxonomy_category_counts": {"missing_column": 1},
                "repair_taxonomy_layer_counts": {"semantic_fix": 1},
                "repair_taxonomy_retryable_count": 1,
                "repair_taxonomy_needs_user_input_count": 1,
                "native_slot_decision_consistency_observed": True,
                "native_slot_decision_checked_slot_count": 2,
                "native_slot_decision_consistent_slot_count": 2,
                "native_slot_decision_inconsistent_slot_count": 0,
                "native_slot_decision_inconsistent_slots": [],
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 2,
                "slot_level_matched_slot_count": 2,
                "slot_level_mismatched_slots": [],
                "slot_level_details": {
                    "metrics": {"matched": True},
                    "dimensions": {"matched": True},
                },
            },
            {
                "completed": False,
                "planning_completed": False,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "understanding_success": False,
                "planning_success": False,
                "compilation_success": False,
                "intent_matched": False,
                "metrics_matched": False,
                "dimensions_matched": False,
                "clarification_matched": False,
                "strategy_matched": False,
                "repair_success": False,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 0,
                "required_table_count": 0,
                "join_count": 0,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "uses_nested_operator_chain": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
                "slot_decision_observed": False,
                "slot_decision_slot_count": 0,
                "slot_decision_evidence_count": 0,
                "slot_decision_low_confidence_slot_count": 0,
                "slot_decision_source_counts": {},
                "arbitration_rejection_observed": False,
                "arbitration_rejection_event_count": 0,
                "arbitration_rejection_reason_counts": {},
                "arbitration_rejection_slot_counts": {},
                "grounding_evidence_observed": False,
                "grounding_evidence_count": 0,
                "grounding_evidence_scope_counts": {},
                "grounding_evidence_status_counts": {},
                "grounding_sensitive_field_count": 0,
                "grounding_role_scope_applied_filter_count": 0,
                "grounding_evidence_trimmed": True,
                "repair_taxonomy_observed": False,
                "repair_taxonomy_attempt_count": 0,
                "repair_taxonomy_failure_family_counts": {},
                "repair_taxonomy_category_counts": {},
                "repair_taxonomy_layer_counts": {},
                "repair_taxonomy_retryable_count": 0,
                "repair_taxonomy_needs_user_input_count": 0,
                "native_slot_decision_consistency_observed": True,
                "native_slot_decision_checked_slot_count": 2,
                "native_slot_decision_consistent_slot_count": 1,
                "native_slot_decision_inconsistent_slot_count": 1,
                "native_slot_decision_inconsistent_slots": [{"slot": "dimensions"}],
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 2,
                "slot_level_matched_slot_count": 1,
                "slot_level_mismatched_slots": ["dimensions"],
                "slot_level_details": {
                    "metrics": {"matched": True},
                    "dimensions": {"matched": False},
                },
            },
        ]
    )

    assert summary["slot_decision_observed_case_count"] == 1
    assert summary["slot_decision_observed_case_rate"] == 0.5
    assert summary["avg_slot_decision_slot_count"] == 1.5
    assert summary["avg_slot_decision_evidence_count"] == 1.0
    assert summary["slot_decision_low_confidence_case_count"] == 1
    assert summary["slot_decision_low_confidence_case_rate"] == 0.5
    assert summary["slot_decision_low_confidence_slot_count"] == 1
    assert summary["slot_decision_source_counts"] == {"heuristic": 2, "llm_candidate": 1}
    assert summary["arbitration_rejection_observed_case_count"] == 1
    assert summary["arbitration_rejection_observed_case_rate"] == 0.5
    assert summary["arbitration_rejection_event_count"] == 1
    assert summary["arbitration_rejection_reason_counts"] == {"implicit_global_top_one": 1}
    assert summary["arbitration_rejection_slot_counts"] == {"result_limit": 1}
    assert summary["grounding_evidence_observed_case_count"] == 1
    assert summary["grounding_evidence_observed_case_rate"] == 0.5
    assert summary["avg_grounding_evidence_count"] == 4.0
    assert summary["grounding_evidence_scope_counts"] == {
        "dimension": 1,
        "metric": 1,
        "time": 1,
    }
    assert summary["grounding_evidence_status_counts"] == {"grounded": 3}
    assert summary["grounding_sensitive_field_case_count"] == 1
    assert summary["grounding_role_scope_applied_filter_count"] == 1
    assert summary["grounding_evidence_trimmed_case_count"] == 1
    assert summary["repair_taxonomy_observed_case_count"] == 1
    assert summary["repair_taxonomy_observed_case_rate"] == 0.5
    assert summary["repair_taxonomy_attempt_count"] == 1
    assert summary["repair_taxonomy_failure_family_counts"] == {"schema_reference": 1}
    assert summary["repair_taxonomy_category_counts"] == {"missing_column": 1}
    assert summary["repair_taxonomy_layer_counts"] == {"semantic_fix": 1}
    assert summary["repair_taxonomy_retryable_count"] == 1
    assert summary["repair_taxonomy_needs_user_input_count"] == 1
    assert summary["native_slot_decision_observed_case_count"] == 2
    assert summary["native_slot_decision_consistency_rate"] == 0.75
    assert summary["native_slot_decision_inconsistent_case_count"] == 1
    assert summary["native_slot_decision_inconsistent_slot_counts"] == {"dimensions": 1}
    assert summary["slot_level_observed_case_count"] == 2
    assert summary["slot_level_observed_case_rate"] == 1.0
    assert summary["slot_level_evaluated_slot_count"] == 4
    assert summary["slot_level_matched_slot_count"] == 3
    assert summary["slot_level_match_rate"] == 0.75
    assert summary["slot_level_mismatch_counts"] == {"dimensions": 1}
    assert summary["slot_level_match_rate_by_slot"] == {"metrics": 1.0, "dimensions": 0.5}
    assert summary["metrics_slot_match_rate"] == 1.0
    assert summary["dimensions_slot_match_rate"] == 0.5
    assert summary["time_range_slot_match_rate"] == 0.0


def test_evaluation_runner_summary_reports_time_range_slot_level_rate() -> None:
    summary = _summarize(
        [
            {
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 3,
                "slot_level_matched_slot_count": 3,
                "slot_level_mismatched_slots": [],
                "slot_level_details": {
                    "metrics": {"matched": True},
                    "dimensions": {"matched": True},
                    "time_range": {"matched": True},
                },
            },
            {
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 3,
                "slot_level_matched_slot_count": 2,
                "slot_level_mismatched_slots": ["time_range"],
                "slot_level_details": {
                    "metrics": {"matched": True},
                    "dimensions": {"matched": True},
                    "time_range": {"matched": False},
                },
            },
        ]
    )

    assert summary["slot_level_match_rate"] == 0.8333
    assert summary["slot_level_mismatch_counts"] == {"time_range": 1}
    assert summary["time_range_slot_match_rate"] == 0.5


def test_evaluation_runner_summary_reports_filter_slot_level_rates() -> None:
    summary = _summarize(
        [
            {
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 2,
                "slot_level_matched_slot_count": 2,
                "slot_level_mismatched_slots": [],
                "slot_level_details": {
                    "filters": {"matched": True},
                    "metric_filters": {"matched": True},
                },
            },
            {
                "slot_level_observed": True,
                "slot_level_evaluated_slot_count": 2,
                "slot_level_matched_slot_count": 1,
                "slot_level_mismatched_slots": ["metric_filters"],
                "slot_level_details": {
                    "filters": {"matched": True},
                    "metric_filters": {"matched": False},
                },
            },
        ]
    )

    assert summary["slot_level_match_rate"] == 0.75
    assert summary["slot_level_mismatch_counts"] == {"metric_filters": 1}
    assert summary["filters_slot_match_rate"] == 1.0
    assert summary["metric_filters_slot_match_rate"] == 0.5


def test_evaluation_runner_slot_level_summary_tolerates_missing_decisions() -> None:
    summary = build_slot_level_match_summary(
        expected_metrics=["营收"],
        expected_dimensions=[],
        observed_metrics=["营收"],
        observed_dimensions=[],
        understanding_trace={},
    )

    assert summary["observed"] is False
    assert summary["matched_slot_count"] == 2
    assert summary["match_rate"] == 1.0
    assert summary["slots"]["metrics"]["decision_matched"] is None


def test_evaluation_runner_filters_complex_gate_cases() -> None:
    runner = EvaluationRunner()
    dataset = [
        {"id": "overview_001", "metadata": {"category": "overview"}},
        {"id": "join_001", "metadata": {"category": "join"}},
        {"id": "custom_case", "reference_sql": "SELECT * FROM sales_orders t0 LEFT JOIN inventory_snapshots t1 ON t0.store_name = t1.store_name"},
    ]

    filtered = runner._filter_dataset_cases(dataset, case_ids={"join_001", "custom_case"}, complex_suite=True)

    assert [item["id"] for item in filtered] == ["join_001", "custom_case"]


def test_evaluation_runner_supports_non_execution_holdout_cases(tmp_path: Path) -> None:
    dataset_path = tmp_path / "holdout.json"
    output_path = tmp_path / "holdout-report.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "holdout_case",
                    "question": "最近30天各门店营收情况怎么样？",
                    "execute": False,
                    "expected": {
                        "intent_type": "overview",
                        "metrics": ["营收"],
                        "dimensions": ["门店"],
                        "requires_clarification": False,
                        "strategy": "single_sql",
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = EvaluationRunner()
    report = runner.run(dataset_path, output_path=output_path)

    assert output_path.exists()
    assert report["summary"]["non_execution_case_count"] == 1
    assert report["summary"]["execution_evaluated_case_count"] == 0
    assert report["summary"]["placeholder_input_count"] == 0
    assert report["cases"][0]["execution_skipped"] is True
    assert report["cases"][0]["planning_completed"] is True


def test_evaluation_runner_records_failed_cases_with_empty_payloads() -> None:
    class FakeResponse:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeClient:
        def post(self, path: str, json: dict) -> FakeResponse:  # type: ignore[no-untyped-def]
            assert path == "/api/query-sessions"
            return FakeResponse(
                {
                    "id": "failed_session",
                    "status": "failed",
                    "structured_request": None,
                    "query_plan": None,
                    "execution_result": None,
                    "grounded_context": None,
                    "clarification_questions": None,
                    "clarification_answers": None,
                    "repair_attempts": [],
                }
            )

    runner = EvaluationRunner()
    runner._upsert_semantic_config = lambda *args, **kwargs: None  # type: ignore[method-assign]

    case = runner._run_case(
        FakeClient(),  # type: ignore[arg-type]
        "demo_datasource",
        {
            "id": "failed_case",
            "question": "无法解析的问题",
            "execute": False,
            "expected": {"intent_type": "overview", "metrics": [], "dimensions": [], "strategy": "single_sql"},
        },
        1,
        mode="full",
    )

    assert case["id"] == "failed_case"
    assert case["final_status"] == "failed"
    assert case["strategy_matched"] is False
    assert case["execution_skipped"] is True
    assert case["placeholder_input_detected"] is False


def test_evaluation_runner_flags_placeholder_inputs(tmp_path: Path) -> None:
    dataset_path = tmp_path / "holdout.json"
    dataset_path.write_text(
        json.dumps(
            [
                {
                    "id": "placeholder_case",
                    "question": "最近<NUM>天<ENTITY>营收趋势怎么样？",
                    "execute": False,
                    "expected": {
                        "intent_type": "trend",
                        "metrics": ["营收"],
                        "dimensions": ["品类"],
                        "requires_clarification": False,
                        "strategy": "single_sql",
                    },
                }
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = EvaluationRunner()
    report = runner.run(dataset_path)

    assert report["summary"]["placeholder_input_count"] == 1
    assert report["summary"]["placeholder_input_rate"] == 1.0
    assert report["cases"][0]["placeholder_input_detected"] is True


def test_evaluation_runner_supports_dataset_manifest_with_custom_environment(tmp_path: Path) -> None:
    business_db_path = seed_sqlite_demo(tmp_path / "benchmark-demo.sqlite")
    semantic_config_path = tmp_path / "semantic.json"
    semantic_config_path.write_text(
        json.dumps(
            {
                "metrics": [
                    {
                        "name": "营收",
                        "expression": "SUM(order_amount)",
                        "source_table": "sales_orders",
                        "display_name": "营收",
                        "synonyms": ["销售额"],
                        "default_time_column": "order_date",
                        "priority": 10,
                    }
                ],
                "dimensions": [
                    {
                        "name": "门店",
                        "source_table": "sales_orders",
                        "column": "store_name",
                        "display_name": "门店",
                        "synonyms": ["店铺"],
                        "drilldown_to": [],
                    }
                ],
                "business_terms": [],
                "time_rules": [],
                "sensitive_fields": [],
                "drilldown_rules": [],
                "role_policies": [],
                "default_entity_table": "sales_orders",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    dataset_path = tmp_path / "public-benchmark-subset.json"
    dataset_path.write_text(
        json.dumps(
            {
                "benchmark": "spider",
                "subset_name": "demo_subset",
                "environment": {
                    "datasource": {
                        "name": "spider-demo-subset",
                        "db_type": "sqlite",
                        "database_name": business_db_path.name,
                    },
                    "semantic_config_path": semantic_config_path.name,
                },
                "cases": [
                    {
                        "id": "subset_case_1",
                        "question": "最近30天各门店营收情况怎么样？",
                        "execute": True,
                        "metadata": {"category": "overview", "complexity": "L1"},
                        "expected": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                            "strategy": "single_sql",
                        },
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    runner = EvaluationRunner()
    report = runner.run(dataset_path)

    assert report["dataset_meta"]["benchmark"] == "spider"
    assert report["dataset_meta"]["subset_name"] == "demo_subset"
    assert report["summary"]["task_completion_rate"] >= 0.0


def test_evaluation_runner_evaluates_dependency_contract_signatures() -> None:
    matched, detail = CONTRACT_GATES.evaluate_dependency_contract_match(
        ["drilldown_1[source]:品类", "main[current]:门店 -> comparison[baseline]:门店"],
        {
            "steps": [
                {
                    "step_id": "aggregate_1",
                    "derived_spec": {
                        "compiled_dependency_signature": "drilldown_1[source]:品类",
                    },
                },
                {
                    "step_id": "comparison_rollup_1",
                    "derived_spec": {
                        "compiled_dependency_contract": [
                            {
                                "source_step_id": "main",
                                "role": "current",
                                "binding_dimension": "门店",
                            },
                            {
                                "source_step_id": "comparison",
                                "role": "baseline",
                                "binding_dimension": "门店",
                            },
                        ]
                    },
                },
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["missing_dependency_contract_signatures"] == []

    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": True,
                "dependency_contract_matched": True,
                "end_to_end_matched": True,
                "failure_root_cause": "PASS",
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            }
        ]
    )

    assert summary["dependency_contract_accuracy"] == 1.0
    assert summary["source_step_graph_accuracy"] == 0.0
    assert summary["failure_root_cause_rate"]["PASS"] == 1.0
    assert summary["runtime_binding_repair_activation_rate"] == 0.0


def test_evaluation_runner_tracks_first_blocking_stage_and_stage_success_funnel() -> None:
    summary = _summarize(
        [
            {
                "understanding_success": False,
                "planning_success": False,
                "compilation_success": False,
                "repair_success": False,
                "execution_evaluated": False,
                "execution_success": False,
                "sql_result_evaluated": False,
                "sql_result_matched": False,
                "completed": False,
                "planning_completed": False,
                "execution_requested": False,
                "placeholder_input_detected": False,
                "intent_matched": False,
                "metrics_matched": False,
                "dimensions_matched": False,
                "clarification_matched": False,
                "strategy_matched": False,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 0,
                "required_table_count": 0,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": False,
                "cross_step_input_matched": False,
                "source_step_graph_evaluated": False,
                "source_step_graph_matched": False,
                "wrapper_chain_evaluated": False,
                "wrapper_chain_matched": False,
                "post_node_chain_evaluated": False,
                "post_node_chain_matched": False,
                "step_graph_evaluated": False,
                "step_graph_matched": False,
                "plan_segment_evaluated": False,
                "plan_segment_matched": False,
                "end_to_end_matched": False,
                "failure_root_cause": "U-understanding",
                "first_blocking_stage": "understanding",
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "uses_nested_operator_chain": False,
                "max_wrapper_chain_length": 0,
                "max_post_node_chain_length": 0,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            },
            {
                "understanding_success": True,
                "planning_success": True,
                "compilation_success": True,
                "repair_attempted": True,
                "repair_success": False,
                "execution_evaluated": False,
                "execution_success": False,
                "sql_result_evaluated": False,
                "sql_result_matched": False,
                "completed": False,
                "planning_completed": True,
                "execution_requested": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 1,
                "repair_recovered": False,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 1,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": False,
                "cross_step_input_matched": False,
                "source_step_graph_evaluated": False,
                "source_step_graph_matched": False,
                "wrapper_chain_evaluated": False,
                "wrapper_chain_matched": False,
                "post_node_chain_evaluated": False,
                "post_node_chain_matched": False,
                "step_graph_evaluated": False,
                "step_graph_matched": False,
                "plan_segment_evaluated": False,
                "plan_segment_matched": False,
                "end_to_end_matched": False,
                "failure_root_cause": "R-repair",
                "first_blocking_stage": "repair",
                "uses_complex_sql": True,
                "uses_multitable": True,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "uses_nested_operator_chain": False,
                "max_wrapper_chain_length": 0,
                "max_post_node_chain_length": 0,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            },
        ]
    )

    assert summary["stage_success_funnel"]["understanding"] == 0.5
    assert summary["stage_success_funnel"]["planning"] == 0.5
    assert summary["stage_success_funnel"]["compilation"] == 0.5
    assert summary["stage_success_funnel"]["repair"] == 0.0
    assert summary["first_blocking_stage_rate"]["understanding"] == 0.5
    assert summary["first_blocking_stage_rate"]["repair"] == 0.5
    assert summary["first_blocking_stage_count"]["understanding"] == 1
    assert summary["first_blocking_stage_count"]["repair"] == 1


def test_evaluation_runner_evaluates_cross_step_input_signatures() -> None:
    matched, detail = CONTRACT_GATES.evaluate_cross_step_input_match(
        ["aggregate_main[group_by@main] -> comparison_limit[limit@comparison]"],
        {
            "steps": [
                {
                    "step_id": "comparison_rollup_1",
                    "derived_spec": {
                        "compiled_cross_step_input_nodes": [
                            {
                                "node_id": "aggregate_main",
                                "node_type": "group_by",
                                "source_step_id": "main",
                            },
                            {
                                "node_id": "comparison_limit",
                                "node_type": "limit",
                                "source_step_id": "comparison",
                            },
                        ]
                    },
                }
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["missing_cross_step_input_signatures"] == []

    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": True,
                "cross_step_input_matched": True,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            }
        ]
    )

    assert summary["cross_step_input_accuracy"] == 1.0


def test_evaluation_runner_evaluates_source_step_graph_signatures() -> None:
    matched, detail = CONTRACT_GATES.evaluate_source_step_graph_match(
        ["drilldown_1[source:品类]=>terminal=group_by | deps=main[focus]:门店"],
        {
            "steps": [
                {
                    "step_id": "aggregate_1",
                    "derived_spec": {
                        "compiled_source_step_graph_contracts": [
                            {
                                "source_step_id": "drilldown_1",
                                "role": "source",
                                "binding_dimension": "品类",
                                "step_graph_signature": "terminal=group_by | deps=main[focus]:门店",
                            }
                        ]
                    },
                }
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["missing_source_step_graph_signatures"] == []

    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": False,
                "cross_step_input_matched": False,
                "source_step_graph_evaluated": True,
                "source_step_graph_matched": True,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            }
        ]
    )

    assert summary["source_step_graph_accuracy"] == 1.0


def test_evaluation_runner_evaluates_wrapper_chain_signatures() -> None:
    matched, detail = CONTRACT_GATES.evaluate_wrapper_chain_match(
        ["subquery -> cte"],
        {
            "steps": [
                {
                    "step_id": "main",
                    "derived_spec": {
                        "compiled_wrapper_chain": [
                            {"node_type": "subquery", "wrapper_name": "main_inner"},
                            {"node_type": "cte", "wrapper_name": "main_outer"},
                        ]
                    },
                }
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["missing_wrapper_chain_signatures"] == []

    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": False,
                "cross_step_input_matched": False,
                "wrapper_chain_evaluated": True,
                "wrapper_chain_matched": True,
                "post_node_chain_evaluated": False,
                "post_node_chain_matched": False,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            }
        ]
    )

    assert summary["wrapper_chain_accuracy"] == 1.0


def test_evaluation_runner_evaluates_post_node_chain_signatures() -> None:
    matched, detail = CONTRACT_GATES.evaluate_post_node_chain_match(
        ["having -> window"],
        {
            "steps": [
                {
                    "step_id": "main",
                    "derived_spec": {
                        "compiled_post_node_chain": [
                            {"node_type": "having"},
                            {"node_type": "window"},
                        ]
                    },
                }
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["missing_post_node_chain_signatures"] == []

    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": False,
                "cross_step_input_matched": False,
                "wrapper_chain_evaluated": False,
                "wrapper_chain_matched": False,
                "post_node_chain_evaluated": True,
                "post_node_chain_matched": True,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            }
        ]
    )

    assert summary["post_node_chain_accuracy"] == 1.0


def test_evaluation_runner_evaluates_plan_segment_signatures() -> None:
    matched, detail = CONTRACT_GATES.evaluate_plan_segment_match(
        ["main | aggregate | segment=scan_sales -> group_sales -> aggregate_sales | wrapper=main_subquery | post=having_sales -> window_sales | xstep=main_input | sources=main"],
        {
            "steps": [
                {
                    "step_id": "main",
                    "derived_spec": {
                        "compiled_plan_segment": {
                            "step_id": "main",
                            "segment_kind": "logical_sql_step",
                            "terminal_node_type": "aggregate",
                            "segment_node_ids": ["scan_sales", "group_sales", "aggregate_sales"],
                            "wrapper_node_ids": ["main_subquery"],
                            "post_node_ids": ["having_sales", "window_sales"],
                            "cross_step_input_node_ids": ["main_input"],
                            "source_step_ids": ["main"],
                        }
                    },
                }
            ]
        },
    )

    assert matched is True
    assert detail["evaluated"] is True
    assert detail["missing_plan_segment_signatures"] == []

    summary = _summarize(
        [
            {
                "completed": True,
                "planning_completed": True,
                "execution_requested": False,
                "execution_evaluated": False,
                "placeholder_input_detected": False,
                "intent_matched": True,
                "metrics_matched": True,
                "dimensions_matched": True,
                "clarification_matched": True,
                "strategy_matched": True,
                "repair_attempt_count": 0,
                "clarification_turn_count": 0,
                "clarification_question_count": 0,
                "clarification_answer_count": 0,
                "candidate_table_count": 1,
                "required_table_count": 1,
                "join_count": 0,
                "plan_node_evaluated": False,
                "plan_node_matched": False,
                "join_path_evaluated": False,
                "join_path_matched": False,
                "dependency_contract_evaluated": False,
                "dependency_contract_matched": False,
                "cross_step_input_evaluated": False,
                "cross_step_input_matched": False,
                "source_step_graph_evaluated": False,
                "source_step_graph_matched": False,
                "wrapper_chain_evaluated": False,
                "wrapper_chain_matched": False,
                "post_node_chain_evaluated": False,
                "post_node_chain_matched": False,
                "step_graph_evaluated": False,
                "step_graph_matched": False,
                "plan_segment_evaluated": True,
                "plan_segment_matched": True,
                "uses_complex_sql": False,
                "uses_multitable": False,
                "uses_having": False,
                "uses_window": False,
                "uses_cte": False,
                "uses_subquery": False,
                "grounding_estimated_tokens": 0,
                "execution_elapsed_ms": 0,
                "route_score": 0,
                "decomposition_score": 0,
            }
        ]
    )

    assert summary["plan_segment_accuracy"] == 1.0


def test_evaluation_runner_summarizes_result_quality_observability() -> None:
    extracted = summarize_result_quality_context(
        {
            "result_quality": {
                "visualization": {
                    "coverage_status": "needs_review",
                    "chart_count": 1,
                    "non_empty_dataset_count": 2,
                    "uncovered_dataset_ids": ["comparison"],
                    "chart_dataset_ref_drift_count": 1,
                    "explained_chart_count": 0,
                    "chart_explanation_coverage": 0.0,
                    "chart_explanation_reason_count": 0,
                    "chart_explanation_transformation_count": 0,
                    "chart_result_consistency_checked_count": 1,
                    "chart_result_consistency_coverage": 0.5,
                    "chart_result_mismatch_count": 1,
                    "warning_codes": ["dataset_without_chart"],
                },
                "insight": {
                    "coverage_status": "needs_review",
                    "statement_count": 3,
                    "suggestion_count": 2,
                    "actionable_count": 1,
                    "actionable_suggestion_count": 1,
                    "non_actionable_suggestion_count": 1,
                    "suggestion_actionability_coverage": 0.5,
                    "unsupported_statement_count": 1,
                    "evidence_field_ref_drift_count": 1,
                    "used_fallback": True,
                    "warning_codes": [
                        "unsupported_insight_statement",
                        "insight_evidence_field_ref_drift",
                    ],
                },
            }
        }
    )

    assert extracted["observed"] is True
    assert extracted["visualization_uncovered_dataset_count"] == 1
    assert extracted["visualization_chart_dataset_ref_drift_count"] == 1
    assert extracted["visualization_explained_chart_count"] == 0
    assert extracted["visualization_chart_explanation_coverage"] == 0.0
    assert extracted["visualization_chart_explanation_reason_count"] == 0
    assert extracted["visualization_chart_explanation_transformation_count"] == 0
    assert extracted["visualization_chart_result_consistency_checked_count"] == 1
    assert extracted["visualization_chart_result_consistency_coverage"] == 0.5
    assert extracted["visualization_chart_result_mismatch_count"] == 1
    assert extracted["insight_suggestion_count"] == 2
    assert extracted["insight_actionable_count"] == 1
    assert extracted["insight_actionable_suggestion_count"] == 1
    assert extracted["insight_non_actionable_suggestion_count"] == 1
    assert extracted["insight_suggestion_actionability_coverage"] == 0.5
    assert extracted["insight_used_fallback"] is True
    assert extracted["warning_codes"] == [
        "dataset_without_chart",
        "insight_evidence_field_ref_drift",
        "unsupported_insight_statement",
    ]

    summary = _summarize(
        [
            {
                "completed": True,
                "result_quality_observed": True,
                "visualization_quality_observed": True,
                "visualization_coverage_status": "needs_review",
                "visualization_chart_count": 1,
                "visualization_uncovered_dataset_count": 1,
                "visualization_chart_dataset_ref_drift_count": 1,
                "visualization_option_contract_violation_count": 1,
                "visualization_explained_chart_count": 0,
                "visualization_chart_explanation_coverage": 0.0,
                "visualization_chart_explanation_reason_count": 0,
                "visualization_chart_explanation_transformation_count": 0,
                "visualization_chart_result_consistency_checked_count": 1,
                "visualization_chart_result_consistency_coverage": 0.5,
                "visualization_chart_result_mismatch_count": 1,
                "visualization_warning_codes": [
                    "dataset_without_chart",
                    "chart_option_contract_violation",
                ],
                "insight_quality_observed": True,
                "insight_coverage_status": "needs_review",
                "insight_statement_count": 3,
                "insight_suggestion_count": 2,
                "insight_actionable_count": 1,
                "insight_actionable_suggestion_count": 1,
                "insight_non_actionable_suggestion_count": 1,
                "insight_suggestion_actionability_coverage": 0.5,
                "insight_unsupported_statement_count": 1,
                "insight_evidence_ref_drift_count": 1,
                "insight_evidence_field_ref_drift_count": 1,
                "insight_used_fallback": True,
                "insight_warning_codes": [
                    "unsupported_insight_statement",
                    "insight_evidence_field_ref_drift",
                ],
                "result_quality_warning_codes": [
                    "dataset_without_chart",
                    "insight_evidence_field_ref_drift",
                    "unsupported_insight_statement",
                ],
            },
            {
                "completed": True,
                "result_quality_observed": True,
                "visualization_quality_observed": True,
                "visualization_coverage_status": "covered",
                "visualization_chart_count": 2,
                "visualization_uncovered_dataset_count": 0,
                "visualization_chart_dataset_ref_drift_count": 0,
                "visualization_option_contract_violation_count": 0,
                "visualization_explained_chart_count": 2,
                "visualization_chart_explanation_coverage": 1.0,
                "visualization_chart_explanation_reason_count": 4,
                "visualization_chart_explanation_transformation_count": 2,
                "visualization_chart_result_consistency_checked_count": 2,
                "visualization_chart_result_consistency_coverage": 1.0,
                "visualization_chart_result_mismatch_count": 0,
                "visualization_warning_codes": [],
                "insight_quality_observed": True,
                "insight_coverage_status": "supported",
                "insight_statement_count": 4,
                "insight_suggestion_count": 2,
                "insight_actionable_count": 2,
                "insight_actionable_suggestion_count": 2,
                "insight_non_actionable_suggestion_count": 0,
                "insight_suggestion_actionability_coverage": 1.0,
                "insight_unsupported_statement_count": 0,
                "insight_evidence_ref_drift_count": 0,
                "insight_evidence_field_ref_drift_count": 0,
                "insight_used_fallback": False,
                "insight_warning_codes": [],
                "result_quality_warning_codes": [],
            },
        ]
    )

    assert summary["result_quality_observed_case_rate"] == 1.0
    assert summary["visualization_needs_review_case_count"] == 1
    assert summary["avg_visualization_chart_count"] == 1.5
    assert summary["avg_visualization_uncovered_dataset_count"] == 0.5
    assert summary["avg_visualization_chart_dataset_ref_drift_count"] == 0.5
    assert summary["avg_visualization_option_contract_violation_count"] == 0.5
    assert summary["avg_visualization_explained_chart_count"] == 1.0
    assert summary["avg_visualization_chart_explanation_coverage"] == 0.5
    assert summary["avg_visualization_chart_explanation_reason_count"] == 2.0
    assert summary["avg_visualization_chart_explanation_transformation_count"] == 1.0
    assert summary["avg_visualization_chart_result_consistency_checked_count"] == 1.5
    assert summary["avg_visualization_chart_result_consistency_coverage"] == 0.75
    assert summary["avg_visualization_chart_result_mismatch_count"] == 0.5
    assert summary["visualization_warning_code_counts"] == {
        "chart_option_contract_violation": 1,
        "dataset_without_chart": 1,
    }
    assert summary["insight_needs_review_case_count"] == 1
    assert summary["avg_insight_statement_count"] == 3.5
    assert summary["avg_insight_suggestion_count"] == 2.0
    assert summary["avg_insight_actionable_count"] == 1.5
    assert summary["avg_insight_actionable_suggestion_count"] == 1.5
    assert summary["avg_insight_non_actionable_suggestion_count"] == 0.5
    assert summary["avg_insight_suggestion_actionability_coverage"] == 0.75
    assert summary["avg_insight_unsupported_statement_count"] == 0.5
    assert summary["avg_insight_evidence_ref_drift_count"] == 0.5
    assert summary["avg_insight_evidence_field_ref_drift_count"] == 0.5
    assert summary["insight_fallback_case_rate"] == 0.5
    assert summary["insight_warning_code_counts"] == {
        "insight_evidence_field_ref_drift": 1,
        "unsupported_insight_statement": 1,
    }
