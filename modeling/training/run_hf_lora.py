from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
from typing import Any

from modeling.training.training_env import sanitize_no_proxy_for_httpx

DEFAULT_TRAINING_ARGS = {
    "epochs": 3,
    "micro_batch_size": 1,
    "gradient_accumulation_steps": 16,
    "learning_rate": 2.0e-4,
    "max_seq_length": 4096,
    "lora_r": 16,
    "lora_alpha": 32,
    "lora_dropout": 0.05,
}


class HFLoraRunner:
    def prepare_run_manifest(
        self,
        training_plan_path: Path,
        *,
        output_dir: Path,
        max_steps: int | None = None,
        max_seq_length: int | None = None,
        micro_batch_size: int | None = None,
        gradient_accumulation_steps: int | None = None,
        force_cpu: bool = False,
    ) -> dict[str, Any]:
        training_plan = json.loads(training_plan_path.read_text(encoding="utf-8"))
        output_dir.mkdir(parents=True, exist_ok=True)

        training_args = {
            **DEFAULT_TRAINING_ARGS,
            "max_steps": max_steps,
        }
        if max_seq_length is not None:
            training_args["max_seq_length"] = max_seq_length
        if micro_batch_size is not None:
            training_args["micro_batch_size"] = micro_batch_size
        if gradient_accumulation_steps is not None:
            training_args["gradient_accumulation_steps"] = gradient_accumulation_steps

        manifest = {
            "training_plan_path": str(training_plan_path),
            "variant": training_plan["variant"],
            "base_model": training_plan["base_model"],
            "prepared_files": training_plan["prepared_files"],
            "record_counts": training_plan["record_counts"],
            "output_dir": str(output_dir),
            "adapter_output_dir": str(output_dir / "adapter"),
            "training_args": training_args,
            "training_environment": {
                "quantization_mode": "pending_runtime_probe",
                "force_cpu": force_cpu,
            },
        }
        (output_dir / "hf_run_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        manifest["launch_assets"] = self._write_launch_assets(
            training_plan_path,
            output_dir,
            max_steps=max_steps,
            max_seq_length=max_seq_length,
            micro_batch_size=micro_batch_size,
            gradient_accumulation_steps=gradient_accumulation_steps,
            force_cpu=force_cpu,
        )
        (output_dir / "hf_run_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return manifest

    def run(
        self,
        training_plan_path: Path,
        *,
        output_dir: Path,
        max_steps: int | None = None,
        max_seq_length: int | None = None,
        micro_batch_size: int | None = None,
        gradient_accumulation_steps: int | None = None,
        force_cpu: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        manifest = self.prepare_run_manifest(
            training_plan_path,
            output_dir=output_dir,
            max_steps=max_steps,
            max_seq_length=max_seq_length,
            micro_batch_size=micro_batch_size,
            gradient_accumulation_steps=gradient_accumulation_steps,
            force_cpu=force_cpu,
        )
        if dry_run:
            return {
                "status": "dry_run_ready",
                "message": "训练运行清单已生成；安装 transformers/datasets/peft/accelerate/bitsandbytes 后可直接启动正式训练。",
                **manifest,
            }

        sanitize_no_proxy_for_httpx(os.environ)
        modules = self._import_training_stack()
        self._run_training(manifest, modules)
        return {
            "status": "finished",
            "message": "LoRA/QLoRA 训练已完成。",
            **manifest,
        }

    def _run_training(self, manifest: dict[str, Any], modules: dict[str, Any]) -> None:
        torch = modules["torch"]
        datasets = modules["datasets"]
        transformers = modules["transformers"]
        peft = modules["peft"]
        use_cuda = bool(torch.cuda.is_available()) and not bool(manifest["training_environment"].get("force_cpu"))
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

        training_args = manifest["training_args"]
        tokenizer = transformers.AutoTokenizer.from_pretrained(manifest["base_model"], use_fast=True)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token

        quantization_config = None
        if modules.get("quantized_4bit_enabled"):
            quantization_config = modules["BitsAndBytesConfig"](
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_compute_dtype=getattr(torch, "float16"),
                bnb_4bit_use_double_quant=True,
            )
        manifest["training_environment"] = {
            "cuda_available": use_cuda,
            "bitsandbytes_available": bool(modules.get("bitsandbytes_available")),
            "quantization_mode": "4bit" if quantization_config is not None else "standard",
            "force_cpu": bool(manifest["training_environment"].get("force_cpu")),
        }

        model_load_kwargs: dict[str, Any] = {"trust_remote_code": True}
        if quantization_config is not None:
            model_load_kwargs["device_map"] = "auto"
            model_load_kwargs["quantization_config"] = quantization_config
        elif use_cuda:
            model_load_kwargs["torch_dtype"] = getattr(torch, "float16")

        model = transformers.AutoModelForCausalLM.from_pretrained(manifest["base_model"], **model_load_kwargs)

        if quantization_config is not None:
            model = peft.prepare_model_for_kbit_training(model)

        lora_config = peft.LoraConfig(
            r=training_args["lora_r"],
            lora_alpha=training_args["lora_alpha"],
            lora_dropout=training_args["lora_dropout"],
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
        )
        model = peft.get_peft_model(model, lora_config)

        dataset = datasets.load_dataset(
            "json",
            data_files={
                "train": manifest["prepared_files"]["train"],
                "valid": manifest["prepared_files"]["valid"],
            },
        )

        def render_text(row: dict[str, Any]) -> dict[str, str]:
            if row.get("format") == "chat":
                messages = row.get("messages", [])
                if hasattr(tokenizer, "apply_chat_template"):
                    text = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)
                else:
                    text = "\n".join(f"{item.get('role', 'unknown')}: {item.get('content', '')}" for item in messages)
                return {"text": text}
            return {"text": str(row.get("text", ""))}

        dataset = dataset.map(render_text)

        def tokenize(batch: dict[str, list[Any]]) -> dict[str, Any]:
            tokens = tokenizer(
                batch["text"],
                truncation=True,
                max_length=training_args["max_seq_length"],
            )
            tokens["labels"] = [ids[:] for ids in tokens["input_ids"]]
            return tokens

        tokenized = dataset.map(tokenize, batched=True, remove_columns=dataset["train"].column_names)
        collator = transformers.DataCollatorForLanguageModeling(tokenizer=tokenizer, mlm=False)
        hf_training_args = transformers.TrainingArguments(
            output_dir=manifest["adapter_output_dir"],
            per_device_train_batch_size=training_args["micro_batch_size"],
            per_device_eval_batch_size=training_args["micro_batch_size"],
            gradient_accumulation_steps=training_args["gradient_accumulation_steps"],
            learning_rate=training_args["learning_rate"],
            num_train_epochs=training_args["epochs"],
            max_steps=training_args["max_steps"] if training_args["max_steps"] is not None else -1,
            eval_strategy="steps",
            eval_steps=10,
            save_steps=10,
            logging_steps=5,
            fp16=use_cuda,
            use_cpu=not use_cuda,
            report_to=[],
        )
        trainer = transformers.Trainer(
            model=model,
            args=hf_training_args,
            train_dataset=tokenized["train"],
            eval_dataset=tokenized["valid"],
            data_collator=collator,
        )
        trainer.train()
        model.save_pretrained(manifest["adapter_output_dir"])
        tokenizer.save_pretrained(manifest["adapter_output_dir"])

    def _import_training_stack(self) -> dict[str, Any]:
        try:
            import datasets  # type: ignore
            import peft  # type: ignore
            import torch  # type: ignore
            import transformers  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on optional env
            raise RuntimeError(
                "缺少训练依赖。请先安装 transformers、datasets、peft 和 accelerate。"
            ) from exc

        bitsandbytes_available = importlib.util.find_spec("bitsandbytes") is not None
        BitsAndBytesConfig = None
        if bitsandbytes_available:
            try:
                from transformers import BitsAndBytesConfig  # type: ignore
            except Exception:  # noqa: BLE001
                BitsAndBytesConfig = None

        return {
            "torch": torch,
            "datasets": datasets,
            "transformers": transformers,
            "peft": peft,
            "BitsAndBytesConfig": BitsAndBytesConfig,
            "bitsandbytes_available": bitsandbytes_available,
            "quantized_4bit_enabled": bitsandbytes_available and BitsAndBytesConfig is not None and torch.cuda.is_available(),
        }

    def _write_launch_assets(
        self,
        training_plan_path: Path,
        output_dir: Path,
        *,
        max_steps: int | None,
        max_seq_length: int | None,
        micro_batch_size: int | None,
        gradient_accumulation_steps: int | None,
        force_cpu: bool,
    ) -> dict[str, str]:
        relative_plan = training_plan_path.as_posix()
        relative_output = output_dir.as_posix()
        command = [
            "python",
            "modeling/training/run_hf_lora.py",
            f"--training-plan {relative_plan}",
            f"--output-dir {relative_output}",
        ]
        if max_steps is not None:
            command.append(f"--max-steps {max_steps}")
        if max_seq_length is not None:
            command.append(f"--max-seq-length {max_seq_length}")
        if micro_batch_size is not None:
            command.append(f"--micro-batch-size {micro_batch_size}")
        if gradient_accumulation_steps is not None:
            command.append(f"--gradient-accumulation-steps {gradient_accumulation_steps}")
        if force_cpu:
            command.append("--force-cpu")
        command_text = " ".join(command)

        ps1_path = output_dir / "launch_train.ps1"
        sh_path = output_dir / "launch_train.sh"
        env_path = output_dir / "training.env"

        ps1_path.write_text(
            "\n".join(
                [
                    "$ErrorActionPreference = 'Stop'",
                    "conda activate dlcv",
                    command_text,
                    "",
                ]
            ),
            encoding="utf-8",
        )
        sh_path.write_text(
            "\n".join(
                [
                    "#!/usr/bin/env bash",
                    "set -euo pipefail",
                    "source \"$(conda info --base)/etc/profile.d/conda.sh\"",
                    "conda activate dlcv",
                    command_text,
                    "",
                ]
            ),
            encoding="utf-8",
        )
        env_path.write_text(
            "\n".join(
                [
                    f"INSIGHTSQL_TRAINING_PLAN_PATH={relative_plan}",
                    f"INSIGHTSQL_TRAINING_OUTPUT_DIR={relative_output}",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        return {
            "powershell": str(ps1_path),
            "bash": str(sh_path),
            "env": str(env_path),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the first HuggingFace/PEFT LoRA experiment for NL->IR.")
    parser.add_argument(
        "--training-plan",
        default=str(Path(__file__).resolve().parent / "runs" / "nl_ir_chat_dry_run" / "training_plan.json"),
        help="Path to training plan JSON generated by train_nl_ir_lora.py.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parent / "runs" / "nl_ir_chat_hf_run"),
        help="Output directory for HF/PEFT run manifest and adapter.",
    )
    parser.add_argument("--max-steps", type=int, default=20)
    parser.add_argument("--max-seq-length", type=int, default=None)
    parser.add_argument("--micro-batch-size", type=int, default=None)
    parser.add_argument("--gradient-accumulation-steps", type=int, default=None)
    parser.add_argument("--force-cpu", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload = HFLoraRunner().run(
        Path(args.training_plan),
        output_dir=Path(args.output_dir),
        max_steps=args.max_steps,
        max_seq_length=args.max_seq_length,
        micro_batch_size=args.micro_batch_size,
        gradient_accumulation_steps=args.gradient_accumulation_steps,
        force_cpu=args.force_cpu,
        dry_run=args.dry_run,
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
