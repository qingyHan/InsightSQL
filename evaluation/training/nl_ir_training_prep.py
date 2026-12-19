from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from modeling.training.portable_paths import discover_portable_root, portable_path


class NLIRTrainingPreparer:
    def prepare_from_bundle_manifest(
        self,
        bundle_manifest_path: Path,
        *,
        variant: str,
        output_dir: Path,
        served_model_id: str | None = None,
        base_model_override: str | None = None,
    ) -> dict[str, Any]:
        bundle_manifest_path = bundle_manifest_path.resolve()
        manifest = json.loads(bundle_manifest_path.read_text(encoding="utf-8"))
        manifest_dir = bundle_manifest_path.parent
        repo_root = self._discover_repo_root(bundle_manifest_path)
        variants = manifest.get("variants", {})
        if variant not in variants:
            raise ValueError(
                f"未知训练变体: {variant}，可选值: {', '.join(sorted(variants.keys()))}"
            )

        split_manifest = variants[variant]["split_manifest"]
        config_path = self._resolve_path(manifest_dir, repo_root, variants[variant]["config_path"])
        output_dir.mkdir(parents=True, exist_ok=True)

        prepared_files: dict[str, str] = {}
        record_counts: dict[str, int] = {}
        for split_name, source_path_str in split_manifest["files"].items():
            source_path = self._resolve_path(manifest_dir, repo_root, source_path_str)
            rows = self._load_jsonl(source_path)
            prepared_rows = [self._prepare_record(record, variant=variant) for record in rows]
            prepared_path = output_dir / f"{split_name}.prepared.jsonl"
            prepared_path.write_text(self._to_jsonl(prepared_rows), encoding="utf-8")
            prepared_files[split_name] = portable_path(prepared_path, root=repo_root) or str(prepared_path)
            record_counts[split_name] = len(prepared_rows)

        env_snippet_path = output_dir / "insightsql_understanding.env"
        env_snippet = self._build_env_snippet(served_model_id)
        env_snippet_path.write_text(env_snippet, encoding="utf-8")

        training_plan = {
            "bundle_manifest_path": portable_path(bundle_manifest_path, root=repo_root),
            "variant": variant,
            "base_model": base_model_override
            or manifest.get("base_model", "Qwen/Qwen2.5-Coder-7B-Instruct"),
            "source_config_path": portable_path(config_path, root=repo_root),
            "prepared_files": prepared_files,
            "record_counts": record_counts,
            "served_model_id": served_model_id,
            "env_snippet_path": portable_path(env_snippet_path, root=repo_root),
            "suggested_run_command": (
                "python modeling/training/train_nl_ir_lora.py "
                f"--bundle-manifest {portable_path(bundle_manifest_path, root=repo_root)} "
                f"--variant {variant} --output-dir {portable_path(output_dir, root=repo_root)}"
            ),
        }
        (output_dir / "training_plan.json").write_text(
            json.dumps(training_plan, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return training_plan

    def _resolve_path(self, manifest_dir: Path, repo_root: Path, raw_path: str) -> Path:
        candidate = Path(raw_path)
        if candidate.is_absolute():
            return candidate
        manifest_relative = (manifest_dir / candidate).resolve()
        if manifest_relative.exists():
            return manifest_relative
        repo_relative = (repo_root / candidate).resolve()
        if repo_relative.exists():
            return repo_relative
        normalized_parts = [part for part in candidate.parts if part not in ("..", ".")]
        if normalized_parts:
            repo_root_relative = (repo_root / Path(*normalized_parts)).resolve()
            if repo_root_relative.exists():
                return repo_root_relative
        return manifest_relative

    def _discover_repo_root(self, bundle_manifest_path: Path) -> Path:
        portable_root = discover_portable_root(bundle_manifest_path)
        if portable_root is not None:
            return portable_root
        for parent in bundle_manifest_path.parents:
            if (parent / "apps" / "api").exists() and (parent / "modeling").exists():
                return parent
            if (parent / "backend").exists() and (parent / "modeling").exists():
                return parent
        return bundle_manifest_path.parent

    def _prepare_record(self, record: dict[str, Any], *, variant: str) -> dict[str, Any]:
        if variant == "chat":
            messages = record.get("messages", [])
            return {
                "id": record.get("id"),
                "format": "chat",
                "messages": messages,
            }
        if variant == "instruction":
            instruction = str(record.get("instruction", ""))
            input_text = str(record.get("input", ""))
            output_text = self._stringify(record.get("output"))
            return {
                "id": record.get("id"),
                "format": "instruction",
                "text": (
                    f"### Instruction\n{instruction}\n\n"
                    f"### Input\n{input_text}\n\n"
                    f"### Response\n{output_text}"
                ),
            }

        question = str(record.get("question", ""))
        target_ir = self._stringify(record.get("target_ir"))
        return {
            "id": record.get("id"),
            "format": "json",
            "text": (f"### Question\n{question}\n\n### IR JSON\n{target_ir}"),
        }

    def _build_env_snippet(self, served_model_id: str | None) -> str:
        lines = [
            "# 训练后的本地模型接回 InsightSQL 主链示例",
            "# 如果你已经把微调后的模型通过 LM Studio / vLLM 暴露为新模型 id，",
            "# 可以把下面这一项写回 .env / apps/api/.env。",
        ]
        if served_model_id:
            lines.append(f"INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL={served_model_id}")
        else:
            lines.append("INSIGHTSQL_LOCAL_LLM_UNDERSTANDING_MODEL=<你的微调后模型id>")
        return "\n".join(lines) + "\n"

    def _load_jsonl(self, path: Path) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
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

    def _stringify(self, value: Any) -> str:
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)
