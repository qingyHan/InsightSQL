from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


class DistillationCandidateBuilder:
    def build(
        self,
        dataset_path: Path,
        *,
        output_path: Path,
    ) -> dict[str, Any]:
        rows = self._load_jsonl(dataset_path)
        candidates: list[dict[str, Any]] = []
        for row in rows:
            target_ir = row.get("target_ir", {}) if isinstance(row.get("target_ir"), dict) else {}
            reasons = self._selection_reasons(row, target_ir)
            if not reasons:
                continue
            candidates.append(
                {
                    "id": row.get("id"),
                    "task": "nl_to_ir_distillation_candidate",
                    "question": row.get("question"),
                    "schema_context": row.get("schema_context", {}),
                    "semantic_context": row.get("semantic_context", {}),
                    "draft_target_ir": target_ir,
                    "selection_reasons": reasons,
                    "teacher_ir": None,
                    "review_status": "pending",
                    "metadata": row.get("metadata", {}),
                }
            )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(self._to_jsonl(candidates), encoding="utf-8")
        manifest = {
            "dataset_path": str(dataset_path),
            "output_path": str(output_path),
            "candidate_count": len(candidates),
        }
        (output_path.parent / "distillation_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return manifest

    def _selection_reasons(self, row: dict[str, Any], target_ir: dict[str, Any]) -> list[str]:
        reasons: list[str] = []
        intent_type = str(target_ir.get("intent_type") or "")
        if intent_type in {"reason", "anomaly", "comparison"}:
            reasons.append(f"高价值意图类型：{intent_type}")
        if bool(target_ir.get("requires_clarification")):
            reasons.append("存在歧义澄清需求")
        if str(target_ir.get("aggregation_mode") or "") in {"comparison", "share_of_total"}:
            reasons.append("涉及复杂聚合模式")
        if str(target_ir.get("evidence_expectation") or "") == "strict":
            reasons.append("证据约束严格，适合蒸馏高质量 IR")
        metadata = row.get("metadata", {}) if isinstance(row.get("metadata"), dict) else {}
        if str(metadata.get("complexity", "")).upper() in {"L3", "L4"}:
            reasons.append(f"高复杂度样本：{metadata['complexity']}")
        return reasons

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
        description="Build NL->IR distillation candidate set from exported training data."
    )
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir.jsonl"),
        help="Path to exported nl_ir.jsonl dataset.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "exports"
            / "distillation_candidates.jsonl"
        ),
        help="Path to write distillation candidate JSONL.",
    )
    args = parser.parse_args()

    manifest = DistillationCandidateBuilder().build(
        Path(args.dataset),
        output_path=Path(args.output),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
