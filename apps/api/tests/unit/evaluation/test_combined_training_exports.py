"""组合训练导出测试。

覆盖多来源训练样本合并、去重和导出 manifest 契约。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training import build_combined_training_exports as combined_module
from evaluation.training.build_combined_training_exports import CombinedTrainingExportBuilder


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + ("\n" if rows else ""), encoding="utf-8")


def test_combined_training_exports_merges_and_deduplicates(tmp_path: Path) -> None:
    base_dir = tmp_path / "base"
    enterprise_dir = tmp_path / "enterprise"
    runtime_feedback_dir = tmp_path / "runtime_feedback"
    output_dir = tmp_path / "combined"
    base_dir.mkdir()
    enterprise_dir.mkdir()
    runtime_feedback_dir.mkdir()

    for name in ["nl_ir.jsonl", "nl_ir_instruction.jsonl", "nl_ir_chat.jsonl", "ir_sql.jsonl", "error_repair.jsonl"]:
        _write_jsonl(base_dir / name, [{"id": "a1", "task": name, "question": "q1"}])
        _write_jsonl(enterprise_dir / name, [{"id": "a1", "task": name, "question": "q1"}, {"id": "b1", "task": name, "question": "q2"}])
    _write_jsonl(
        runtime_feedback_dir / "runtime_feedback_instruction_mix.jsonl",
        [
            {"task": "runtime_feedback_preference", "instruction": "fix", "input": "{\"a\":1}", "output": "{\"b\":2}"},
            {"task": "runtime_feedback_preference", "instruction": "fix", "input": "{\"a\":1}", "output": "{\"b\":2}"},
        ],
    )
    _write_jsonl(
        runtime_feedback_dir / "runtime_feedback_chat_mix.jsonl",
        [
            {"task": "runtime_feedback_revision", "messages": [{"role": "user", "content": "hi"}]},
        ],
    )

    manifest = CombinedTrainingExportBuilder().build(
        base_exports_dir=base_dir,
        enterprise_exports_dir=enterprise_dir,
        runtime_feedback_training_pack_dir=runtime_feedback_dir,
        output_dir=output_dir,
    )

    assert (output_dir / "manifest.json").exists()
    nl_ir_summary = next(item for item in manifest["files"] if item["name"] == "nl_ir.jsonl")
    instruction_summary = next(item for item in manifest["files"] if item["name"] == "nl_ir_instruction.jsonl")
    chat_summary = next(item for item in manifest["files"] if item["name"] == "nl_ir_chat.jsonl")
    assert nl_ir_summary["row_count"] == 2
    assert instruction_summary["row_count"] == 3
    assert instruction_summary["source_counts"]["runtime_feedback"] == 1
    assert chat_summary["row_count"] == 3
    assert chat_summary["source_counts"]["runtime_feedback"] == 1


def test_combined_training_exports_manifest_uses_repo_relative_project_paths(
    tmp_path: Path,
    monkeypatch,
) -> None:
    repo_root = tmp_path / "repo"
    base_dir = repo_root / "modeling" / "exports" / "base"
    enterprise_dir = repo_root / "modeling" / "exports" / "demo_enterprise"
    runtime_feedback_dir = repo_root / "modeling" / "exports" / "runtime_feedback" / "training_pack"
    output_dir = repo_root / "modeling" / "exports" / "combined"
    for directory in (base_dir, enterprise_dir, runtime_feedback_dir):
        directory.mkdir(parents=True)
    monkeypatch.setattr(combined_module, "ROOT", repo_root, raising=False)

    manifest = CombinedTrainingExportBuilder().build(
        base_exports_dir=base_dir,
        enterprise_exports_dir=enterprise_dir,
        runtime_feedback_training_pack_dir=runtime_feedback_dir,
        output_dir=output_dir,
    )

    serialized_manifest = json.dumps(manifest, ensure_ascii=False)
    assert str(repo_root) not in serialized_manifest
    assert manifest["base_exports_dir"] == "modeling/exports/base"
    assert manifest["enterprise_exports_dir"] == "modeling/exports/demo_enterprise"
    assert manifest["runtime_feedback_training_pack_dir"] == (
        "modeling/exports/runtime_feedback/training_pack"
    )
    assert manifest["output_dir"] == "modeling/exports/combined"
    assert all(
        str(item["output_path"]).startswith("modeling/exports/combined/")
        for item in manifest["files"]
    )
