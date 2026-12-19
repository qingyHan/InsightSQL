"""真实 holdout review 初始化测试。

覆盖候选复制到 review 文件和初始化审核状态契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.holdout.init_real_holdout_review import RealHoldoutReviewInitializer


def test_init_real_holdout_review_copies_candidates_into_review_file(tmp_path: Path) -> None:
    candidates_path = tmp_path / "real_holdout_candidates.json"
    candidates_path.write_text(
        json.dumps(
            {
                "candidates": [
                    {"candidate_id": "real_holdout_001", "review_template": {"approved": False}},
                    {"candidate_id": "real_holdout_002", "review_template": {"approved": False}},
                ]
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    output_path = tmp_path / "real_holdout_candidates.reviewed.json"
    payload = RealHoldoutReviewInitializer().initialize(
        candidates_path=candidates_path,
        output_path=output_path,
    )

    assert payload["candidate_count"] == 2
    assert not Path(payload["output_path"]).is_absolute()
    assert "\\" not in payload["output_path"]
    written = json.loads(output_path.read_text(encoding="utf-8"))
    assert len(written["candidates"]) == 2
    assert "review_contract_path" in written
    assert not Path(written["review_contract_path"]).is_absolute()
    assert "\\" not in written["review_contract_path"]
    assert not Path(written["source_candidates_path"]).is_absolute()
    assert "\\" not in written["source_candidates_path"]
    assert written["candidates"][0]["review_status"] == "pending"
    assert written["candidates"][0]["review_template"]["semantic_checked"] is False
    assert written["candidates"][0]["review_template"]["evidence_checked"] is False
