"""当前真实 holdout review pool 物化测试。

覆盖 current review pool 文件写入和历史归档字段保留。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout import materialize_real_holdout_current_review_pool as materialize_module
from evaluation.holdout.materialize_real_holdout_current_review_pool import (
    RealHoldoutCurrentReviewPoolMaterializer,
)


def test_materialize_real_holdout_current_review_pool_writes_file(tmp_path: Path) -> None:
    rebased_preview = tmp_path / "rebased.json"
    rebased_preview.write_text(
        json.dumps(
            {
                "candidates": [{"candidate_id": "real_holdout_001"}],
                "excluded_candidates": [{"candidate_id": "real_holdout_002"}],
                "historical_review_archive": [{"candidate_id": "archived_001"}],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output_path = tmp_path / "current.json"

    payload = RealHoldoutCurrentReviewPoolMaterializer().materialize(
        rebased_preview_path=rebased_preview,
        output_path=output_path,
    )

    assert payload["candidate_count"] == 1
    assert payload["excluded_candidate_count"] == 1
    assert payload["historical_review_archive_count"] == 1
    assert not Path(payload["output_path"]).is_absolute()
    assert "\\" not in payload["output_path"]
    materialized = json.loads(output_path.read_text(encoding="utf-8"))
    assert materialized["source_rebased_preview_path"] == str(rebased_preview)
    assert materialized["candidates"][0]["candidate_id"] == "real_holdout_001"


def test_materialize_real_holdout_current_review_pool_preserves_timestamp_when_unchanged(
    tmp_path: Path,
) -> None:
    rebased_preview = tmp_path / "rebased.json"
    rebased_payload = {
        "candidates": [{"candidate_id": "real_holdout_001"}],
        "excluded_candidates": [],
        "historical_review_archive": [],
    }
    rebased_preview.write_text(
        json.dumps(rebased_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    output_path = tmp_path / "current.json"
    materialized_at = "2026-06-18T15:55:35.051639+00:00"
    output_path.write_text(
        json.dumps(
            {
                **rebased_payload,
                "source_rebased_preview_path": str(rebased_preview),
                "materialized_at": materialized_at,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    RealHoldoutCurrentReviewPoolMaterializer().materialize(
        rebased_preview_path=rebased_preview,
        output_path=output_path,
    )

    materialized = json.loads(output_path.read_text(encoding="utf-8"))
    assert materialized["materialized_at"] == materialized_at


def test_materialize_real_holdout_current_review_pool_preserves_timestamp_for_repo_absolute_path(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    rebased_preview = (
        repo_root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.rebased.json"
    )
    rebased_preview.parent.mkdir(parents=True)
    rebased_payload = {
        "candidates": [{"candidate_id": "real_holdout_001"}],
        "excluded_candidates": [],
        "historical_review_archive": [],
    }
    rebased_preview.write_text(
        json.dumps(rebased_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    output_path = repo_root / "configs" / "evaluation" / "current.json"
    materialized_at = "2026-06-18T15:55:35.051639+00:00"
    output_path.write_text(
        json.dumps(
            {
                **rebased_payload,
                "source_rebased_preview_path": (
                    "configs/evaluation/real_holdout_candidates.reviewed.rebased.json"
                ),
                "materialized_at": materialized_at,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(materialize_module, "ROOT", repo_root)

    RealHoldoutCurrentReviewPoolMaterializer().materialize(
        rebased_preview_path=rebased_preview,
        output_path=output_path,
    )

    materialized = json.loads(output_path.read_text(encoding="utf-8"))
    assert materialized["source_rebased_preview_path"] == (
        "configs/evaluation/real_holdout_candidates.reviewed.rebased.json"
    )
    assert materialized["materialized_at"] == materialized_at
