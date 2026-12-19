from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


class DistilledSampleMerger:
    def merge(
        self,
        base_dataset_path: Path,
        reviewed_dataset_path: Path,
        *,
        output_path: Path,
    ) -> dict[str, Any]:
        base_rows = self._load_jsonl(base_dataset_path)
        reviewed_rows = self._load_jsonl(reviewed_dataset_path)
        reviewed_map = {
            str(row.get("id")): row
            for row in reviewed_rows
            if isinstance(row.get("teacher_ir"), dict)
            and row.get("review_status") in {"approved", "teacher_completed"}
        }

        merged_rows: list[dict[str, Any]] = []
        updated_count = 0
        for row in base_rows:
            merged = dict(row)
            reviewed = reviewed_map.get(str(row.get("id")))
            if reviewed:
                merged["target_ir"] = reviewed["teacher_ir"]
                merged["label_source"] = "teacher_distilled_review"
                merged["distillation_trace"] = {
                    "review_status": reviewed.get("review_status"),
                    "selection_reasons": reviewed.get("selection_reasons", []),
                }
                updated_count += 1
            merged_rows.append(merged)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self._to_jsonl(merged_rows), encoding="utf-8")
        manifest = {
            "base_dataset_path": str(base_dataset_path),
            "reviewed_dataset_path": str(reviewed_dataset_path),
            "output_path": str(output_path),
            "base_count": len(base_rows),
            "reviewed_count": len(reviewed_rows),
            "updated_count": updated_count,
        }
        (output_path.parent / "distilled_merge_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return manifest

    def _load_jsonl(self, dataset_path: Path) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for line in dataset_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            payload = json.loads(line)
            if isinstance(payload, dict):
                rows.append(payload)
        return rows

    def _to_jsonl(self, rows: list[dict[str, Any]]) -> str:
        return "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + (
            "\n" if rows else ""
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge reviewed distillation samples back into nl_ir training data."
    )
    parser.add_argument(
        "--base-dataset",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir.jsonl"),
        help="Original nl_ir.jsonl dataset.",
    )
    parser.add_argument(
        "--reviewed-dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "exports"
            / "distillation_candidates.reviewed.jsonl"
        ),
        help="Reviewed candidate dataset with teacher_ir filled in.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir_distilled.jsonl"
        ),
        help="Output merged dataset path.",
    )
    args = parser.parse_args()

    manifest = DistilledSampleMerger().merge(
        Path(args.base_dataset),
        Path(args.reviewed_dataset),
        output_path=Path(args.output),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
