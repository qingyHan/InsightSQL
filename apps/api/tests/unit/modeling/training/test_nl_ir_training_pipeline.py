"""NL 到 IR 训练流水线测试。

覆盖 dry-run 数据 split、配置生成、训练运行 manifest 和 adapter 交接产物的编排契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from modeling.training.run_nl_ir_pipeline import NLIRTrainingPipeline

REPO_ROOT = Path(__file__).resolve().parents[6]


def _artifact_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or path.exists():
        return path
    return REPO_ROOT / path


def test_nl_ir_training_pipeline_dry_run(tmp_path: Path) -> None:
    export_dir = tmp_path / "exports"
    export_dir.mkdir(parents=True)
    records = [
        {
            "id": f"case-{index}",
            "question": f"问题{index}",
            "target_ir": {
                "ir_version": "1.0",
                "intent_type": "comparison",
                "source_question": f"问题{index}",
                "business_object": "sales_orders",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "filters": [],
                "aggregation_mode": "comparison",
                "evidence_expectation": "standard",
                "clarified_slots": [],
                "assumptions": [],
                "confidence": 0.9,
            },
        }
        for index in range(10)
    ]
    (export_dir / "nl_ir.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records),
        encoding="utf-8",
    )
    (export_dir / "nl_ir_instruction.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "instruction": "输出 IR JSON",
                    "input": item["question"],
                    "output": json.dumps(item["target_ir"], ensure_ascii=False),
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )
    (export_dir / "nl_ir_chat.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "messages": [{"role": "assistant", "content": json.dumps(item["target_ir"], ensure_ascii=False)}],
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )

    pipeline = NLIRTrainingPipeline()
    payload = pipeline.run(
        export_dir=export_dir,
        split_root=tmp_path / "splits",
        config_output_dir=tmp_path / "configs",
        pipeline_output_dir=tmp_path / "runs",
        variant="chat",
        base_model="Qwen/Qwen2.5-Coder-7B-Instruct",
        served_model_id="nl-ir-test-model",
        backend="heuristic",
        dry_run=True,
        max_steps=5,
        eval_limit=5,
        skip_eval=True,
    )

    assert payload["hf_status"] == "dry_run_ready"
    assert _artifact_path(payload["training_plan_path"]).exists()
    assert _artifact_path(payload["hf_run_manifest_path"]).exists()
    assert _artifact_path(payload["adapter_handoff_path"]).exists()
    assert (tmp_path / "runs" / "pipeline_manifest.json").exists()


def test_nl_ir_training_pipeline_writes_portable_repo_local_paths(tmp_path: Path) -> None:
    repo_root = tmp_path / "repo"
    export_dir = repo_root / "modeling" / "exports" / "combined"
    export_dir.mkdir(parents=True)
    records = [
        {
            "id": f"case-{index}",
            "question": f"问题{index}",
            "target_ir": {
                "ir_version": "1.0",
                "intent_type": "overview",
                "source_question": f"问题{index}",
                "business_object": "sales_orders",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "filters": [],
                "aggregation_mode": "single_sql",
                "evidence_expectation": "standard",
                "clarified_slots": [],
                "assumptions": [],
                "confidence": 0.9,
            },
        }
        for index in range(8)
    ]
    (export_dir / "nl_ir.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records), encoding="utf-8")
    (export_dir / "nl_ir_instruction.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "instruction": "输出 IR JSON",
                    "input": item["question"],
                    "output": json.dumps(item["target_ir"], ensure_ascii=False),
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )
    (export_dir / "nl_ir_chat.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "messages": [{"role": "assistant", "content": json.dumps(item["target_ir"], ensure_ascii=False)}],
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )

    pipeline_output_dir = repo_root / "modeling" / "training" / "runs" / "portable"
    payload = NLIRTrainingPipeline().run(
        export_dir=export_dir,
        split_root=repo_root / "modeling" / "splits" / "nl_ir_bundle",
        config_output_dir=repo_root / "modeling" / "configs" / "generated" / "combined",
        pipeline_output_dir=pipeline_output_dir,
        variant="chat",
        base_model="Qwen/Qwen2.5-Coder-7B-Instruct",
        served_model_id="nl-ir-test-model",
        backend="heuristic",
        dry_run=True,
        max_steps=5,
        eval_limit=5,
        skip_eval=True,
    )

    manifest = json.loads((pipeline_output_dir / "pipeline_manifest.json").read_text(encoding="utf-8"))
    training_plan = json.loads((pipeline_output_dir / "training-plan" / "training_plan.json").read_text(encoding="utf-8"))
    handoff = json.loads((pipeline_output_dir / "adapter-handoff" / "adapter_handoff.json").read_text(encoding="utf-8"))
    serialized_artifacts = "\n".join(
        [
            json.dumps(payload, ensure_ascii=False),
            json.dumps(manifest, ensure_ascii=False),
            json.dumps(training_plan, ensure_ascii=False),
            json.dumps(handoff, ensure_ascii=False),
        ]
    )

    assert str(repo_root) not in serialized_artifacts
    assert payload["bundle_manifest_path"] == "modeling/configs/generated/combined/bundle_manifest.json"
    assert training_plan["source_config_path"] == "modeling/configs/generated/combined/nl_ir_chat_lora.yaml"
    assert handoff["dataset_path"] == "modeling/exports/combined/nl_ir.jsonl"
    assert "--dataset modeling/exports/combined/nl_ir.jsonl" in handoff["recommended_validation_commands"][-1]


def test_nl_ir_training_pipeline_accepts_existing_bundle_manifest(tmp_path: Path) -> None:
    export_dir = tmp_path / "exports"
    export_dir.mkdir(parents=True)
    records = [
        {
            "id": f"case-{index}",
            "question": f"问题{index}",
            "target_ir": {
                "ir_version": "1.0",
                "intent_type": "overview",
                "source_question": f"问题{index}",
                "business_object": "sales_orders",
                "metrics": ["营收"],
                "dimensions": ["门店"],
                "filters": [],
                "aggregation_mode": "single_sql",
                "evidence_expectation": "standard",
                "clarified_slots": [],
                "assumptions": [],
                "confidence": 0.9,
            },
        }
        for index in range(8)
    ]
    (export_dir / "nl_ir.jsonl").write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records), encoding="utf-8")
    (export_dir / "nl_ir_instruction.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "instruction": "输出 IR JSON",
                    "input": item["question"],
                    "output": json.dumps(item["target_ir"], ensure_ascii=False),
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )
    (export_dir / "nl_ir_chat.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "messages": [{"role": "assistant", "content": json.dumps(item["target_ir"], ensure_ascii=False)}],
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )

    pipeline = NLIRTrainingPipeline()
    initial = pipeline.run(
        export_dir=export_dir,
        split_root=tmp_path / "splits",
        config_output_dir=tmp_path / "configs",
        pipeline_output_dir=tmp_path / "runs-initial",
        variant="chat",
        base_model="Qwen/Qwen2.5-Coder-7B-Instruct",
        served_model_id="nl-ir-test-model",
        backend="heuristic",
        dry_run=True,
        max_steps=5,
        eval_limit=5,
        skip_eval=True,
    )

    reused = pipeline.run(
        export_dir=export_dir,
        split_root=tmp_path / "unused-splits",
        config_output_dir=tmp_path / "unused-configs",
        pipeline_output_dir=tmp_path / "runs-reused",
        variant="chat",
        base_model="onnx-internal-testing/tiny-random-Qwen2ForCausalLM",
        served_model_id="nl-ir-test-model-refreshed",
        backend="heuristic",
        dry_run=True,
        max_steps=5,
        eval_limit=5,
        skip_eval=True,
        bundle_manifest_path=Path(initial["bundle_manifest_path"]),
    )

    assert reused["hf_status"] == "dry_run_ready"
    assert _artifact_path(reused["training_plan_path"]).exists()
    assert _artifact_path(reused["bundle_manifest_path"]).exists()
    reused_training_plan = json.loads(
        _artifact_path(reused["training_plan_path"]).read_text(encoding="utf-8")
    )
    assert (
        reused_training_plan["base_model"]
        == "onnx-internal-testing/tiny-random-Qwen2ForCausalLM"
    )
    reused_handoff = json.loads(
        _artifact_path(reused["adapter_handoff_path"]).read_text(encoding="utf-8")
    )
    assert not Path(reused_handoff["dataset_path"]).is_absolute()
    assert reused_handoff["dataset_path"].endswith("exports/nl_ir.jsonl")


def test_nl_ir_training_pipeline_writes_failure_manifest_when_hf_training_fails(
    tmp_path: Path,
) -> None:
    export_dir = tmp_path / "exports"
    export_dir.mkdir(parents=True)
    records = [
        {
            "id": f"case-{index}",
            "question": f"问题{index}",
            "target_ir": {"intent_type": "overview"},
        }
        for index in range(8)
    ]
    (export_dir / "nl_ir.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in records),
        encoding="utf-8",
    )
    (export_dir / "nl_ir_instruction.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "instruction": "输出 IR JSON",
                    "input": item["question"],
                    "output": json.dumps(item["target_ir"], ensure_ascii=False),
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )
    (export_dir / "nl_ir_chat.jsonl").write_text(
        "".join(
            json.dumps(
                {
                    "id": item["id"],
                    "messages": [
                        {
                            "role": "assistant",
                            "content": json.dumps(item["target_ir"], ensure_ascii=False),
                        }
                    ],
                },
                ensure_ascii=False,
            )
            + "\n"
            for item in records
        ),
        encoding="utf-8",
    )

    pipeline = NLIRTrainingPipeline()

    def fail_hf_run(*_args, **_kwargs):
        raise RuntimeError("缺少训练依赖。请先安装 train-core。")

    pipeline.hf_runner.run = fail_hf_run  # type: ignore[method-assign]
    pipeline_output_dir = tmp_path / "runs"

    try:
        pipeline.run(
            export_dir=export_dir,
            split_root=tmp_path / "splits",
            config_output_dir=tmp_path / "configs",
            pipeline_output_dir=pipeline_output_dir,
            variant="chat",
            base_model="Qwen/Qwen2.5-Coder-7B-Instruct",
            served_model_id="nl-ir-test-model",
            backend="heuristic",
            dry_run=False,
            max_steps=5,
            eval_limit=5,
            skip_eval=True,
        )
    except RuntimeError as exc:
        assert "train-core" in str(exc)
    else:
        raise AssertionError("pipeline.run should re-raise HF training failures")

    pipeline_manifest_path = pipeline_output_dir / "pipeline_manifest.json"
    assert pipeline_manifest_path.exists()
    manifest = json.loads(pipeline_manifest_path.read_text(encoding="utf-8"))
    assert manifest["hf_status"] == "failed"
    assert manifest["failure"]["stage"] == "hf_training"
    assert manifest["failure"]["error_type"] == "RuntimeError"
    assert "train-core" in manifest["failure"]["message"]
    assert _artifact_path(manifest["training_plan_path"]).exists()
