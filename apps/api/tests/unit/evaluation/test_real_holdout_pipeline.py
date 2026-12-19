"""真实 holdout 流水线测试。

职责边界：覆盖候选构建、去重、source 过滤、reviewed merge、上下文解析和 multi-step 推断。
不覆盖：不执行真实模型调用、远程 API 预检、完整 release scorecard 刷新或人工审核工作流。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.build_real_holdout_candidates import RealHoldoutCandidateBuilder
from evaluation.holdout.merge_real_holdout_reviewed import ReviewedRealHoldoutMerger


def test_real_holdout_candidate_builder_outputs_reviewable_candidates(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "s1",
                        "question": "最近30天朝阳店营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                            "filters": [{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
                        },
                        "trace": {"provider": "local", "model": "demo-local"},
                        "created_at": "2026-03-15T08:00:00",
                    },
                    ensure_ascii=False,
                )
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text(
        json.dumps(
            {
                "id": "s1",
                "target_sql_draft": {"steps": [{"sql": "SELECT store_name, SUM(order_amount) FROM sales_orders"}]},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_result_insight.jsonl").write_text(
        json.dumps(
            {
                "id": "s1",
                "target_insight_report": {"summary": "朝阳店营收保持稳定。"},
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    output_path = tmp_path / "real_holdout_candidates.json"
    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dir=session_dir,
        output_path=output_path,
        provider="local",
    )

    assert payload["candidate_count"] == 1
    candidate = payload["candidates"][0]
    assert candidate["metadata"]["provider"] == "local"
    assert candidate["metadata"]["model_backed"] is True
    assert candidate["metadata"]["review_priority"] == "high"
    assert candidate["metadata"]["requires_standalone_context_resolution"] is False
    assert candidate["review_template"]["question_use_redacted"] is True
    assert payload["source_summary"]["raw_unique_question_count"] == 1
    assert output_path.exists()


def test_real_holdout_candidate_builder_supports_model_backed_dedupe(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "s1",
                        "question": "最近30天朝阳店营收怎么样？",
                        "target_ir": {"filters": []},
                        "trace": {"provider": "heuristic", "model": "rule"},
                        "created_at": "2026-03-15T08:00:00",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s2",
                        "question": "最近30天朝阳店营收怎么样？",
                        "target_ir": {"filters": []},
                        "trace": {"provider": "local", "model": "demo-local"},
                        "created_at": "2026-03-16T08:00:00",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s3",
                        "question": "最近30天海淀店毛利怎么样？",
                        "target_ir": {"filters": []},
                        "trace": {"provider": "local", "model": "demo-local"},
                        "created_at": "2026-03-17T08:00:00",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dir=session_dir,
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 2
    assert payload["source_summary"]["raw_candidate_count"] == 3
    assert payload["source_summary"]["raw_unique_question_count"] == 2
    assert payload["source_summary"]["duplicate_candidate_count"] == 1
    assert payload["source_summary"]["model_backed_unique_question_count"] == 2
    assert payload["source_summary"]["skipped_non_model_backed_count"] == 1
    assert payload["source_summary"]["skipped_duplicate_candidate_count"] == 1
    assert payload["source_summary"]["context_bound_candidate_count"] == 0
    assert len(payload["duplicate_groups"]) == 2
    first_candidate = payload["candidates"][0]
    assert first_candidate["metadata"]["eligible_unique_candidate"] is True
    assert first_candidate["metadata"]["review_priority"] == "high"
    assert {candidate["source_session_id"] for candidate in payload["candidates"]} == {"s2", "s3"}


def test_real_holdout_candidate_builder_treats_heuristic_fast_path_as_non_model_backed(
    tmp_path: Path,
) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text(
        json.dumps(
            {
                "id": "s-fast-path",
                "question": "上个月各门店营收差异主要由哪些品类贡献",
                "target_ir": {
                    "intent_type": "reason",
                    "metrics": ["营收"],
                    "dimensions": ["门店", "品类"],
                    "filters": [],
                },
                "trace": {
                    "provider": "heuristic_fast_path",
                    "model": "deterministic-share-of-total",
                },
                "created_at": "2026-04-09T10:00:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dir=session_dir,
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 0
    assert payload["source_summary"]["session_model_backed_candidate_count"] == 0
    assert payload["source_summary"]["session_model_backed_unique_question_count"] == 0
    assert payload["source_summary"]["model_backed_candidate_count"] == 0
    assert payload["source_summary"]["model_backed_unique_question_count"] == 0
    assert payload["source_summary"]["skipped_non_model_backed_count"] == 1


def test_real_holdout_candidate_builder_reports_included_context_bound_unique_questions(
    tmp_path: Path,
) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    context_bound_target_ir = {
        "filters": [{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
    }
    (session_dir / "session_nl_ir.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "s1",
                        "question": "最近30天营收怎么样？",
                        "target_ir": context_bound_target_ir,
                        "trace": {"provider": "local", "model": "demo-local"},
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s2",
                        "question": "最近30天营收怎么样？",
                        "target_ir": context_bound_target_ir,
                        "trace": {"provider": "local", "model": "demo-local"},
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(session_exports_dir=session_dir)

    assert payload["source_summary"]["included_context_bound_candidate_count"] == 2
    assert payload["source_summary"]["included_context_bound_unique_question_count"] == 1


def test_real_holdout_candidate_builder_excludes_bootstrap_sources_by_default(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "id": "s1",
                        "question": "最近30天各门店营收和毛利对比如何？",
                        "target_ir": {"filters": []},
                        "trace": {"provider": "compatible_api", "model": "vendor-chat"},
                        "bootstrap_source": True,
                        "bootstrap_feedback_count": 1,
                        "created_at": "2026-04-11T09:34:32",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "id": "s2",
                        "question": "最近30天海淀店毛利怎么样？",
                        "target_ir": {"filters": []},
                        "trace": {"provider": "local", "model": "demo-local"},
                        "bootstrap_source": False,
                        "created_at": "2026-03-16T08:00:00",
                    },
                    ensure_ascii=False,
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dir=session_dir,
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 1
    assert payload["candidates"][0]["source_session_id"] == "s2"
    assert payload["source_summary"]["bootstrap_session_candidate_count"] == 1
    assert payload["source_summary"]["skipped_bootstrap_candidate_count"] == 1
    assert payload["filters"]["exclude_bootstrap_sources"] is True


def test_real_holdout_candidate_builder_marks_context_bound_candidates(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text(
        json.dumps(
            {
                "id": "s1",
                "question": "最近30天各品类营收情况怎么样？",
                "target_ir": {
                    "filters": [{"dimension_name": "门店", "operator": "=", "value": "朝阳店"}],
                },
                "trace": {"provider": "local", "model": "demo-local"},
                "created_at": "2026-03-15T08:00:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(session_exports_dir=session_dir)

    candidate = payload["candidates"][0]
    assert candidate["metadata"]["contains_literal_focus_value"] is True
    assert candidate["metadata"]["literal_focus_values"] == ["朝阳店"]
    assert candidate["metadata"]["implicit_literal_focus_values"] == ["朝阳店"]
    assert candidate["metadata"]["requires_standalone_context_resolution"] is True
    assert candidate["metadata"]["review_priority"] == "medium"
    assert payload["source_summary"]["context_bound_candidate_count"] == 1
    assert payload["source_summary"]["context_bound_unique_question_count"] == 1


def test_real_holdout_candidate_builder_supports_multiple_session_export_dirs(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    local_session_dir = tmp_path / "sessions-local"
    local_session_dir.mkdir(parents=True)

    (session_dir / "session_nl_ir.jsonl").write_text(
        json.dumps(
            {
                "id": "s1",
                "question": "最近30天朝阳店营收怎么样？",
                "target_ir": {"filters": []},
                "trace": {"provider": "heuristic", "model": "rule"},
                "created_at": "2026-03-15T08:00:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    (local_session_dir / "session_nl_ir.jsonl").write_text(
        json.dumps(
            {
                "id": "s2",
                "question": "最近30天海淀店毛利怎么样？",
                "target_ir": {"filters": []},
                "trace": {"provider": "local", "model": "demo-local"},
                "created_at": "2026-03-16T08:00:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (local_session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (local_session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dirs=[session_dir, local_session_dir],
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 1
    assert payload["session_exports_dir"] is None
    assert [Path(item).name for item in payload["session_exports_dirs"]] == [
        "sessions",
        "sessions-local",
    ]
    for path in payload["session_exports_dirs"]:
        assert not Path(path).is_absolute()
        assert "\\" not in path
    assert payload["source_summary"]["raw_candidate_count"] == 2
    assert payload["source_summary"]["model_backed_unique_question_count"] == 1
    assert payload["candidates"][0]["source_session_id"] == "s2"


def test_real_holdout_candidate_builder_reports_missing_session_export_dirs(
    tmp_path: Path,
) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    missing_session_dir = tmp_path / "sessions-local"

    (session_dir / "session_nl_ir.jsonl").write_text(
        json.dumps(
            {
                "id": "s1",
                "question": "最近30天海淀店毛利怎么样？",
                "target_ir": {"filters": []},
                "trace": {"provider": "local", "model": "demo-local"},
                "created_at": "2026-03-16T08:00:00",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dirs=[session_dir, missing_session_dir],
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 1
    assert payload["source_summary"]["missing_session_export_dir_count"] == 1
    assert Path(payload["source_summary"]["missing_session_export_dirs"][0]).name == "sessions-local"
    assert not Path(payload["source_summary"]["missing_session_export_dirs"][0]).is_absolute()
    assert "\\" not in payload["source_summary"]["missing_session_export_dirs"][0]


def test_real_holdout_candidate_builder_supports_real_derived_candidates(tmp_path: Path) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    derived_path = tmp_path / "real_holdout_derived_candidates.json"
    derived_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "question": "最近30天会员订单营收占比怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收占比"],
                            "dimensions": ["会员类型"],
                            "filters": [],
                            "requires_clarification": False,
                        },
                        "metadata": {
                            "provider": "real_derived",
                            "model": "human-curated-from-local",
                            "derived_from_session_id": "s-local-001",
                            "derived_from_question": "最近30天会员订单营收占比是多少？",
                            "derivation_kind": "explicit_rewrite",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dir=session_dir,
        derived_candidates_path=derived_path,
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 1
    assert Path(payload["derived_candidates_path"]).name == "real_holdout_derived_candidates.json"
    assert not Path(payload["derived_candidates_path"]).is_absolute()
    assert "\\" not in payload["derived_candidates_path"]
    assert payload["source_summary"]["session_candidate_count"] == 0
    assert payload["source_summary"]["derived_candidate_count"] == 1
    assert payload["source_summary"]["derived_unique_question_count"] == 1
    assert payload["source_summary"]["derived_model_backed_unique_question_count"] == 1
    assert payload["source_summary"]["model_backed_unique_question_count"] == 1
    assert payload["invalid_derived_candidates"] == []
    candidate = payload["candidates"][0]
    assert candidate["metadata"]["source"] == "real_derived_question"
    assert Path(candidate["metadata"]["source_file"]).name == "real_holdout_derived_candidates.json"
    assert not Path(candidate["metadata"]["source_file"]).is_absolute()
    assert "\\" not in candidate["metadata"]["source_file"]
    assert candidate["metadata"]["derived_from_session_id"] == "s-local-001"
    assert candidate["metadata"]["review_priority"] == "high"


def test_real_holdout_candidate_builder_rejects_unclassified_real_derived_candidates(
    tmp_path: Path,
) -> None:
    session_dir = tmp_path / "sessions"
    session_dir.mkdir(parents=True)
    (session_dir / "session_nl_ir.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_ir_sql.jsonl").write_text("", encoding="utf-8")
    (session_dir / "session_result_insight.jsonl").write_text("", encoding="utf-8")

    derived_path = tmp_path / "real_holdout_derived_candidates.json"
    derived_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "question": "最近30天会员订单营收占比怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收占比"],
                            "dimensions": ["会员类型"],
                            "filters": [],
                            "requires_clarification": False,
                        },
                        "metadata": {
                            "derived_from_session_id": "s-local-001",
                            "derived_from_question": "最近30天会员订单营收占比是多少？",
                            "derivation_kind": "explicit_rewrite",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    payload = RealHoldoutCandidateBuilder().build(
        session_exports_dir=session_dir,
        derived_candidates_path=derived_path,
        only_model_backed=True,
        dedupe_by_question=True,
    )

    assert payload["candidate_count"] == 0
    assert payload["source_summary"]["derived_candidate_count"] == 0
    assert payload["source_summary"]["invalid_derived_candidate_count"] == 1
    invalid_candidate = payload["invalid_derived_candidates"][0]
    assert Path(invalid_candidate["source_path"]).name == "real_holdout_derived_candidates.json"
    assert not Path(invalid_candidate["source_path"]).is_absolute()
    assert "\\" not in invalid_candidate["source_path"]
    assert invalid_candidate["candidate_index"] == 1
    assert invalid_candidate["reason"] == (
        "derived candidate must record metadata.provider or metadata.model_backed for source classification"
    )


def test_reviewed_real_holdout_merger_outputs_approved_dataset(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_001",
                        "source_session_id": "s1",
                        "question": "最近30天朝阳店营收怎么样？",
                        "question_redacted": "最近<NUM>天<ENTITY>营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "target_sql": ["SELECT ..."],
                        "insight_summary": "summary",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-03-15T12:00:00",
                            "label_quality": "high",
                            "question_use_redacted": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    output_manifest = tmp_path / "real_shadow_holdout_manifest.json"
    manifest = ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
        output_manifest_path=output_manifest,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert manifest["approved_count"] == 1
    assert manifest["invalid_approved_count"] == 0
    assert dataset[0]["question"] == "最近<NUM>天<ENTITY>营收怎么样？"
    assert dataset[0]["clarification_answers"] == {}
    assert dataset[0]["metadata"]["provider"] == "local"
    assert dataset[0]["review"]["semantic_checked"] is True
    assert output_manifest.exists()
    persisted_manifest = json.loads(output_manifest.read_text(encoding="utf-8"))
    for key in ("reviewed_candidates_path", "output_dataset_path"):
        assert not Path(persisted_manifest[key]).is_absolute()
        assert "\\" not in persisted_manifest[key]


def test_reviewed_real_holdout_merger_marks_single_step_sql_checked_cases_executable(
    tmp_path: Path,
) -> None:
    reviewed_path = tmp_path / "reviewed_executable.json"
    reference_sql = (
        "SELECT store_name AS 门店, SUM(order_amount) AS 营收 "
        "FROM sales_orders GROUP BY store_name"
    )
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_020",
                        "source_session_id": "s20",
                        "question": "最近30天各门店营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "target_sql": [reference_sql],
                        "insight_summary": "summary",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-03-15T12:00:00",
                            "label_quality": "high",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert dataset[0]["execute"] is True
    assert dataset[0]["reference_sql"] == reference_sql
    assert dataset[0]["reference"]["target_sql"] == [reference_sql]


def test_reviewed_real_holdout_merger_preserves_and_rebases_reference_bind_params(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setenv("INSIGHTSQL_EVAL_REFERENCE_DATE", "2026-04-13")
    reference_sql = (
        "SELECT store_name AS 门店, SUM(order_amount) AS 营收 "
        "FROM sales_orders WHERE order_date >= :start AND order_date < :end "
        "AND store_name = :store GROUP BY store_name"
    )
    reviewed_path = tmp_path / "reviewed_bound_reference.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_bound",
                        "source_session_id": "s-bound",
                        "question": "最近30天朝阳店营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "time_range": {"start": "2026-02-13", "end": "2026-03-16"},
                            "requires_clarification": False,
                        },
                        "target_sql": [reference_sql],
                        "target_sql_draft": {
                            "steps": [
                                {
                                    "step_id": "main",
                                    "sql": reference_sql,
                                    "bind_params": {
                                        "start": "2026-02-13",
                                        "end": "2026-03-16",
                                        "store": "朝阳店",
                                    },
                                }
                            ]
                        },
                        "metadata": {"provider": "api", "model": "remote"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-13T12:00:00",
                            "label_quality": "high",
                        },
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    item = json.loads(output_dataset.read_text(encoding="utf-8"))[0]
    assert item["reference_sql"] == reference_sql
    assert item["reference_bind_params"] == {
        "start": "2026-03-14",
        "end": "2026-04-14",
        "store": "朝阳店",
    }


def test_reviewed_real_holdout_merger_projects_reference_columns_for_derived_results(
    tmp_path: Path,
) -> None:
    reviewed_path = tmp_path / "reviewed_derived_result.json"
    reference_sql = (
        "SELECT store_name AS 门店, SUM(order_amount) AS 营收, "
        "SUM(gross_profit) AS 毛利 FROM sales_orders GROUP BY store_name"
    )
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_derived",
                        "source_session_id": "s-derived",
                        "question": "各门店营收和毛利对比",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收", "毛利"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "target_sql": [reference_sql],
                        "target_sql_draft": {
                            "steps": [{"step_id": "main", "sql": reference_sql}]
                        },
                        "metadata": {"provider": "api", "model": "remote"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-13T12:00:00",
                            "label_quality": "high",
                        },
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    item = json.loads(output_dataset.read_text(encoding="utf-8"))[0]
    assert item["l2_compare_reference_columns_only"] is True


def test_reviewed_real_holdout_merger_rebases_relative_time_reference_sql(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("INSIGHTSQL_REFERENCE_DATE", "2026-04-13")
    get_settings.cache_clear()
    old_reference_sql = (
        "SELECT store_name AS 门店, SUM(order_amount) AS 营收\n"
        "FROM sales_orders\n"
        "WHERE order_date >= '2026-02-13' AND order_date < '2026-03-16'\n"
        "GROUP BY store_name"
    )
    reviewed_path = tmp_path / "reviewed_rebased_time.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_021",
                        "source_session_id": "s21",
                        "question": "最近30天各门店营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "time_range": {"start": "2026-02-13", "end": "2026-03-16"},
                            "requires_clarification": False,
                        },
                        "target_sql": [old_reference_sql],
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-13T12:00:00",
                            "label_quality": "high",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    manifest = ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert manifest["time_rebased_count"] == 1
    assert dataset[0]["reference"]["target_ir"]["time_range"] == {
        "start": "2026-03-14",
        "end": "2026-04-14",
    }
    assert "2026-02-13" not in dataset[0]["reference_sql"]
    assert "2026-03-16" not in dataset[0]["reference_sql"]
    assert "2026-03-14" in dataset[0]["reference_sql"]
    assert "2026-04-14" in dataset[0]["reference_sql"]
    get_settings.cache_clear()


def test_reviewed_real_holdout_merger_uses_evaluation_reference_date_by_default(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from app.core.config import get_settings

    monkeypatch.delenv("INSIGHTSQL_EVAL_REFERENCE_DATE", raising=False)
    monkeypatch.delenv("INSIGHTSQL_REFERENCE_DATE", raising=False)
    get_settings.cache_clear()
    reviewed_path = tmp_path / "reviewed_default_reference_date.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_022",
                        "source_session_id": "s22",
                        "question": "最近30天各门店营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "time_range": {"start": "2026-02-13", "end": "2026-03-16"},
                            "requires_clarification": False,
                        },
                        "target_sql": [
                            "SELECT store_name FROM sales_orders "
                            "WHERE order_date >= '2026-02-13' "
                            "AND order_date < '2026-03-16'"
                        ],
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-13T12:00:00",
                            "label_quality": "high",
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert dataset[0]["reference"]["target_ir"]["time_range"] == {
        "start": "2026-03-14",
        "end": "2026-04-14",
    }
    assert "2026-03-14" in dataset[0]["reference_sql"]
    assert "2026-04-14" in dataset[0]["reference_sql"]
    get_settings.cache_clear()


def test_reviewed_real_holdout_merger_prefers_resolved_question_and_clarification_answers(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed_with_resolution.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_010",
                        "source_session_id": "s10",
                        "question": "最近30天朝阳店营收怎么样？",
                        "question_redacted": "最近<NUM>天<ENTITY>营收怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "target_sql": ["SELECT ..."],
                        "insight_summary": "summary",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "question_resolution": {
                            "resolution_status": "resolved",
                            "resolved_question": "最近30天朝阳店营收怎么样？",
                            "clarification_answers": {"time_range": "最近30天", "entity": "朝阳店"},
                        },
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-03-15T12:00:00",
                            "label_quality": "high",
                            "question_use_redacted": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "resolved_holdout.json"
    manifest = ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert manifest["approved_count"] == 1
    assert dataset[0]["question"] == "最近30天朝阳店营收怎么样？"
    assert dataset[0]["clarification_answers"] == {"time_range": "最近30天", "entity": "朝阳店"}
    assert dataset[0]["review"]["resolved_question_used"] is True
    assert dataset[0]["review"]["clarification_resolution_used"] is True


def test_reviewed_real_holdout_merger_prefers_standalone_context_resolution_question(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed_with_standalone_resolution.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_072",
                        "source_session_id": "s72",
                        "question": "最近30天各品类营收情况怎么样？",
                        "question_redacted": "最近<NUM>天各品类营收情况怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["营收"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "standalone_context_resolution": {
                            "status": "resolved",
                            "resolved_question": "最近30天朝阳店各品类营收情况怎么样？",
                        },
                        "question_resolution": {
                            "resolution_status": "resolved",
                            "resolved_question": "最近30天各品类营收情况怎么样？",
                            "clarification_answers": {},
                        },
                        "target_sql": ["SELECT ..."],
                        "insight_summary": "summary",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-11T12:00:00",
                            "label_quality": "high",
                            "question_use_redacted": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "standalone_resolved_holdout.json"
    ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert dataset[0]["question"] == "最近30天朝阳店各品类营收情况怎么样？"
    assert dataset[0]["review"]["resolved_question_used"] is True
    assert dataset[0]["review"]["standalone_context_resolution_used"] is True


def test_reviewed_real_holdout_merger_infers_multi_step_strategy_from_reference_steps(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed_multi_step.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_073",
                        "source_session_id": "s73",
                        "question": "2026-02-01到2026-03-01朝阳店利润为什么下降了？",
                        "question_redacted": "2026-02-01到2026-03-01<ENTITY>利润为什么下降了？",
                        "target_ir": {
                            "intent_type": "reason",
                            "metrics": ["毛利"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "target_sql_draft": {
                            "steps": [
                                {"step_id": "main", "sql": "SELECT ..."},
                                {"step_id": "drilldown_1", "sql": "SELECT ..."},
                            ]
                        },
                        "target_sql": ["SELECT ...", "SELECT ..."],
                        "insight_summary": "summary",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": True,
                            "evidence_checked": True,
                            "notes": "ok",
                            "reviewer": "tester",
                            "reviewed_at": "2026-04-11T12:00:00",
                            "label_quality": "high",
                            "question_use_redacted": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "multi_step_holdout.json"
    ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert dataset[0]["expected"]["strategy"] == "multi_step"


def test_reviewed_real_holdout_merger_rejects_incomplete_approved_candidates(tmp_path: Path) -> None:
    reviewed_path = tmp_path / "reviewed.json"
    reviewed_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {
                        "candidate_id": "real_holdout_002",
                        "source_session_id": "s2",
                        "question": "最近30天南山店毛利怎么样？",
                        "question_redacted": "最近<NUM>天<ENTITY>毛利怎么样？",
                        "target_ir": {
                            "intent_type": "overview",
                            "metrics": ["毛利"],
                            "dimensions": ["门店"],
                            "requires_clarification": False,
                        },
                        "target_sql": ["SELECT ..."],
                        "insight_summary": "summary",
                        "metadata": {"provider": "local", "model": "demo-local"},
                        "review_template": {
                            "approved": True,
                            "privacy_checked": True,
                            "sql_checked": True,
                            "semantic_checked": False,
                            "evidence_checked": True,
                            "reviewer": "",
                            "reviewed_at": "",
                            "question_use_redacted": True,
                        },
                    }
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dataset = tmp_path / "real_shadow_holdout.json"
    manifest = ReviewedRealHoldoutMerger().merge(
        reviewed_candidates_path=reviewed_path,
        output_dataset_path=output_dataset,
    )

    dataset = json.loads(output_dataset.read_text(encoding="utf-8"))
    assert manifest["approved_count"] == 0
    assert manifest["invalid_approved_count"] == 1
    assert manifest["pending_count"] == 1
    assert dataset == []
