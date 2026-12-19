"""DiagBench 对抗基线运行器测试。

覆盖基线协议的安全与结构契约：只读 SQL 白名单（拒绝写操作与多语句）、
模型输出 JSON 提取的容错边界、基线报告与评分器的结构对接
（无结论/无证据要点时的幻觉判罚）。
"""

from __future__ import annotations

import pytest
from evaluation.diagbench.run_baseline import (
    ReadOnlySqliteExecutor,
    build_baseline_report,
    extract_json_object,
)
from evaluation.diagbench.scenario_loader import (
    DiagBenchScenario,
    ScenarioGroundTruth,
    ScenarioPublicView,
)
from evaluation.diagbench.scoring import DiagBenchScorer


def _scenario() -> DiagBenchScenario:
    return DiagBenchScenario(
        public=ScenarioPublicView(
            scenario_id="s1",
            difficulty="single_factor",
            question="毛利率为什么下降",
            analysis_start="2025-03-01",
            analysis_end="2026-03-01",
        ),
        ground_truth=ScenarioGroundTruth(
            scenario_id="s1",
            root_cause_id="rc",
            statement="北区服饰成本上升",
            expected_terms=("服饰", "北区"),
            expected_direction="上升",
            key_evidence=({"evidence_id": "e1", "match_keywords": ["服饰", "上升"]},),
        ),
    )


def test_readonly_executor_rejects_write_and_multi_statement(tmp_path) -> None:
    import sqlite3

    database = tmp_path / "probe.sqlite"
    sqlite3.connect(database).executescript(
        "CREATE TABLE t (x INTEGER); INSERT INTO t VALUES (1);"
    )
    executor = ReadOnlySqliteExecutor(database)
    columns, rows = executor.execute("SELECT x FROM t")
    assert columns == ["x"] and rows == [(1,)]
    with pytest.raises(ValueError):
        executor.execute("DELETE FROM t")
    with pytest.raises(ValueError):
        executor.execute("SELECT 1; SELECT 2")


def test_extract_json_object_tolerates_noise_and_rejects_garbage() -> None:
    payload = extract_json_object('好的，我来查询：\n```json\n{"action": "sql", "query": "SELECT 1"}\n```')
    assert payload == {"action": "sql", "query": "SELECT 1"}
    assert extract_json_object("完全没有 JSON") is None


def test_baseline_report_without_findings_is_scored_as_hallucination() -> None:
    report = build_baseline_report(_scenario(), "服饰北区成本上升导致下滑", [], query_count=4)
    score = DiagBenchScorer().score(report, _scenario().ground_truth)
    assert score.hallucination_rate == 1.0
    assert score.evidence_completeness == 0.0


def test_baseline_report_with_findings_scores_normally() -> None:
    report = build_baseline_report(
        _scenario(),
        "服饰·北区采购成本上升导致毛利下滑",
        ["服饰品类北区单位成本上升约21%"],
        query_count=6,
    )
    score = DiagBenchScorer().score(report, _scenario().ground_truth)
    assert score.diagnosis_correct
    assert score.hallucination_rate == 0.0
    assert score.evidence_completeness == 1.0
    assert score.query_count == 6
