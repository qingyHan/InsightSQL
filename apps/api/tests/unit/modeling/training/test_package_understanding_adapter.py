"""理解模型 adapter 交接包测试。

覆盖训练计划、HF manifest、served model id 和运行环境配置文件的交接契约。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
import sys  # noqa: E402  needs ROOT path setup above

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modeling.training.package_understanding_adapter import (  # noqa: E402
    UnderstandingAdapterPackager,
)


def test_package_understanding_adapter_creates_handoff_bundle(tmp_path: Path) -> None:
    training_plan_path = tmp_path / "training_plan.json"
    hf_manifest_path = tmp_path / "hf_run_manifest.json"
    training_plan_path.write_text(
        json.dumps(
            {
                "variant": "chat",
                "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "prepared_files": {"train": "train.jsonl", "valid": "valid.jsonl", "test": "test.jsonl"},
                "record_counts": {"train": 10, "valid": 2, "test": 2},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    hf_manifest_path.write_text(
        json.dumps(
            {
                "adapter_output_dir": str(tmp_path / "adapter"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    output_dir = tmp_path / "handoff"
    payload = UnderstandingAdapterPackager().package(
        training_plan_path=training_plan_path,
        hf_run_manifest_path=hf_manifest_path,
        served_model_id="nl-ir-qwen-7b-lora-current",
        output_dir=output_dir,
        dataset_path=Path("modeling/exports/combined/nl_ir.jsonl"),
    )

    assert payload["served_model_id"] == "nl-ir-qwen-7b-lora-current"
    assert payload["dataset_path"] == "modeling/exports/combined/nl_ir.jsonl"
    assert (output_dir / "adapter_handoff.json").exists()
    assert (output_dir / "insightsql_understanding.env").read_text(encoding="utf-8").strip() == (
        "INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL=nl-ir-qwen-7b-lora-current"
    )
    handoff = json.loads((output_dir / "adapter_handoff.json").read_text(encoding="utf-8"))
    assert "recommended_validation_commands" in handoff
    assert not [
        command
        for command in handoff["recommended_validation_commands"]
        if ".venv/bin/python" in command
    ]
    assert any(
        "uv run --project apps/api python -m evaluation.adapters.nl_ir_eval" in command
        for command in handoff["recommended_validation_commands"]
    )


def test_package_understanding_adapter_relativizes_repo_local_dataset_path(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    dataset_path = repo_root / "modeling" / "exports" / "combined" / "nl_ir.jsonl"
    dataset_path.parent.mkdir(parents=True)
    dataset_path.write_text("", encoding="utf-8")
    training_plan_path = repo_root / "modeling" / "training" / "runs" / "training_plan.json"
    hf_manifest_path = repo_root / "modeling" / "training" / "runs" / "hf_run_manifest.json"
    training_plan_path.parent.mkdir(parents=True)
    training_plan_path.write_text(
        json.dumps(
            {
                "variant": "chat",
                "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
                "prepared_files": {"train": "train.jsonl", "valid": "valid.jsonl", "test": "test.jsonl"},
                "record_counts": {"train": 10, "valid": 2, "test": 2},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    hf_manifest_path.write_text(
        json.dumps({"adapter_output_dir": "modeling/training/runs/adapter"}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    output_dir = repo_root / "modeling" / "training" / "runs" / "handoff"
    payload = UnderstandingAdapterPackager().package(
        training_plan_path=training_plan_path,
        hf_run_manifest_path=hf_manifest_path,
        served_model_id="nl-ir-qwen-7b-lora-current",
        output_dir=output_dir,
        dataset_path=dataset_path,
    )

    serialized_payload = json.dumps(payload, ensure_ascii=False)
    assert str(repo_root) not in serialized_payload
    assert payload["dataset_path"] == "modeling/exports/combined/nl_ir.jsonl"
    assert any(
        "--dataset modeling/exports/combined/nl_ir.jsonl" in command
        for command in payload["recommended_validation_commands"]
    )
