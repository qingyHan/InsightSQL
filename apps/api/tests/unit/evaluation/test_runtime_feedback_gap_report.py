"""运行时反馈 gap 报告测试。

覆盖覆盖率 summary、待处理队列和 gap report 输出。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.feedback.runtime_feedback_gap_report import (
    RuntimeFeedbackGapReportBuilder,
    _trusted_observability_missing_evidence,
)


def test_trusted_observability_missing_evidence_accepts_explicit_empty_repair_attempts() -> None:
    row = {
        "trace": {
            "trace_events": [{"stage": "execution", "status": "succeeded"}],
            "semantic_context": {"matched_metrics": [{"name": "营收"}]},
            "safety_decisions": [{"decision": "allow"}],
            "repair_attempts": [],
            "repair_summary": {"repair_attempt_count": 0},
        }
    }

    assert (
        _trusted_observability_missing_evidence(
            row,
            {
                "trace_events": 1,
                "semantic_context": 1,
                "sql_generation_provenance": 1,
                "safety_decisions": 1,
            },
            {"semantic_matched_metric_count": 1},
        )
        == []
    )


def test_runtime_feedback_gap_report_treats_heuristic_fast_path_as_non_model_backed(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 1}, ensure_ascii=False),
        encoding="utf-8",
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps(
            {
                "id": "s-fast-path",
                "question": "上个月各门店营收差异主要由哪些品类贡献",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T10:00:00",
                "target_ir": {
                    "intent_type": "reason",
                    "metrics": ["营收"],
                    "dimensions": ["门店", "品类"],
                },
                "trace": {
                    "provider": "heuristic_fast_path",
                    "model": "deterministic-share-of-total",
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text("", encoding="utf-8")
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 0}), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 0}), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 0}), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["summary"]["model_backed_session_count"] == 0
    assert payload["summary"]["model_backed_uncovered_session_count"] == 0
    assert payload["collection_plan"]["model_backed_queued_session_candidate_count"] == 0
    assert payload["collection_plan"]["non_model_backed_queued_session_candidate_count"] == 1
    assert payload["provider_coverage"]["heuristic_fast_path"]["model_backed"] is False
    assert payload["collection_queue"]["top_candidates"][0]["is_model_backed"] is False
    action_text = "\n".join(
        f"{item.get('label', '')}\n{item.get('command', '')}\n{item.get('reason', '')}"
        for item in payload["recommended_actions"]
    )
    assert "未覆盖的模型驱动会话反馈" not in action_text
    assert "规则引擎未覆盖会话反馈" in action_text
    assert "低优先级" in action_text
    assert "priority_label" not in action_text
    assert "不能解决模型驱动样本缺口" in action_text
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "模型驱动排队会话: `0`" in markdown
    assert "非模型驱动排队会话: `1`" in markdown
    assert "[规则快速路径/规则快速路径]" in markdown
    assert "heuristic_fast_path" not in markdown
    assert "deterministic-share-of-total" not in markdown


def test_runtime_feedback_gap_report_uses_feedback_trace_when_session_trace_missing(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 1}, ensure_ascii=False),
        encoding="utf-8",
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps(
            {
                "id": "s-local-feedback-trace",
                "question": "最近30天各门店销售额走势如何",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T10:00:00",
                "target_ir": {
                    "intent_type": "trend",
                    "metrics": ["营收"],
                    "dimensions": ["门店"],
                },
                "trace": None,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        json.dumps(
            {
                "session_id": "s-local-feedback-trace",
                "feedback_type": "result_quality",
                "trace": {
                    "understanding_trace": {
                        "provider": "local",
                        "model": "xiyan_sql_qwencoder_7b",
                        "used_fallback": False,
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 1}), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 0}), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 0}), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["summary"]["model_backed_session_count"] == 1
    assert payload["summary"]["model_backed_feedback_session_count"] == 1
    assert payload["summary"]["model_backed_feedback_record_count"] == 1
    assert payload["summary"]["model_backed_feedback_coverage_rate"] == 1.0
    assert "unknown" not in payload["provider_coverage"]
    assert payload["provider_coverage"]["local"]["session_count"] == 1
    assert payload["provider_coverage"]["local"]["feedback_session_count"] == 1
    assert payload["provider_coverage"]["local"]["model_backed"] is True
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "模型驱动会话: `1` / 已关联反馈: `1` / 覆盖率: `1.0`" in markdown
    assert "`本地模型`: 会话 `1` / 已关联反馈 `1`" in markdown


def test_runtime_feedback_gap_report_builds_coverage_and_queue(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 4}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "s1",
                        "question": "最近30天哪个门店营收最高？",
                        "datasource_id": "ds-1",
                        "created_at": "2026-04-09T10:00:00",
                        "target_ir": {"intent_type": "ranking", "metrics": ["营收"], "dimensions": ["门店"]},
                        "trace": {"provider": "local", "model": "xiyan"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s2",
                        "question": "最近30天渠道营收趋势怎么样？",
                        "datasource_id": "ds-1",
                        "created_at": "2026-04-09T09:00:00",
                        "target_ir": {"intent_type": "trend", "metrics": ["营收"], "dimensions": ["渠道"]},
                        "trace": {"provider": "heuristic", "model": "heuristic-simulator"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s3",
                        "question": "最近30天哪个门店营收最高？",
                        "datasource_id": "ds-2",
                        "created_at": "2026-04-09T08:00:00",
                        "target_ir": {"intent_type": "ranking", "metrics": ["营收"], "dimensions": ["门店"]},
                        "trace": {"provider": "local", "model": "xiyan"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s4",
                        "question": "本月各区域毛利怎么样？",
                        "datasource_id": "ds-3",
                        "created_at": "2026-04-09T07:00:00",
                        "target_ir": {"intent_type": "overview", "metrics": ["毛利"], "dimensions": ["区域"]},
                        "trace": {"provider": "local", "model": "xiyan"},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        "\n".join(
            [
                json.dumps({"session_id": "s2", "feedback_type": "result_quality"}, ensure_ascii=False),
                json.dumps({"session_id": "s4", "feedback_type": "result_quality"}, ensure_ascii=False),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 2}, ensure_ascii=False), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 1}, ensure_ascii=False), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 0}, ensure_ascii=False), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["summary"]["feedback_record_count"] == 2
    assert payload["summary"]["feedback_linked_session_count"] == 2
    assert payload["summary"]["feedback_coverage_rate"] == 0.5
    assert payload["summary"]["model_backed_uncovered_session_count"] == 2
    assert payload["summary"]["remaining_record_count"] == 48
    assert payload["provider_coverage"]["local"]["feedback_session_count"] == 1
    assert payload["collection_queue"]["candidate_count"] == 2
    top_candidate = payload["collection_queue"]["top_candidates"][0]
    assert top_candidate["session_id"] in {"s1", "s3"}
    assert top_candidate["priority_label"] == "medium"
    label_reason_text = "\n".join(
        [
            *payload["blockers"],
            *[
                f"{item.get('label', '')}\n{item.get('reason', '')}"
                for item in payload["recommended_actions"]
            ],
        ]
    )
    command_text = "\n".join(
        str(item.get("command", "")) for item in payload["recommended_actions"]
    )
    assert "模型驱动" in label_reason_text
    assert "未覆盖的模型驱动会话反馈" in label_reason_text
    assert "高优先级" in command_text
    assert "累积规则引擎会话" in label_reason_text
    for raw_fragment in (
        "model-backed",
        "heuristic",
        "dashboard",
        "preference",
        "revision",
        "session",
    ):
        assert raw_fragment not in label_reason_text
    assert "priority_label" not in command_text
    refresh_action = next(
        item
        for item in payload["recommended_actions"]
        if item["label"] == "刷新运行反馈导出与看板"
    )
    assert ".venv/bin/python" not in refresh_action["command"]
    assert (
        "uv run --project apps/api python -m evaluation.feedback.refresh_runtime_feedback_assets"
        in refresh_action["command"]
    )
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "## 摘要" in markdown
    assert "会话数: `4` / 已关联反馈会话: `2` / 覆盖率: `0.5`" in markdown
    assert "模型驱动会话: `3` / 已关联反馈: `1` / 覆盖率: `0.3333`" in markdown
    assert "## 供应商覆盖" in markdown
    assert "- `本地模型`: 会话 `3` / 已关联反馈 `1` / 未覆盖 `2` / 唯一问题 `2`" in markdown
    assert "## Summary" not in markdown
    assert "Sessions:" not in markdown
    assert "feedback-linked sessions" not in markdown
    assert "Model-backed 会话" not in markdown
    assert "## Provider Coverage" not in markdown
    assert "feedback-linked `" not in markdown
    assert "unique questions" not in markdown
    assert "中优先级" in markdown
    assert "`medium`" not in markdown
    queue_csv = output_path.with_name(f"{output_path.stem}.queue.csv")
    assert queue_csv.exists()
    with queue_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0]["session_id"] in {"s1", "s3"}


def test_runtime_feedback_gap_report_does_not_block_on_extra_session_only_backlog(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 80}, ensure_ascii=False), encoding="utf-8"
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        "\n".join(
            json.dumps(
                {
                    "id": f"s{index}",
                    "question": f"问题 {index}",
                    "trace": {"provider": "api", "model": "remote-model"},
                },
                ensure_ascii=False,
            )
            for index in range(80)
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_rows = [
        {
            "session_id": f"s{index}",
            "feedback_type": "result_quality",
            "trace": {
                "understanding_trace": {"provider": "api", "model": "remote-model"},
                "trace_events": [{"stage": "execution", "status": "succeeded"}],
                "semantic_context": {"matched_metrics": [{"name": "营收"}]},
                "sql_generation_provenance": {"source": "compiler"},
                "safety_decisions": [{"decision": "allow"}],
                "repair_attempts": [],
                "repair_summary": {"repair_attempt_count": 0},
            },
        }
        for index in range(50)
    ]
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in feedback_rows) + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 50}), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 10}), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 10}), encoding="utf-8")

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
    )

    assert payload["summary"]["model_backed_uncovered_session_count"] == 30
    assert payload["summary"]["remaining_model_backed_record_count"] == 0
    assert payload["summary"]["remaining_record_count"] == 0
    assert payload["summary"]["remaining_preference_count"] == 0
    assert payload["summary"]["remaining_revision_count"] == 0
    assert payload["collection_plan"]["model_backed_queued_session_candidate_count"] == 30
    assert not any("模型驱动会话未采集反馈" in item for item in payload["blockers"])


def test_runtime_feedback_gap_report_builds_collection_plan_when_queue_cannot_cover_targets(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 1}, ensure_ascii=False), encoding="utf-8"
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps(
            {
                "id": "s1",
                "question": "最近30天营收怎么样？",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T10:00:00",
                "target_ir": {"intent_type": "overview", "metrics": ["营收"]},
                "trace": {"provider": "local", "model": "xiyan"},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        json.dumps({"session_id": "s1", "feedback_type": "result_quality"}, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 1}, ensure_ascii=False), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 1}, ensure_ascii=False), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 1}, ensure_ascii=False), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["collection_queue"]["candidate_count"] == 0
    assert payload["collection_plan"] == {
        "target_record_count": 50,
        "current_record_count": 1,
        "remaining_record_count": 49,
        "target_preference_count": 10,
        "current_preference_count": 1,
        "remaining_preference_count": 9,
        "target_revision_count": 10,
        "current_revision_count": 1,
        "remaining_revision_count": 9,
        "target_model_backed_record_count": 10,
        "current_model_backed_record_count": 0,
        "remaining_model_backed_record_count": 10,
        "queued_session_candidate_count": 0,
        "model_backed_queued_session_candidate_count": 0,
        "non_model_backed_queued_session_candidate_count": 0,
        "minimum_new_session_count": 49,
        "requires_new_sessions": True,
        "minimum_new_model_backed_session_count": 10,
        "requires_model_backed_sessions": True,
        "needs_preference_labels": True,
        "needs_revision_labels": True,
    }
    assert any(
        item["label"] == "采集新增真实查询反馈"
        and "minimum_new_session_count=49" in item["command"]
        for item in payload["recommended_actions"]
    )
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "## 采集计划" in markdown
    assert "需要新增会话: `是`" in markdown
    assert "最少新增会话: `49`" in markdown
    assert "## Collection Plan" not in markdown
    assert "Requires new sessions" not in markdown
    assert "Minimum new sessions" not in markdown
    assert "## 待采集优先队列" in markdown
    assert "- 暂无未覆盖会话" in markdown
    assert "## Top Collection Queue" not in markdown
    assert "No uncovered sessions" not in markdown


def test_runtime_feedback_gap_report_requires_new_sessions_for_model_backed_gap(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 1}, ensure_ascii=False),
        encoding="utf-8",
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps(
            {
                "id": "s-heuristic",
                "question": "最近30天营收怎么样？",
                "datasource_id": "ds-1",
                "created_at": "2026-04-09T10:00:00",
                "target_ir": {"intent_type": "overview", "metrics": ["营收"]},
                "trace": {"provider": "heuristic", "model": "heuristic-simulator"},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text("", encoding="utf-8")
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(
        json.dumps({"record_count": 50}, ensure_ascii=False),
        encoding="utf-8",
    )
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(
        json.dumps({"record_count": 10}, ensure_ascii=False),
        encoding="utf-8",
    )
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(
        json.dumps({"record_count": 10}, ensure_ascii=False),
        encoding="utf-8",
    )
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["collection_plan"]["remaining_record_count"] == 0
    assert payload["collection_plan"]["remaining_model_backed_record_count"] == 10
    assert (
        payload["collection_plan"]["non_model_backed_queued_session_candidate_count"]
        == 1
    )
    assert payload["collection_plan"]["model_backed_queued_session_candidate_count"] == 0
    assert payload["collection_plan"]["requires_new_sessions"] is True
    assert payload["collection_plan"]["minimum_new_session_count"] == 10
    assert payload["collection_plan"]["requires_model_backed_sessions"] is True
    assert payload["collection_plan"]["minimum_new_model_backed_session_count"] == 10


def test_runtime_feedback_gap_report_blocks_ready_when_model_backed_feedback_records_missing(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 50}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        "\n".join(
            json.dumps(
                {
                    "id": f"s{index}",
                    "question": f"问题 {index}",
                    "datasource_id": "ds-1",
                    "created_at": f"2026-04-09T10:{index:02d}:00",
                    "target_ir": {"intent_type": "overview", "metrics": ["营收"]},
                    "trace": {"provider": "heuristic", "model": "heuristic-simulator"},
                },
                ensure_ascii=False,
            )
            for index in range(50)
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_path.write_text(
        "\n".join(
            json.dumps(
                {
                    "session_id": f"s{index}",
                    "raw_question": f"问题 {index}",
                    "feedback_type": "workflow",
                    "trace": {
                        "runtime_backend": "heuristic",
                        "understanding_trace": {
                            "provider": "heuristic",
                            "model": "heuristic-simulator",
                        },
                        "trace_events": [{"stage": "execution", "status": "succeeded"}],
                        "semantic_context": {"matched_metrics": [{"name": "营收"}]},
                        "safety_decisions": [{"decision": "allow"}],
                        "repair_attempts": [],
                        "repair_summary": {"repair_attempt_count": 0},
                        "trusted_observability_summary": {
                            "trace_event_count": 1,
                            "safety_decision_count": 1,
                            "normalized_repair_attempt_count": 0,
                        },
                    },
                },
                ensure_ascii=False,
            )
            for index in range(50)
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 50}, ensure_ascii=False), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 10}, ensure_ascii=False), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 10}, ensure_ascii=False), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["summary"]["remaining_record_count"] == 0
    assert payload["summary"]["remaining_preference_count"] == 0
    assert payload["summary"]["remaining_revision_count"] == 0
    assert payload["summary"]["model_backed_feedback_record_count"] == 0
    assert payload["summary"]["target_model_backed_record_count"] == 10
    assert payload["summary"]["remaining_model_backed_record_count"] == 10
    assert payload["summary"]["ready_for_operational_tuning"] is False
    assert any("模型驱动反馈目标为 10 条" in item for item in payload["blockers"])
    action_text = "\n".join(
        f"{item.get('label', '')}\n{item.get('reason', '')}"
        for item in payload["recommended_actions"]
    )
    assert "采集新增模型驱动查询反馈" in action_text
    assert "不能把纯规则引擎反馈当成运行调优成熟证据" in action_text
    api_collection_action = next(
        item
        for item in payload["recommended_actions"]
        if item["label"] == "采集新增模型驱动查询反馈"
    )
    assert "INSIGHTSQL_LLM_BACKEND=api" in api_collection_action["command"]
    local_api_collection_action = next(
        (
            item
            for item in payload["recommended_actions"]
            if item["label"] == "采集新增本地/API 路由模型驱动查询反馈"
        ),
        None,
    )
    assert local_api_collection_action is not None
    assert "INSIGHTSQL_LLM_BACKEND=local_api" in local_api_collection_action["command"]
    assert "--target-records 10" in local_api_collection_action["command"]
    assert "--require-model-backed" in local_api_collection_action["command"]
    assert "远程 API" in local_api_collection_action["reason"]
    assert "本地/API 路由" in local_api_collection_action["reason"]
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "模型驱动反馈目标: `10` / 当前: `0` / 剩余: `10`" in markdown
    assert "运行调优准入: `否`" in markdown


def test_runtime_feedback_gap_report_blocks_ready_when_result_quality_needs_review(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 50}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        "\n".join(
            json.dumps(
                {
                    "id": f"s{index}",
                    "question": f"问题 {index}",
                    "datasource_id": "ds-1",
                    "created_at": "2026-04-09T10:00:00",
                    "target_ir": {"intent_type": "overview", "metrics": ["营收"]},
                    "trace": {"provider": "local", "model": "xiyan"},
                },
                ensure_ascii=False,
            )
            for index in range(50)
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_rows = []
    for index in range(50):
        row = {
            "session_id": f"s{index}",
            "feedback_type": "result_quality",
            "trace": {"runtime_backend": "compatible_api"},
        }
        if index == 0:
            row["ui_context"] = {
                "result_quality_observed": True,
                "result_quality_needs_review": True,
                "result_quality_warning_codes": ["insight_evidence_ref_drift"],
                "result_quality_review_action": {"key": "mark_for_revision"},
            }
            row["trace"]["result_quality_summary"] = {
                "observed": True,
                "needs_review": True,
                "warning_codes": ["insight_evidence_ref_drift"],
            }
        if index == 1:
            row["raw_question"] = "图表数据集引用是否正确？"
            row["trace"]["result_quality_summary"] = {
                "observed": True,
                "needs_review": True,
                "warning_codes": ["chart_dataset_ref_drift"],
            }
            row["trace"]["trace_events"] = [
                {"stage": "execution", "status": "failed", "message": "SQL 执行失败"}
            ]
        feedback_rows.append(row)
    feedback_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in feedback_rows) + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 50}, ensure_ascii=False), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 10}, ensure_ascii=False), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 10}, ensure_ascii=False), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["summary"]["remaining_record_count"] == 0
    assert payload["summary"]["remaining_preference_count"] == 0
    assert payload["summary"]["remaining_revision_count"] == 0
    assert payload["summary"]["result_quality_feedback_record_count"] == 2
    assert payload["summary"]["result_quality_needs_review_record_count"] == 1
    assert payload["summary"]["result_quality_warning_code_distribution"] == {
        "chart_dataset_ref_drift": 1,
        "insight_evidence_ref_drift": 1,
    }
    assert payload["summary"]["result_quality_warning_label_distribution"] == {
        "图表数据集引用漂移": 1,
        "洞察引用漂移": 1,
    }
    assert payload["summary"]["result_quality_failed_trace_stage_distribution"] == {
        "sql_execution": 1
    }
    assert payload["result_quality_review_gap"]["top_review_records"][0][
        "failed_trace_stages"
    ] == ["sql_execution"]
    assert payload["summary"]["result_quality_review_clear"] is False
    assert payload["summary"]["ready_for_operational_tuning"] is False
    assert any("结果质量" in item for item in payload["blockers"])
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "结果质量复核准入: `否`" in markdown
    assert "结果质量失败轨迹阶段: `SQL 执行: 1`" in markdown
    assert "图表数据集引用漂移 / SQL 执行" in markdown
    assert "Result quality review clear" not in markdown
    assert "Result quality failed trace stages" not in markdown
    result_quality_csv = output_path.with_name(f"{output_path.stem}.result-quality.csv")
    assert result_quality_csv.exists()
    with result_quality_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == [
        {
            "session_id": "s1",
            "feedback_id": "",
            "feedback_type": "result_quality",
            "created_at": "",
            "runtime_backend": "compatible_api",
            "provider": "local",
            "model": "xiyan",
            "warning_codes": "chart_dataset_ref_drift",
            "warning_labels": "图表数据集引用漂移",
            "failed_trace_stages": "sql_execution",
            "review_action": "",
            "question": "图表数据集引用是否正确？",
        },
    ]


def test_runtime_feedback_gap_report_blocks_ready_when_trusted_observability_missing(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 50}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        "\n".join(
            json.dumps(
                {
                    "id": f"s{index}",
                    "question": f"问题 {index}",
                    "datasource_id": "ds-1",
                    "created_at": "2026-04-09T10:00:00",
                    "target_ir": {"intent_type": "overview", "metrics": ["营收"]},
                    "trace": {"provider": "local", "model": "xiyan"},
                },
                ensure_ascii=False,
            )
            for index in range(50)
        )
        + "\n",
        encoding="utf-8",
    )
    feedback_path = tmp_path / "runtime_feedback.jsonl"
    feedback_rows = []
    for index in range(50):
        row = {
            "session_id": f"s{index}",
            "raw_question": f"问题 {index}",
            "created_at": f"2026-04-09T10:{index:02d}:00",
            "feedback_type": "workflow",
            "trace": {
                "runtime_backend": "compatible_api",
                "trusted_observability_summary": {
                    "evidence_type_distribution": {"trace_events": 1},
                    "semantic_matched_metric_count": 1,
                    "semantic_matched_dimension_count": 1,
                },
            },
        }
        if index == 49:
            row["trace"] = {"runtime_backend": "compatible_api"}
        feedback_rows.append(row)
    feedback_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in feedback_rows) + "\n",
        encoding="utf-8",
    )
    feedback_manifest = tmp_path / "runtime_feedback_manifest.json"
    feedback_manifest.write_text(json.dumps({"record_count": 50}, ensure_ascii=False), encoding="utf-8")
    preference_manifest = tmp_path / "runtime_feedback_preference_manifest.json"
    preference_manifest.write_text(json.dumps({"record_count": 10}, ensure_ascii=False), encoding="utf-8")
    revision_manifest = tmp_path / "runtime_feedback_revision_manifest.json"
    revision_manifest.write_text(json.dumps({"record_count": 10}, ensure_ascii=False), encoding="utf-8")
    output_path = tmp_path / "runtime_feedback_gap_report.json"

    payload = RuntimeFeedbackGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        feedback_path=feedback_path,
        feedback_manifest_path=feedback_manifest,
        preference_manifest_path=preference_manifest,
        revision_manifest_path=revision_manifest,
        output_path=output_path,
    )

    assert payload["summary"]["remaining_record_count"] == 0
    assert payload["summary"]["remaining_preference_count"] == 0
    assert payload["summary"]["remaining_revision_count"] == 0
    assert payload["summary"]["result_quality_review_clear"] is True
    assert payload["summary"]["trusted_observability_observed_record_count"] == 49
    assert payload["summary"]["trusted_observability_missing_record_count"] == 50
    assert payload["summary"]["trusted_observability_observed_rate"] == 0.98
    assert payload["summary"]["trusted_observability_coverage_clear"] is False
    assert payload["summary"]["trusted_observability_semantic_evidence_record_count"] == 49
    assert payload["summary"]["trusted_observability_semantic_evidence_count_distribution"] == {
        "semantic_matched_dimension_count": 49,
        "semantic_matched_metric_count": 49,
    }
    assert payload["summary"]["trusted_observability_evidence_type_distribution"] == {
        "semantic_context": 49,
        "trace_events": 49,
    }
    assert payload["summary"]["trusted_observability_missing_evidence_distribution"] == {
        "repair_attempts": 50,
        "safety_decisions": 50,
        "sql_generation_provenance": 50,
        "semantic_context": 1,
        "trace_events": 1,
    }
    assert payload["summary"]["ready_for_operational_tuning"] is False
    assert any("可信观测" in item for item in payload["blockers"])
    assert payload["trusted_observability_gap"]["missing_record_count"] == 50
    missing_records = payload["trusted_observability_gap"]["top_missing_records"]
    assert len(missing_records) == 50
    assert missing_records[0] == {
        "session_id": "s0",
        "feedback_id": "",
        "feedback_type": "workflow",
        "created_at": "2026-04-09T10:00:00",
        "runtime_backend": "compatible_api",
        "provider": "local",
        "model": "xiyan",
        "question": "问题 0",
        "missing_evidence": [
            "sql_generation_provenance",
            "safety_decisions",
            "repair_attempts",
        ],
    }
    assert missing_records[-1] == {
        "session_id": "s49",
        "feedback_id": "",
        "feedback_type": "workflow",
        "created_at": "2026-04-09T10:49:00",
        "runtime_backend": "compatible_api",
        "provider": "local",
        "model": "xiyan",
        "question": "问题 49",
        "missing_evidence": [
            "trace_events",
            "semantic_context",
            "sql_generation_provenance",
            "safety_decisions",
            "repair_attempts",
        ],
    }
    markdown = output_path.with_suffix(".md").read_text(encoding="utf-8")
    assert "可信观测已覆盖记录: `49`" in markdown
    assert "可信观测准入: `否`" in markdown
    assert "可信观测缺失证据: `Trace 事件: 1 · 语义上下文: 1 · SQL 生成证据: 50 · 安全决策: 50 · 修复尝试: 50`" in markdown
    assert "Trusted observability observed records" not in markdown
    assert "Trusted observability coverage clear" not in markdown
    assert "repair_attempts" not in markdown
    assert "sql_generation_provenance" not in markdown
    assert "`s0` [兼容 API/本地模型/xiyan] 工作流体验: 问题 0" in markdown
    assert "`s9` [兼容 API/本地模型/xiyan] 工作流体验: 问题 9" in markdown
    assert "[compatible_api/local/xiyan]" not in markdown
    assert "`workflow`" not in markdown
    trusted_observability_csv = output_path.with_name(
        f"{output_path.stem}.trusted-observability.csv"
    )
    assert trusted_observability_csv.exists()
    with trusted_observability_csv.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 50
    assert rows[0] == {
        "session_id": "s0",
        "feedback_id": "",
        "feedback_type": "workflow",
        "created_at": "2026-04-09T10:00:00",
        "runtime_backend": "compatible_api",
        "provider": "local",
        "model": "xiyan",
        "missing_evidence": "SQL 生成证据,安全决策,修复尝试",
        "question": "问题 0",
    }
    assert rows[-1] == {
        "session_id": "s49",
        "feedback_id": "",
        "feedback_type": "workflow",
        "created_at": "2026-04-09T10:49:00",
        "runtime_backend": "compatible_api",
        "provider": "local",
        "model": "xiyan",
        "missing_evidence": "Trace 事件,语义上下文,SQL 生成证据,安全决策,修复尝试",
        "question": "问题 49",
    }
