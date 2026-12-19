"""真实 holdout 清理动作建议测试。

覆盖 rewrite/exclude 建议拆分和 cleanup action 输出契约。"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from evaluation.holdout.suggest_real_holdout_context_cleanup_actions import (
    RealHoldoutContextCleanupSuggestionBuilder,
)


def test_cleanup_suggestion_builder_splits_rewrite_and_exclude(tmp_path: Path) -> None:
    queue_path = tmp_path / "real_holdout_context_cleanup_queue.csv"
    with queue_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "candidate_id",
                "question",
                "implicit_literal_focus_values_json",
                "cleanup_status",
            ],
        )
        writer.writeheader()
        writer.writerows(
            [
                {
                    "candidate_id": "real_holdout_001",
                    "question": "最近30天按客户等级看营收",
                    "implicit_literal_focus_values_json": json.dumps(["朝阳店"], ensure_ascii=False),
                    "cleanup_status": "pending",
                },
                {
                    "candidate_id": "real_holdout_002",
                    "question": "最近30天哪个门店营收最高？",
                    "implicit_literal_focus_values_json": json.dumps(["朝阳店"], ensure_ascii=False),
                    "cleanup_status": "pending",
                },
                {
                    "candidate_id": "real_holdout_003",
                    "question": "利润为什么下降了？",
                    "implicit_literal_focus_values_json": json.dumps(["朝阳店"], ensure_ascii=False),
                    "cleanup_status": "pending",
                },
            ]
        )

    manifest = RealHoldoutContextCleanupSuggestionBuilder().build(
        queue_path=queue_path,
        output_dir=tmp_path,
    )

    assert manifest["row_count"] == 3
    assert manifest["suggested_resolved_count"] == 2
    assert manifest["suggested_excluded_count"] == 1
    for key in ("output_csv_path", "output_json_path", "source_queue_path"):
        assert not Path(manifest[key]).is_absolute()
        assert "\\" not in manifest[key]

    suggestion_rows = json.loads((tmp_path / "real_holdout_context_cleanup_suggestions.json").read_text(encoding="utf-8"))[
        "rows"
    ]
    by_candidate_id = {row["candidate_id"]: row for row in suggestion_rows}
    assert by_candidate_id["real_holdout_001"]["suggested_cleanup_status"] == "resolved"
    assert by_candidate_id["real_holdout_001"]["suggested_resolved_question"] == "最近30天朝阳店按客户等级看营收"
    assert by_candidate_id["real_holdout_002"]["suggested_cleanup_status"] == "excluded"
    assert by_candidate_id["real_holdout_003"]["suggested_resolved_question"] == "朝阳店利润为什么下降了？"
