"""Holdout gap 报告测试。

覆盖 source pool、placeholder、duplicate cleanup、ready candidate 和 session 计数差异诊断。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.holdout_gap_report import HoldoutGapReportBuilder


def test_holdout_gap_report_surfaces_source_pool_and_placeholder_gaps(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 6}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        "\n".join(
            [
                json.dumps(
                    {"question": "最近30天哪个门店营收最高？", "trace": {"provider": "local"}},
                    ensure_ascii=False,
                ),
                json.dumps(
                    {"question": "最近30天哪个门店营收最高？", "trace": {"provider": "local"}},
                    ensure_ascii=False,
                ),
                json.dumps(
                    {"question": "最近30天服装品类营收趋势怎么样？", "trace": {"provider": "local"}},
                    ensure_ascii=False,
                ),
                json.dumps(
                    {"question": "最近30天服装品类营收趋势怎么样？", "trace": {"provider": "heuristic"}},
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "question": "上个月各门店营收差异主要由哪些品类贡献",
                        "trace": {
                            "provider": "heuristic_fast_path",
                            "model": "deterministic-share-of-total",
                        },
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    real_reviewed = tmp_path / "real_reviewed.json"
    real_reviewed.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_001",
                        "question": "最近30天哪个门店营收最高？",
                        "question_redacted": "最近<NUM>天哪个门店营收最高？",
                        "review_template": {"approved": True, "question_use_redacted": True},
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "included_context_bound_candidate_count": 1,
                    "context_bound_unique_question_count": 1,
                },
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "question": "最近30天哪个门店营收最高？",
                        "metadata": {"requires_standalone_context_resolution": True},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    demo_reviewed = tmp_path / "demo_reviewed.json"
    demo_reviewed.write_text(json.dumps({"candidates": [{}]}, ensure_ascii=False, indent=2), encoding="utf-8")
    real_dataset = tmp_path / "real_shadow_holdout.json"
    real_dataset.write_text(
        json.dumps([{"question": "最近<NUM>天哪个门店营收最高？"}], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    demo_dataset = tmp_path / "demo_shadow_holdout.json"
    demo_dataset.write_text(
        json.dumps(
            {
                "environment": {"datasource": {"name": "demo-enterprise-analytics"}},
                "cases": [{"question": "最近30天各区域营收情况怎么样？"}],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "holdout_gap_report.json"

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=real_reviewed,
        demo_reviewed_path=demo_reviewed,
        real_dataset_path=real_dataset,
        demo_dataset_path=demo_dataset,
        output_path=output,
    )

    assert payload["summary"]["real_remaining_to_target"] == 39
    assert payload["summary"]["real_approved_unique_question_count"] == 1
    assert payload["summary"]["real_approved_duplicate_question_count"] == 0
    assert payload["summary"]["real_source_sufficient"] is False
    assert payload["summary"]["real_source_gap"] == 38
    assert payload["summary"]["real_placeholder_count"] == 1
    assert payload["summary"]["model_backed_unique_question_count"] == 2
    assert payload["summary"]["real_derived_candidate_count"] == 0
    assert payload["summary"]["real_context_bound_unique_question_count"] == 1
    assert payload["summary"]["real_standalone_ready_unique_question_count"] == 0
    assert payload["summary"]["real_pending_context_cleanup_count"] == 1
    assert payload["summary"]["demo_approved_unique_question_count"] == 1
    assert payload["summary"]["demo_source_sufficient"] is False
    assert payload["provider_question_pool"]["local"]["unique_question_count"] == 2
    assert payload["provider_question_pool"]["heuristic_fast_path"]["model_backed"] is False
    assert any(
        "--derived-candidates configs/evaluation/real_holdout_derived_candidates.json --only-model-backed --dedupe-by-question" in action["command"]
        for action in payload["recommended_actions"]
    )
    assert any(
        action["label"] == "清理真实留出集上下文继承题"
        for action in payload["recommended_actions"]
    )
    python_commands = [
        action["command"]
        for action in payload["recommended_actions"]
        if "evaluation." in action["command"]
    ]
    assert python_commands
    assert not [command for command in python_commands if ".venv/bin/python" in command]
    assert all("uv run --project apps/api python" in command for command in python_commands)
    assert output.exists()
    assert output.with_suffix(".md").exists()


def test_holdout_gap_report_surfaces_duplicate_cleanup_action(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 2}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps({"question": "最近30天门店营收怎么样？", "trace": {"provider": "local"}}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    real_reviewed = tmp_path / "real_reviewed.json"
    real_reviewed.write_text(json.dumps({"candidates": []}, ensure_ascii=False, indent=2), encoding="utf-8")
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(json.dumps({"source_summary": {}}, ensure_ascii=False, indent=2), encoding="utf-8")
    demo_reviewed = tmp_path / "demo_reviewed.json"
    demo_reviewed.write_text(json.dumps({"candidates": []}, ensure_ascii=False, indent=2), encoding="utf-8")
    real_dataset = tmp_path / "real_shadow_holdout.json"
    real_dataset.write_text(
        json.dumps(
            [
                {"question": "最近30天门店营收怎么样？"},
                {"question": "最近30天门店营收怎么样？"},
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    demo_dataset = tmp_path / "demo_shadow_holdout.json"
    demo_dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=real_reviewed,
        demo_reviewed_path=demo_reviewed,
        real_dataset_path=real_dataset,
        demo_dataset_path=demo_dataset,
    )

    assert payload["summary"]["real_approved_duplicate_question_count"] == 1
    assert any(
        action["label"] == "清理真实留出集已批准重复题"
        for action in payload["recommended_actions"]
    )


def test_holdout_gap_report_counts_standalone_ready_candidates_after_cleanup(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 1}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps({"question": "最近30天哪个门店营收最高？", "trace": {"provider": "local"}}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "included_context_bound_candidate_count": 1,
                    "context_bound_unique_question_count": 1,
                },
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "question": "最近30天哪个门店营收最高？",
                        "metadata": {"requires_standalone_context_resolution": True},
                        "standalone_context_resolution": {
                            "status": "resolved",
                            "resolved_question": "最近30天朝阳店哪个门店营收最高？",
                        },
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    empty_json = tmp_path / "empty.json"
    empty_json.write_text(json.dumps({"candidates": []}, ensure_ascii=False), encoding="utf-8")
    empty_dataset = tmp_path / "empty_dataset.json"
    empty_dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=empty_json,
        demo_reviewed_path=empty_json,
        real_dataset_path=empty_dataset,
        demo_dataset_path=empty_dataset,
    )

    assert payload["summary"]["real_standalone_ready_unique_question_count"] == 1
    assert payload["summary"]["real_pending_context_cleanup_count"] == 0


def test_holdout_gap_report_uses_unique_context_bound_source_summary(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 4}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text("", encoding="utf-8")
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "included_context_bound_candidate_count": 3,
                    "context_bound_unique_question_count": 1,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    empty_json = tmp_path / "empty.json"
    empty_json.write_text(json.dumps({"candidates": []}, ensure_ascii=False), encoding="utf-8")
    empty_dataset = tmp_path / "empty_dataset.json"
    empty_dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=empty_json,
        demo_reviewed_path=empty_json,
        real_dataset_path=empty_dataset,
        demo_dataset_path=empty_dataset,
    )

    assert payload["summary"]["real_context_bound_candidate_count"] == 3
    assert payload["summary"]["real_context_bound_unique_question_count"] == 1


def test_holdout_gap_report_surfaces_candidate_filter_diagnostics(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 50}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text("", encoding="utf-8")
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "session_candidate_count": 50,
                    "session_unique_question_count": 12,
                    "included_candidate_count": 0,
                    "included_unique_question_count": 0,
                    "skipped_non_model_backed_count": 50,
                    "skipped_duplicate_candidate_count": 38,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    empty_json = tmp_path / "empty.json"
    empty_json.write_text(json.dumps({"candidates": []}, ensure_ascii=False), encoding="utf-8")
    empty_dataset = tmp_path / "empty_dataset.json"
    empty_dataset.write_text("[]", encoding="utf-8")
    output = tmp_path / "holdout-gap-report.json"

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=empty_json,
        demo_reviewed_path=empty_json,
        real_dataset_path=empty_dataset,
        demo_dataset_path=empty_dataset,
        output_path=output,
    )

    assert payload["summary"]["real_candidate_included_count"] == 0
    assert payload["summary"]["real_candidate_included_unique_question_count"] == 0
    assert payload["summary"]["real_candidate_skipped_non_model_backed_count"] == 50
    assert payload["summary"]["real_candidate_skipped_duplicate_count"] == 38
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "候选过滤诊断" in markdown
    assert "跳过非模型驱动 `50`" in markdown
    assert "跳过重复 `38`" in markdown
    assert "Candidate filter diagnostics" not in markdown
    assert "skipped non-model-backed" not in markdown


def test_holdout_gap_report_surfaces_invalid_real_derived_candidate_diagnostics(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 0}, ensure_ascii=False), encoding="utf-8"
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text("", encoding="utf-8")
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "model_backed_unique_question_count": 0,
                    "invalid_derived_candidate_count": 2,
                    "derived_candidate_count": 0,
                    "derived_unique_question_count": 0,
                    "derived_model_backed_unique_question_count": 0,
                },
                "invalid_derived_candidates": [
                    {
                        "source_path": "configs/evaluation/real_holdout_derived_candidates.json",
                        "candidate_index": 1,
                        "reason": (
                            "derived candidate must record metadata.provider or "
                            "metadata.model_backed for source classification"
                        ),
                    },
                    {
                        "source_path": "configs/evaluation/real_holdout_derived_candidates.json",
                        "candidate_index": 2,
                        "reason": "`target_ir` must be a JSON object",
                    },
                ],
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    empty_json = tmp_path / "empty.json"
    empty_json.write_text(json.dumps({"candidates": []}, ensure_ascii=False), encoding="utf-8")
    empty_dataset = tmp_path / "empty_dataset.json"
    empty_dataset.write_text("[]", encoding="utf-8")
    output = tmp_path / "holdout-gap-report.json"

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=empty_json,
        demo_reviewed_path=empty_json,
        real_dataset_path=empty_dataset,
        demo_dataset_path=empty_dataset,
        output_path=output,
    )

    assert payload["summary"]["real_invalid_derived_candidate_count"] == 2
    assert payload["summary"]["real_invalid_derived_candidate_reason_distribution"] == {
        "缺少来源分类字段": 1,
        "target_ir 不是对象": 1,
    }
    assert any("真实派生候选中有 2 条未通过结构校验" in item for item in payload["blockers"])
    repair_action = next(
        (
            action
            for action in payload["recommended_actions"]
            if action["label"] == "修正真实派生候选问题"
        ),
        None,
    )
    assert repair_action is not None
    assert repair_action["command"] == "EDIT configs/evaluation/real_holdout_derived_candidates.json"
    assert "缺少来源分类字段: 1" in repair_action["reason"]
    assert "target_ir 不是对象: 1" in repair_action["reason"]
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "真实派生候选无效记录: `2`" in markdown
    assert "缺少来源分类字段: 1" in markdown
    assert "target_ir 不是对象: 1" in markdown


def test_holdout_gap_report_builds_model_backed_source_collection_plan(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 50}, ensure_ascii=False), encoding="utf-8"
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text("", encoding="utf-8")
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "session_candidate_count": 50,
                    "session_unique_question_count": 12,
                    "included_candidate_count": 0,
                    "included_unique_question_count": 0,
                    "model_backed_unique_question_count": 0,
                    "skipped_non_model_backed_count": 50,
                    "skipped_duplicate_candidate_count": 38,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    empty_json = tmp_path / "empty.json"
    empty_json.write_text(json.dumps({"candidates": []}, ensure_ascii=False), encoding="utf-8")
    empty_dataset = tmp_path / "empty_dataset.json"
    empty_dataset.write_text("[]", encoding="utf-8")
    output = tmp_path / "holdout-gap-report.json"

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=empty_json,
        demo_reviewed_path=empty_json,
        real_dataset_path=empty_dataset,
        demo_dataset_path=empty_dataset,
        session_export_database_url="sqlite:///runtime/runtime-feedback-smoke-clean-system.db",
        output_path=output,
    )

    assert payload["real_source_collection_plan"] == {
        "target_model_backed_unique_question_count": 40,
        "current_model_backed_unique_question_count": 0,
        "remaining_model_backed_unique_question_count": 40,
        "current_session_unique_question_count": 12,
        "skipped_non_model_backed_count": 50,
        "skipped_duplicate_candidate_count": 38,
        "session_only_smoke_target_record_count": 10,
        "session_only_smoke_unique_question_upper_bound": 10,
        "remaining_after_session_only_smoke_best_case_gap": 30,
        "requires_additional_question_collection_after_smoke": True,
        "requires_model_backed_session_exports": True,
        "candidate_refresh_can_clear_gap": False,
    }
    source_collection_action = next(
        (
            action
            for action in payload["recommended_actions"]
            if action["label"] == "采集模型驱动查询会话并刷新导出"
        ),
        None,
    )
    assert source_collection_action is not None
    assert "tools/dev/run_runtime_feedback_smoke.py" in source_collection_action["command"]
    assert "--require-model-backed" in source_collection_action["command"]
    assert "--session-only" in source_collection_action["command"]
    assert "--refresh-assets" in source_collection_action["command"]
    assert (
        "--system-database-url sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
        in source_collection_action["command"]
    )
    assert "不是完整 40 条唯一问题的替代" in source_collection_action["reason"]
    assert "查询会话接口" in source_collection_action["reason"]
    assert "会话理解导出" in source_collection_action["reason"]
    assert "仅采集会话的探测" in source_collection_action["reason"]
    export_action = next(
        (
            action
            for action in payload["recommended_actions"]
            if action["label"] == "导出已有查询会话源"
        ),
        None,
    )
    assert export_action is not None
    assert "evaluation.training.session_training_export" in export_action["command"]
    assert (
        "--system-database-url sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
        in export_action["command"]
    )
    assert "--provider local" not in export_action["command"]
    assert "不会创建新的查询会话" in export_action["reason"]
    assert "只计入模型驱动样本" in export_action["reason"]
    assert "远程 API 路由来源" in export_action["reason"]
    derived_candidate_action = next(
        (
            action
            for action in payload["recommended_actions"]
            if action["label"] == "补录真实派生候选问题"
        ),
        None,
    )
    assert derived_candidate_action is not None
    assert (
        derived_candidate_action["command"]
        == "EDIT configs/evaluation/real_holdout_derived_candidates.json"
    )
    assert "至少补充 30 条不重复问题" in derived_candidate_action["reason"]
    assert "已完成真实查询会话" in derived_candidate_action["reason"]
    assert "显式改写" in derived_candidate_action["reason"]
    assert "澄清回填" in derived_candidate_action["reason"]
    assert "metadata.derived_from_session_id" in derived_candidate_action["reason"]
    assert "metadata.derivation_kind" in derived_candidate_action["reason"]
    assert "metadata.provider" in derived_candidate_action["reason"]
    assert "metadata.model_backed" in derived_candidate_action["reason"]
    assert "模型驱动或真实派生来源" in derived_candidate_action["reason"]
    assert "禁止复制合成、回归或 Demo 样本" in derived_candidate_action["reason"]
    assert "synthetic/regression/demo" not in derived_candidate_action["reason"]
    candidate_refresh_action = next(
        (
            action
            for action in payload["recommended_actions"]
            if action["label"] == "刷新真实留出集候选池"
        ),
        None,
    )
    assert candidate_refresh_action is not None
    assert "主会话导出" in candidate_refresh_action["reason"]
    assert "本地会话导出" in candidate_refresh_action["reason"]
    human_action_reasons = "\n".join(
        action["reason"] for action in payload["recommended_actions"]
    )
    for raw_fragment in (
        "query-session route",
        "session_nl_ir",
        "session-only smoke",
        "trace provider=local",
        "sessions-local",
        "主 session",
    ):
        assert raw_fragment not in human_action_reasons
    candidate_refresh_index = next(
        index
        for index, action in enumerate(payload["recommended_actions"])
        if action["label"] == "刷新真实留出集候选池"
    )
    source_collection_index = payload["recommended_actions"].index(source_collection_action)
    derived_candidate_index = payload["recommended_actions"].index(derived_candidate_action)
    assert source_collection_index < candidate_refresh_index
    assert derived_candidate_index < candidate_refresh_index
    markdown = output.with_suffix(".md").read_text(encoding="utf-8")
    assert "## 真实源池采集计划" in markdown
    assert "补录真实派生候选问题" in markdown
    assert "剩余模型驱动唯一问题: `40`" in markdown
    assert "会话采集探测最多新增唯一问题: `10`" in markdown
    assert "会话采集探测后最好仍缺: `30`" in markdown
    assert "刷新候选可清除缺口: `否`" in markdown
    assert "## Real Source Collection Plan" not in markdown
    assert "Remaining model-backed unique questions" not in markdown
    assert "session-only smoke" not in markdown
    assert "query-session route" not in markdown
    assert "trace provider=local" not in markdown


def test_holdout_gap_report_counts_model_backed_approved_assets_as_source_floor(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 3}, ensure_ascii=False), encoding="utf-8"
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps(
            {"question": "最近30天哪个门店营收最高？", "trace": {"provider": "heuristic"}},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "model_backed_unique_question_count": 0,
                    "included_unique_question_count": 0,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(json.dumps({"candidates": []}, ensure_ascii=False), encoding="utf-8")
    real_dataset = tmp_path / "real_shadow_holdout.json"
    real_dataset.write_text(
        json.dumps(
            [
                {
                    "question": "最近30天哪个门店营收最高？",
                    "metadata": {"provider": "local", "category": "real_shadow_holdout"},
                },
                {
                    "question": "最近30天服装品类营收趋势怎么样？",
                    "metadata": {"provider": "api", "category": "real_shadow_holdout"},
                },
                {
                    "question": "最近30天哪个门店营收最高？",
                    "metadata": {"provider": "local", "category": "real_shadow_holdout"},
                },
                {
                    "question": "最近30天按客户等级看营收",
                    "metadata": {"provider": "heuristic", "category": "real_shadow_holdout"},
                },
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    demo_dataset = tmp_path / "demo_shadow_holdout.json"
    demo_dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=reviewed,
        demo_reviewed_path=reviewed,
        real_dataset_path=real_dataset,
        demo_dataset_path=demo_dataset,
        output_path=tmp_path / "holdout-gap-report.json",
    )

    assert payload["summary"]["real_approved_model_backed_unique_question_count"] == 2
    assert payload["summary"]["real_candidate_model_backed_unique_question_count"] == 0
    assert payload["summary"]["model_backed_unique_question_count"] == 2
    assert (
        payload["summary"]["model_backed_unique_question_source"]
        == "approved_holdout_dataset"
    )
    assert payload["summary"]["real_source_gap"] == 38
    assert payload["summary"]["real_standalone_ready_unique_question_count"] == 2
    assert payload["summary"]["real_standalone_ready_source_gap"] == 38
    assert (
        payload["real_source_collection_plan"]["current_model_backed_unique_question_count"]
        == 2
    )
    assert (
        payload["real_source_collection_plan"]["remaining_model_backed_unique_question_count"]
        == 38
    )
    markdown = (tmp_path / "holdout-gap-report.md").read_text(encoding="utf-8")
    assert "合并后模型驱动源问题: `2` / 来源: `已批准评测集`" in markdown
    assert "approved_holdout_dataset" not in markdown


def test_holdout_gap_report_blocked_flags_follow_holdout_blockers_when_counts_pass(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(
        json.dumps({"session_count": 0}, ensure_ascii=False), encoding="utf-8"
    )
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text("", encoding="utf-8")
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "model_backed_unique_question_count": 0,
                    "included_unique_question_count": 0,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(
        json.dumps({"candidates": [{} for _ in range(20)]}, ensure_ascii=False),
        encoding="utf-8",
    )
    real_dataset = tmp_path / "real_shadow_holdout.json"
    real_dataset.write_text(
        json.dumps(
            [
                {
                    "question": f"真实业务问题 {index}",
                    "metadata": {"provider": "heuristic"},
                }
                for index in range(40)
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    demo_dataset = tmp_path / "demo_shadow_holdout.json"
    demo_dataset.write_text(
        json.dumps(
            [
                {"question": "Demo 重复问题"}
                for _index in range(20)
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=reviewed,
        demo_reviewed_path=reviewed,
        real_dataset_path=real_dataset,
        demo_dataset_path=demo_dataset,
    )

    assert payload["summary"]["real_approved_count"] == 40
    assert payload["summary"]["real_placeholder_count"] == 0
    assert payload["summary"]["real_source_sufficient"] is False
    assert payload["summary"]["real_standalone_ready_source_gap"] == 40
    assert payload["summary"]["real_blocked"] is True
    assert payload["summary"]["demo_approved_count"] == 20
    assert payload["summary"]["demo_approved_duplicate_question_count"] == 19
    assert payload["summary"]["demo_blocked"] is True
    assert payload["blockers"]


def test_holdout_gap_report_prefers_real_candidate_source_summary_for_real_source_pool(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 56}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps({"question": "最近30天各门店营收情况怎么样？", "trace": {"provider": "heuristic"}}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "raw_candidate_count": 80,
                    "raw_unique_question_count": 17,
                    "model_backed_unique_question_count": 9,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(json.dumps({"candidates": []}, ensure_ascii=False, indent=2), encoding="utf-8")
    dataset = tmp_path / "dataset.json"
    dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=reviewed,
        demo_reviewed_path=reviewed,
        real_dataset_path=dataset,
        demo_dataset_path=dataset,
        output_path=tmp_path / "holdout-gap-report.json",
    )

    assert payload["summary"]["session_export_count"] == 80
    assert payload["summary"]["session_unique_question_count"] == 17
    assert payload["summary"]["real_candidate_model_backed_unique_question_count"] == 9
    assert payload["summary"]["model_backed_unique_question_count"] == 9
    assert payload["summary"]["model_backed_unique_question_source"] == "candidate_pool"
    assert payload["summary"]["real_source_gap"] == 31
    markdown = (tmp_path / "holdout-gap-report.md").read_text(encoding="utf-8")
    assert "合并后模型驱动源问题: `9` / 来源: `当前候选池`" in markdown
    assert "candidate_pool" not in markdown


def test_holdout_gap_report_surfaces_missing_real_session_export_dirs(
    tmp_path: Path,
) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 5}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text("", encoding="utf-8")
    missing_dir = tmp_path / "sessions-local"
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "session_candidate_count": 5,
                    "session_unique_question_count": 4,
                    "model_backed_unique_question_count": 4,
                    "missing_session_export_dir_count": 1,
                    "missing_session_export_dirs": [str(missing_dir)],
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(json.dumps({"candidates": []}, ensure_ascii=False, indent=2), encoding="utf-8")
    dataset = tmp_path / "dataset.json"
    dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=reviewed,
        demo_reviewed_path=reviewed,
        real_dataset_path=dataset,
        demo_dataset_path=dataset,
        session_export_database_url="sqlite:///runtime/runtime-feedback-smoke-clean-system.db",
        output_path=tmp_path / "holdout-gap-report.json",
    )

    assert payload["summary"]["missing_session_export_dir_count"] == 1
    assert payload["summary"]["missing_session_export_dirs"] == [str(missing_dir)]
    assert any(str(missing_dir) in item for item in payload["blockers"])
    assert any(
        action["label"] == "补齐真实留出集会话导出"
        and (
            "--system-database-url "
            "sqlite:///runtime/runtime-feedback-smoke-clean-system.db"
        )
        in action["command"]
        and "--provider local" not in action["command"]
        for action in payload["recommended_actions"]
    )
    markdown = (tmp_path / "holdout-gap-report.md").read_text(encoding="utf-8")
    assert "缺失会话导出目录" in markdown
    assert "Missing session export dirs" not in markdown


def test_holdout_gap_report_keeps_session_counts_separate_from_real_derived_pool(tmp_path: Path) -> None:
    session_manifest = tmp_path / "session_manifest.json"
    session_manifest.write_text(json.dumps({"session_count": 70}, ensure_ascii=False), encoding="utf-8")
    session_nl_ir = tmp_path / "session_nl_ir.jsonl"
    session_nl_ir.write_text(
        json.dumps({"question": "最近30天各门店营收情况怎么样？", "trace": {"provider": "heuristic"}}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    real_candidates = tmp_path / "real_candidates.json"
    real_candidates.write_text(
        json.dumps(
            {
                "source_summary": {
                    "session_candidate_count": 70,
                    "session_unique_question_count": 14,
                    "derived_candidate_count": 4,
                    "derived_unique_question_count": 4,
                    "derived_model_backed_unique_question_count": 4,
                    "model_backed_unique_question_count": 4,
                },
                "candidates": [],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    reviewed = tmp_path / "reviewed.json"
    reviewed.write_text(json.dumps({"candidates": []}, ensure_ascii=False, indent=2), encoding="utf-8")
    dataset = tmp_path / "dataset.json"
    dataset.write_text("[]", encoding="utf-8")

    payload = HoldoutGapReportBuilder().build(
        session_manifest_path=session_manifest,
        session_nl_ir_path=session_nl_ir,
        real_candidates_path=real_candidates,
        real_reviewed_path=reviewed,
        demo_reviewed_path=reviewed,
        real_dataset_path=dataset,
        demo_dataset_path=dataset,
    )

    assert payload["summary"]["session_export_count"] == 70
    assert payload["summary"]["session_unique_question_count"] == 14
    assert payload["summary"]["real_derived_candidate_count"] == 4
    assert payload["summary"]["real_derived_unique_question_count"] == 4
    assert payload["summary"]["real_derived_model_backed_unique_question_count"] == 4
    assert payload["summary"]["model_backed_unique_question_count"] == 4
    assert payload["summary"]["real_source_gap"] == 36
