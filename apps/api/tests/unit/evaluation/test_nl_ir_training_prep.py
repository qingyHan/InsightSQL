"""NL-IR 训练准备测试。

覆盖 prepared split、env snippet 和仓库相对 split 文件解析。"""

from __future__ import annotations

import json
from pathlib import Path

from evaluation.training.nl_ir_training_prep import NLIRTrainingPreparer

REPO_ROOT = Path(__file__).resolve().parents[5]


def _artifact_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or path.exists():
        return path
    return REPO_ROOT / path


def test_nl_ir_training_preparer_builds_prepared_files_and_env_snippet(tmp_path: Path) -> None:
    base_dir = tmp_path / "splits"
    base_dir.mkdir(parents=True, exist_ok=True)

    for variant in ("base", "instruction", "chat"):
        variant_dir = base_dir / variant
        variant_dir.mkdir(parents=True, exist_ok=True)
        train_path = variant_dir / "train.jsonl"
        valid_path = variant_dir / "valid.jsonl"
        test_path = variant_dir / "test.jsonl"
        if variant == "chat":
            row = {"id": "case_chat", "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}, {"role": "assistant", "content": "{}"}]}
        elif variant == "instruction":
            row = {"id": "case_inst", "instruction": "do", "input": "{\"question\":\"q\"}", "output": "{\"intent_type\":\"overview\"}"}
        else:
            row = {"id": "case_base", "question": "最近30天营收怎么样", "target_ir": {"intent_type": "overview"}}
        for path in (train_path, valid_path, test_path):
            path.write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

        manifest = {
            "files": {
                "train": str(train_path),
                "valid": str(valid_path),
                "test": str(test_path),
            }
        }
        (variant_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    bundle_manifest = {
        "base_model": "Qwen/Qwen2.5-Coder-7B-Instruct",
        "variants": {
            variant: {
                "split_manifest": json.loads((base_dir / variant / "manifest.json").read_text(encoding="utf-8")),
                "config_path": str(tmp_path / f"{variant}.yaml"),
            }
            for variant in ("base", "instruction", "chat")
        },
    }
    bundle_manifest_path = tmp_path / "bundle_manifest.json"
    bundle_manifest_path.write_text(json.dumps(bundle_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    output_dir = tmp_path / "prepared"
    plan = NLIRTrainingPreparer().prepare_from_bundle_manifest(
        bundle_manifest_path,
        variant="chat",
        output_dir=output_dir,
        served_model_id="finetuned-nl-ir-7b",
    )

    prepared_train = _artifact_path(plan["prepared_files"]["train"])
    assert prepared_train.exists()
    prepared_row = json.loads(prepared_train.read_text(encoding="utf-8").splitlines()[0])
    assert prepared_row["format"] == "chat"
    assert prepared_row["messages"][0]["role"] == "system"
    env_snippet = _artifact_path(plan["env_snippet_path"]).read_text(encoding="utf-8")
    assert "INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL=finetuned-nl-ir-7b" in env_snippet


def test_nl_ir_training_preparer_resolves_repo_relative_split_files(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    bundle_dir = repo_root / "modeling" / "configs" / "generated" / "combined_smoke"
    split_dir = repo_root / "modeling" / "splits" / "nl_ir_bundle_combined_smoke" / "chat"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    split_dir.mkdir(parents=True, exist_ok=True)
    (repo_root / "backend").mkdir(parents=True, exist_ok=True)

    row = {
        "id": "case_chat",
        "messages": [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "u"},
            {"role": "assistant", "content": "{}"},
        ],
    }
    for filename in ("train.jsonl", "valid.jsonl", "test.jsonl"):
        (split_dir / filename).write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

    bundle_manifest = {
        "base_model": "HuggingFaceTB/SmolLM2-135M-Instruct",
        "variants": {
            "chat": {
                "split_manifest": {
                    "files": {
                        "train": "modeling/splits/nl_ir_bundle_combined_smoke/chat/train.jsonl",
                        "valid": "modeling/splits/nl_ir_bundle_combined_smoke/chat/valid.jsonl",
                        "test": "modeling/splits/nl_ir_bundle_combined_smoke/chat/test.jsonl",
                    }
                },
                "config_path": "modeling/configs/generated/combined_smoke/nl_ir_chat_lora.yaml",
            }
        },
    }
    bundle_manifest_path = bundle_dir / "bundle_manifest.json"
    bundle_manifest_path.write_text(json.dumps(bundle_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    output_dir = repo_root / "modeling" / "training" / "runs" / "combined_smoke" / "training-plan"
    plan = NLIRTrainingPreparer().prepare_from_bundle_manifest(
        bundle_manifest_path,
        variant="chat",
        output_dir=output_dir,
        served_model_id="nl-ir-smoke-model",
    )

    prepared_train = repo_root / Path(plan["prepared_files"]["train"])
    assert prepared_train.exists()
    prepared_row = json.loads(prepared_train.read_text(encoding="utf-8").splitlines()[0])
    assert prepared_row["messages"][1]["content"] == "u"


def test_nl_ir_training_preparer_resolves_repo_relative_split_files_in_apps_layout(
    tmp_path: Path,
) -> None:
    repo_root = tmp_path / "repo"
    bundle_dir = repo_root / "modeling" / "configs" / "generated" / "combined"
    split_dir = repo_root / "modeling" / "splits" / "nl_ir_bundle_combined" / "chat"
    bundle_dir.mkdir(parents=True, exist_ok=True)
    split_dir.mkdir(parents=True, exist_ok=True)
    (repo_root / "apps" / "api").mkdir(parents=True, exist_ok=True)

    row = {
        "id": "case_chat",
        "messages": [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "repo-root-relative"},
            {"role": "assistant", "content": "{}"},
        ],
    }
    for filename in ("train.jsonl", "valid.jsonl", "test.jsonl"):
        (split_dir / filename).write_text(
            json.dumps(row, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    bundle_manifest = {
        "base_model": "HuggingFaceTB/SmolLM2-135M-Instruct",
        "variants": {
            "chat": {
                "split_manifest": {
                    "files": {
                        "train": "modeling/splits/nl_ir_bundle_combined/chat/train.jsonl",
                        "valid": "modeling/splits/nl_ir_bundle_combined/chat/valid.jsonl",
                        "test": "modeling/splits/nl_ir_bundle_combined/chat/test.jsonl",
                    }
                },
                "config_path": "modeling/configs/generated/combined/nl_ir_chat_lora.yaml",
            }
        },
    }
    bundle_manifest_path = bundle_dir / "bundle_manifest.json"
    bundle_manifest_path.write_text(
        json.dumps(bundle_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    output_dir = repo_root / "modeling" / "training" / "runs" / "combined" / "training-plan"
    plan = NLIRTrainingPreparer().prepare_from_bundle_manifest(
        bundle_manifest_path,
        variant="chat",
        output_dir=output_dir,
        served_model_id="nl-ir-smoke-model",
    )

    prepared_train = repo_root / Path(plan["prepared_files"]["train"])
    assert prepared_train.exists()
    prepared_row = json.loads(prepared_train.read_text(encoding="utf-8").splitlines()[0])
    assert prepared_row["messages"][1]["content"] == "repo-root-relative"
