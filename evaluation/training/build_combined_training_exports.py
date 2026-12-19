from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

FILE_NAMES = [
    "nl_ir.jsonl",
    "nl_ir_instruction.jsonl",
    "nl_ir_chat.jsonl",
    "ir_sql.jsonl",
    "error_repair.jsonl",
]
ROOT = Path(__file__).resolve().parents[2]


def _stable_artifact_path(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        payload = json.loads(line)
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _dedup_key(record: dict[str, Any]) -> str:
    return json.dumps(
        {
            "task": record.get("task"),
            "question": record.get("question"),
            "instruction": record.get("instruction"),
            "input": record.get("input"),
            "target_ir": record.get("target_ir"),
            "output": record.get("output"),
            "messages": record.get("messages"),
        },
        ensure_ascii=False,
        sort_keys=True,
    )


class CombinedTrainingExportBuilder:
    def build(
        self,
        *,
        base_exports_dir: Path,
        enterprise_exports_dir: Path,
        runtime_feedback_training_pack_dir: Path | None,
        output_dir: Path,
    ) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        file_summaries: list[dict[str, Any]] = []

        for name in FILE_NAMES:
            merged = []
            seen: set[str] = set()
            source_counts: dict[str, int] = {}
            sources: list[tuple[str, Path]] = [
                ("base", base_exports_dir),
                ("demo_enterprise", enterprise_exports_dir),
            ]
            if runtime_feedback_training_pack_dir is not None:
                runtime_feedback_file_name = {
                    "nl_ir_instruction.jsonl": "runtime_feedback_instruction_mix.jsonl",
                    "nl_ir_chat.jsonl": "runtime_feedback_chat_mix.jsonl",
                }.get(name)
                if runtime_feedback_file_name:
                    sources.append(("runtime_feedback", runtime_feedback_training_pack_dir))

            for source_name, source_dir in sources:
                actual_name = (
                    "runtime_feedback_instruction_mix.jsonl"
                    if source_name == "runtime_feedback" and name == "nl_ir_instruction.jsonl"
                    else "runtime_feedback_chat_mix.jsonl"
                    if source_name == "runtime_feedback" and name == "nl_ir_chat.jsonl"
                    else name
                )
                for row in _read_jsonl(source_dir / actual_name):
                    key = _dedup_key(row)
                    if key in seen:
                        continue
                    seen.add(key)
                    merged.append(row)
                    source_counts[source_name] = source_counts.get(source_name, 0) + 1
            output_path = output_dir / name
            output_path.write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in merged)
                + ("\n" if merged else ""),
                encoding="utf-8",
            )
            file_summaries.append(
                {
                    "name": name,
                    "row_count": len(merged),
                    "source_counts": source_counts,
                    "output_path": _stable_artifact_path(output_path),
                }
            )

        manifest = {
            "base_exports_dir": _stable_artifact_path(base_exports_dir),
            "enterprise_exports_dir": _stable_artifact_path(enterprise_exports_dir),
            "runtime_feedback_training_pack_dir": _stable_artifact_path(
                runtime_feedback_training_pack_dir
            ),
            "output_dir": _stable_artifact_path(output_dir),
            "files": file_summaries,
        }
        (output_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge SME exports and demo_enterprise exports into a combined training bundle."
    )
    parser.add_argument(
        "--base-exports-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports"),
    )
    parser.add_argument(
        "--enterprise-exports-dir",
        default=str(
            Path(__file__).resolve().parents[2] / "modeling" / "exports" / "demo_enterprise"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "combined"),
    )
    parser.add_argument(
        "--runtime-feedback-training-pack-dir",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "exports"
            / "runtime_feedback"
            / "training_pack"
        ),
    )
    args = parser.parse_args()

    manifest = CombinedTrainingExportBuilder().build(
        base_exports_dir=Path(args.base_exports_dir),
        enterprise_exports_dir=Path(args.enterprise_exports_dir),
        runtime_feedback_training_pack_dir=Path(args.runtime_feedback_training_pack_dir),
        output_dir=Path(args.output_dir),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
