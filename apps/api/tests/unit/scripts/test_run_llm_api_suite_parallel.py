"""LLM API 并行评测报告合并测试。

覆盖并行 case report 合并时的 contract gate、严格 E2E 和 summary 字段聚合。
不覆盖真实 LLM 调用、评测 case 执行或并发调度进程。
"""

import json
from pathlib import Path

import pytest

from scripts import run_llm_api_suite_parallel


def _case(case_id: str, *, contract_matched: bool) -> dict:
    return {
        "id": case_id,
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
        "result_end_to_end_matched": True,
        "contract_end_to_end_matched": contract_matched,
        "strict_end_to_end_matched": contract_matched,
        "end_to_end_matched": contract_matched,
        "contract_gate_required_count": 1,
        "contract_gate_matched": contract_matched,
        "contract_gate_blockers": [] if contract_matched else ["post_node_chain"],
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


def test_merge_reports_writes_summary_breakdown_and_integrity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dataset_path = tmp_path / "dataset.json"
    output_path = tmp_path / "merged.json"
    shard_a = tmp_path / "shard_a.report.json"
    shard_b = tmp_path / "shard_b.report.json"
    expected_cases = [{"id": "case_1"}, {"id": "case_2"}]
    dataset_path.write_text(
        json.dumps({"cases": expected_cases}, ensure_ascii=False),
        encoding="utf-8",
    )
    shard_a.write_text(
        json.dumps({"cases": [_case("case_2", contract_matched=True)]}, ensure_ascii=False),
        encoding="utf-8",
    )
    shard_b.write_text(
        json.dumps({"cases": [_case("case_1", contract_matched=False)]}, ensure_ascii=False),
        encoding="utf-8",
    )

    def fake_summarize(cases: list[dict]) -> tuple[dict, dict, None]:
        contract_count = sum(1 for case in cases if case["contract_end_to_end_matched"])
        return (
            {
                "result_end_to_end_accuracy": 1.0,
                "contract_end_to_end_accuracy": contract_count / len(cases),
            },
            {"by_first_blocking_stage": {"pass": {"case_count": len(cases)}}},
            None,
        )

    monkeypatch.setattr(run_llm_api_suite_parallel, "_summarize_cases", fake_summarize)

    actual_count, errors = run_llm_api_suite_parallel._merge_reports(
        [shard_a, shard_b],
        output_path,
        dataset_path,
        expected_cases,
    )

    payload = json.loads(output_path.read_text(encoding="utf-8"))
    assert actual_count == 2
    assert errors == []
    assert payload["integrity"]["complete"] is True
    assert [case["id"] for case in payload["cases"]] == ["case_1", "case_2"]
    assert payload["summary"]["result_end_to_end_accuracy"] == 1.0
    assert payload["summary"]["contract_end_to_end_accuracy"] == 0.5
    assert payload["breakdown"]["by_first_blocking_stage"]["pass"]["case_count"] == 2
