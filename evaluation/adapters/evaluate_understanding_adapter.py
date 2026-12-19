from __future__ import annotations

import argparse
import inspect
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.infrastructure.llm.provider import LLMProviderResponse
from app.utils.llm_json import extract_json_payload
from evaluation.adapters.nl_ir_eval import SUPPORTED_BACKENDS, NLIREvaluationRunner
from modeling.training.portable_paths import discover_portable_root, portable_path

ADAPTER_EVAL_BACKENDS = [*SUPPORTED_BACKENDS, "adapter_artifact"]


class ArtifactBackedProvider:
    def __init__(
        self,
        *,
        base_model: str,
        adapter_output_dir: Path,
        served_model_id: str,
        max_new_tokens: int = 512,
    ) -> None:
        self.base_model = base_model
        self.adapter_output_dir = adapter_output_dir
        self.served_model_id = served_model_id
        self.max_new_tokens = max_new_tokens
        self._runtime: dict[str, Any] | None = None

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
    ) -> LLMProviderResponse:
        runtime = self._ensure_runtime()
        tokenizer = runtime["tokenizer"]
        model = runtime["model"]
        torch = runtime["torch"]

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        prompt_token_count = 0
        completion_token_count = 0
        content = ""
        draft_prefix = self._extract_current_request_prefix(user_prompt)
        strategies = [
            {
                "mode": "json_prefill",
                "do_sample": False,
                "temperature": None,
                "top_p": None,
                "prefix": draft_prefix or '{"ir_version":"1.0",',
            },
            {
                "mode": "chat",
                "do_sample": False,
                "temperature": None,
                "top_p": None,
                "prefix": None,
            },
        ]
        for strategy in strategies:
            content, prompt_token_count, completion_token_count = self._generate_text(
                tokenizer=tokenizer,
                model=model,
                torch=torch,
                messages=messages,
                mode=strategy["mode"],
                do_sample=bool(strategy["do_sample"]),
                temperature=strategy["temperature"],
                top_p=strategy["top_p"],
                prefix=strategy["prefix"],
            )
            if self._has_usable_json_candidate(content):
                break
        return LLMProviderResponse(
            provider="local",
            model=model_id,
            content=content,
            prompt_tokens=prompt_token_count,
            completion_tokens=max(completion_token_count, 0),
            total_tokens=prompt_token_count + max(completion_token_count, 0),
            finish_reason="stop",
        )

    def _generate_text(
        self,
        *,
        tokenizer: Any,
        model: Any,
        torch: Any,
        messages: list[dict[str, str]],
        mode: str,
        do_sample: bool,
        temperature: float | None,
        top_p: float | None,
        prefix: str | None,
    ) -> tuple[str, int, int]:
        if mode == "chat" and hasattr(tokenizer, "apply_chat_template"):
            inputs = tokenizer.apply_chat_template(
                messages,
                tokenize=True,
                add_generation_prompt=True,
                return_tensors="pt",
            )
        else:
            prompt = "\n\n".join(f"{item['role']}: {item['content']}" for item in messages)
            if prefix:
                prompt = (
                    f"{prompt}\n\nassistant: 请直接续写并完成下面这个 JSON 对象，"
                    "不要解释，不要新增 schema 之外的字段：\n"
                    f"{prefix}"
                )
            inputs = tokenizer(prompt, return_tensors="pt").input_ids

        model_device = getattr(model, "device", torch.device("cpu"))
        inputs = inputs.to(model_device)
        attention_mask = torch.ones_like(inputs)
        generation_kwargs: dict[str, Any] = {
            "attention_mask": attention_mask,
            "max_new_tokens": self.max_new_tokens,
            "min_new_tokens": 48 if prefix else 0,
            "do_sample": do_sample,
            "pad_token_id": tokenizer.eos_token_id,
            "eos_token_id": tokenizer.eos_token_id,
            "repetition_penalty": 1.08,
            "no_repeat_ngram_size": 4,
        }
        if temperature is not None:
            generation_kwargs["temperature"] = temperature
        if top_p is not None:
            generation_kwargs["top_p"] = top_p
        with torch.inference_mode():
            outputs = model.generate(inputs, **generation_kwargs)
        prompt_token_count = int(inputs.shape[-1])
        completion_token_count = int(outputs.shape[-1] - inputs.shape[-1])
        generated = outputs[0][inputs.shape[-1] :]
        content = tokenizer.decode(generated, skip_special_tokens=True).strip()
        if prefix:
            content = f"{prefix}{content}".strip()
        if "{" in content and not content.lstrip().startswith("{"):
            content = content[content.find("{") :]
        if "}" in content and content.rfind("}") + 1 < len(content):
            content = content[: content.rfind("}") + 1]
        return content.strip(), prompt_token_count, completion_token_count

    def _ensure_runtime(self) -> dict[str, Any]:
        if self._runtime is not None:
            return self._runtime

        import torch  # type: ignore
        from peft import PeftModel  # type: ignore
        from transformers import (  # type: ignore
            AutoModelForCausalLM,
            AutoTokenizer,
            BitsAndBytesConfig,
        )

        tokenizer_source = (
            self.adapter_output_dir if self.adapter_output_dir.exists() else self.base_model
        )
        tokenizer = AutoTokenizer.from_pretrained(tokenizer_source, use_fast=True)
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token

        model_kwargs: dict[str, Any] = {"trust_remote_code": True}
        if torch.cuda.is_available():
            try:
                model_kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_compute_dtype=getattr(torch, "float16"),
                    bnb_4bit_use_double_quant=True,
                )
                model_kwargs["device_map"] = "auto"
            except Exception:
                model_kwargs["torch_dtype"] = getattr(torch, "float16")
        base_model = AutoModelForCausalLM.from_pretrained(self.base_model, **model_kwargs)
        if (
            self.adapter_output_dir.exists()
            and (self.adapter_output_dir / "adapter_config.json").exists()
        ):
            model = PeftModel.from_pretrained(base_model, self.adapter_output_dir)
        else:
            model = base_model
        if not torch.cuda.is_available():
            model = model.to("cpu")
        model.eval()
        self._runtime = {"torch": torch, "tokenizer": tokenizer, "model": model}
        return self._runtime

    def _extract_current_request_prefix(self, user_prompt: str) -> str | None:
        marker = "当前启发式理解草案："
        next_marker = "当前候选澄清问题："
        start = user_prompt.find(marker)
        end = user_prompt.find(next_marker)
        if start == -1 or end == -1 or end <= start:
            return None
        draft_block = user_prompt[start + len(marker) : end].strip()
        if not draft_block:
            return None
        try:
            payload = json.loads(draft_block)
        except json.JSONDecodeError:
            return None
        if not isinstance(payload, dict):
            return None
        serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        if not serialized.startswith("{") or not serialized.endswith("}"):
            return None
        return serialized[:-1]

    def _has_usable_json_candidate(self, content: str) -> bool:
        candidate = extract_json_payload(content)
        return isinstance(candidate, dict) and bool(candidate)


class UnderstandingAdapterEvaluationRunner:
    def __init__(self) -> None:
        self.runner = NLIREvaluationRunner()

    def run(
        self,
        *,
        handoff_path: Path,
        dataset_path: Path | None,
        backend: str,
        output_path: Path | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        if backend not in ADAPTER_EVAL_BACKENDS:
            raise ValueError(f"未知 backend: {backend}，可选值: {', '.join(ADAPTER_EVAL_BACKENDS)}")
        handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
        served_model_id = str(handoff.get("served_model_id", "")).strip()
        if not served_model_id:
            raise ValueError("handoff 文件缺少 served_model_id")
        resolved_dataset_path = dataset_path or Path(handoff.get("dataset_path") or "")
        if not resolved_dataset_path or not str(resolved_dataset_path):
            raise ValueError("缺少评测数据集路径")
        resolved_dataset_path = Path(resolved_dataset_path)

        if backend == "adapter_artifact":
            adapter_output_dir = Path(handoff.get("adapter_output_dir") or "")
            if not adapter_output_dir:
                raise ValueError("handoff 文件缺少 adapter_output_dir，无法执行离线 artifact 评测")
            report = self._run_with_artifact_provider(
                base_model=str(handoff.get("base_model") or ""),
                adapter_output_dir=adapter_output_dir,
                served_model_id=served_model_id,
                dataset_path=resolved_dataset_path,
                limit=limit,
            )
        else:
            with self._apply_understanding_model(served_model_id):
                report = self.runner.run(
                    resolved_dataset_path, backend=backend, output_path=None, limit=limit
                )

        portable_root = discover_portable_root(
            handoff_path,
            resolved_dataset_path,
            *( [output_path] if output_path is not None else [] ),
        )
        payload = {
            "handoff_path": portable_path(handoff_path, root=portable_root),
            "served_model_id": served_model_id,
            "base_model": handoff.get("base_model"),
            "variant": handoff.get("variant"),
            "backend": backend,
            "dataset_path": portable_path(resolved_dataset_path, root=portable_root),
            "case_count": report["case_count"],
            "summary": report["summary"],
            "cases": report["cases"],
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            output_path.with_suffix(".md").write_text(
                self.render_markdown(payload), encoding="utf-8"
            )
        return payload

    def _run_with_artifact_provider(
        self,
        *,
        base_model: str,
        adapter_output_dir: Path,
        served_model_id: str,
        dataset_path: Path,
        limit: int | None,
    ) -> dict[str, Any]:
        provider = self._build_artifact_provider(
            base_model=base_model,
            adapter_output_dir=adapter_output_dir,
            served_model_id=served_model_id,
        )
        with self._apply_artifact_provider(provider, served_model_id):
            return self.runner.run(dataset_path, backend="local", output_path=None, limit=limit)

    def _build_artifact_provider(
        self,
        *,
        base_model: str,
        adapter_output_dir: Path,
        served_model_id: str,
    ) -> ArtifactBackedProvider:
        return ArtifactBackedProvider(
            base_model=base_model,
            adapter_output_dir=adapter_output_dir,
            served_model_id=served_model_id,
        )

    def render_markdown(self, payload: dict[str, Any]) -> str:
        summary = payload.get("summary", {})
        return (
            "# Understanding Adapter Evaluation\n\n"
            f"- Handoff: `{payload['handoff_path']}`\n"
            f"- Served model: `{payload['served_model_id']}`\n"
            f"- Base model: `{payload.get('base_model', 'unknown')}`\n"
            f"- Variant: `{payload.get('variant', 'unknown')}`\n"
            f"- Backend: `{payload['backend']}`\n"
            f"- Dataset: `{payload['dataset_path']}`\n"
            f"- Exact match: `{summary.get('exact_match_rate', 0.0)}`\n"
            f"- Intent accuracy: `{summary.get('intent_accuracy', 0.0)}`\n"
            f"- Metric accuracy: `{summary.get('metric_accuracy', 0.0)}`\n"
            f"- Dimension accuracy: `{summary.get('dimension_accuracy', 0.0)}`\n"
            f"- Fallback cases: `{summary.get('fallback_case_count', 0)}`\n"
        )

    @contextmanager
    def _apply_understanding_model(self, model_id: str) -> Iterator[None]:
        service = self.runner.understanding_service
        candidate_holders = [
            getattr(service.llm_service, "settings", None),
            getattr(service.llm_service.model_router, "settings", None),
            getattr(service.llm_service.provider_service, "settings", None),
        ]
        holders = [
            holder
            for holder in candidate_holders
            if holder is not None and hasattr(holder, "local_llm_understanding_model")
        ]
        originals = [holder.local_llm_understanding_model for holder in holders]
        try:
            for holder in holders:
                holder.local_llm_understanding_model = model_id
            yield
        finally:
            for holder, original in zip(holders, originals, strict=True):
                holder.local_llm_understanding_model = original

    @contextmanager
    def _apply_artifact_provider(
        self, provider: ArtifactBackedProvider, model_id: str
    ) -> Iterator[None]:
        service = self.runner.understanding_service.llm_service
        candidate_holders = [
            getattr(service, "settings", None),
            getattr(service.model_router, "settings", None),
            getattr(service.provider_service, "settings", None),
        ]
        holders = [holder for holder in candidate_holders if holder is not None]
        original_settings = [
            {
                "llm_backend": getattr(holder, "llm_backend", None),
                "local_llm_base_url": getattr(holder, "local_llm_base_url", None),
                "local_llm_model": getattr(holder, "local_llm_model", None),
                "local_llm_understanding_model": getattr(
                    holder, "local_llm_understanding_model", None
                ),
            }
            for holder in holders
        ]
        original_generate = service.provider_service.generate

        async def _generate(decision, *, system_prompt: str, user_prompt: str):
            response = provider.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model_id=decision.model,
            )
            if inspect.isawaitable(response):
                return await response
            return response

        try:
            for holder in holders:
                if hasattr(holder, "llm_backend"):
                    holder.llm_backend = "local"
                if hasattr(holder, "local_llm_base_url"):
                    holder.local_llm_base_url = "offline://adapter-artifact"
                if hasattr(holder, "local_llm_model"):
                    holder.local_llm_model = model_id
                if hasattr(holder, "local_llm_understanding_model"):
                    holder.local_llm_understanding_model = model_id
            service.provider_service.generate = _generate
            yield
        finally:
            service.provider_service.generate = original_generate
            for holder, snapshot in zip(holders, original_settings, strict=True):
                for key, value in snapshot.items():
                    if hasattr(holder, key):
                        setattr(holder, key, value)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate a trained understanding adapter on NL->IR datasets."
    )
    parser.add_argument(
        "--handoff",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "training"
            / "runs"
            / "nl_ir_adapter_handoff"
            / "adapter_handoff.json"
        ),
        help="Path to adapter_handoff.json",
    )
    parser.add_argument(
        "--dataset",
        default=str(Path(__file__).resolve().parents[2] / "modeling" / "exports" / "nl_ir.jsonl"),
        help="Path to nl_ir.jsonl",
    )
    parser.add_argument(
        "--backend",
        default="local_api",
        choices=ADAPTER_EVAL_BACKENDS,
        help="Backend mode for evaluation.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "reports"
            / "understanding-adapter-eval-latest.json"
        ),
        help="Where to write JSON report.",
    )
    parser.add_argument("--limit", type=int, default=None, help="Optional record limit.")
    args = parser.parse_args()

    report = UnderstandingAdapterEvaluationRunner().run(
        handoff_path=Path(args.handoff),
        dataset_path=Path(args.dataset) if args.dataset else None,
        backend=args.backend,
        output_path=Path(args.output),
        limit=args.limit,
    )
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
