from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

from evaluation.datasets.dataset_format import load_evaluation_cases

ROOT = Path(__file__).resolve().parents[2]


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class ReviewedDemoEnterpriseHoldoutMerger:
    def merge(
        self,
        *,
        reviewed_candidates_path: Path,
        output_dataset_path: Path,
        output_manifest_path: Path | None = None,
    ) -> dict[str, Any]:
        payload = json.loads(reviewed_candidates_path.read_text(encoding="utf-8"))
        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        approved_cases: list[dict[str, Any]] = []
        pending_count = 0
        rejected_count = 0
        invalid_approved_count = 0
        source_case_cache: dict[Path, dict[str, dict[str, Any]]] = {}

        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            template = (
                candidate.get("review_template", {})
                if isinstance(candidate.get("review_template"), dict)
                else {}
            )
            if not template.get("approved"):
                if candidate.get("review_status") == "rejected":
                    rejected_count += 1
                else:
                    pending_count += 1
                continue
            if not (bool(template.get("question_ok")) and bool(template.get("expected_ir_ok"))):
                invalid_approved_count += 1
                pending_count += 1
                continue
            if (
                not str(template.get("reviewer", "")).strip()
                or not str(template.get("reviewed_at", "")).strip()
            ):
                invalid_approved_count += 1
                pending_count += 1
                continue
            expected_ir_stub = (
                candidate.get("expected_ir_stub", {})
                if isinstance(candidate.get("expected_ir_stub"), dict)
                else {}
            )
            metadata = (
                candidate.get("metadata", {}) if isinstance(candidate.get("metadata"), dict) else {}
            )
            reference_sql = self._reference_sql(
                candidate,
                reviewed_candidates_path=reviewed_candidates_path,
                source_case_cache=source_case_cache,
            )
            approved_case = {
                "id": candidate.get("candidate_id"),
                "question": candidate.get("question"),
                "execute": reference_sql is not None,
                "expected": {
                    "intent_type": expected_ir_stub.get("intent_type"),
                    "metrics": expected_ir_stub.get("metrics", []),
                    "dimensions": expected_ir_stub.get("dimensions", []),
                    "requires_clarification": False,
                    "strategy": expected_ir_stub.get("strategy"),
                },
                "metadata": {
                    "category": "demo_enterprise_holdout",
                    "complexity": metadata.get("complexity", "L2"),
                    "source_layer": metadata.get("source_layer", "analytics"),
                    "source_case_id": candidate.get("source_case_id"),
                },
                "review": {
                    "notes": template.get("notes", ""),
                    "question_ok": bool(template.get("question_ok")),
                    "expected_ir_ok": bool(template.get("expected_ir_ok")),
                    "sql_needed": bool(template.get("sql_needed")),
                },
            }
            if reference_sql is not None:
                approved_case["reference_sql"] = reference_sql
                reference_step_id = self._reference_step_id(
                    candidate,
                    reviewed_candidates_path=reviewed_candidates_path,
                    source_case_cache=source_case_cache,
                )
                if reference_step_id is not None:
                    approved_case["reference_step_id"] = reference_step_id
            approved_case.update(
                self._result_compare_options(
                    candidate,
                    reviewed_candidates_path=reviewed_candidates_path,
                    source_case_cache=source_case_cache,
                )
            )
            approved_cases.append(approved_case)

        manifest = {
            "reviewed_candidates_path": _portable_path(reviewed_candidates_path),
            "approved_count": len(approved_cases),
            "pending_count": pending_count,
            "rejected_count": rejected_count,
            "invalid_approved_count": invalid_approved_count,
            "output_dataset_path": _portable_path(output_dataset_path),
        }
        output_payload: list[dict[str, Any]] | dict[str, Any] = approved_cases
        environment = self._source_environment(
            candidates,
            reviewed_candidates_path=reviewed_candidates_path,
            source_case_cache=source_case_cache,
        )
        if environment is not None:
            output_payload = {"environment": environment, "cases": approved_cases}
        output_dataset_path.parent.mkdir(parents=True, exist_ok=True)
        output_dataset_path.write_text(
            json.dumps(output_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if output_manifest_path is not None:
            output_manifest_path.parent.mkdir(parents=True, exist_ok=True)
            output_manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return manifest

    def _source_environment(
        self,
        candidates: list[Any],
        *,
        reviewed_candidates_path: Path,
        source_case_cache: dict[Path, dict[str, dict[str, Any]]],
    ) -> dict[str, Any] | None:
        for candidate in candidates:
            if not isinstance(candidate, dict):
                continue
            source_dataset = str(candidate.get("source_dataset") or "").strip()
            if not source_dataset:
                continue
            source_dataset_path = self._resolve_source_dataset_path(
                source_dataset,
                reviewed_candidates_path=reviewed_candidates_path,
            )
            if source_dataset_path is None:
                continue
            if source_dataset_path not in source_case_cache:
                source_meta, source_cases = load_evaluation_cases(source_dataset_path)
                source_case_cache[source_dataset_path] = {
                    str(item.get("id") or ""): item
                    for item in source_cases
                    if isinstance(item, dict)
                }
            else:
                source_meta, _source_cases = load_evaluation_cases(source_dataset_path)
            environment = source_meta.get("environment")
            if isinstance(environment, dict):
                return environment
        return None

    def _reference_sql(
        self,
        candidate: dict[str, Any],
        *,
        reviewed_candidates_path: Path,
        source_case_cache: dict[Path, dict[str, dict[str, Any]]],
    ) -> str | None:
        direct_reference_sql = str(candidate.get("reference_sql") or "").strip()
        if direct_reference_sql:
            return direct_reference_sql
        source_case = self._source_case(
            candidate,
            reviewed_candidates_path=reviewed_candidates_path,
            source_case_cache=source_case_cache,
        )
        if source_case is None:
            return None
        reference_sql = str(source_case.get("reference_sql") or "").strip()
        return reference_sql or None

    def _reference_step_id(
        self,
        candidate: dict[str, Any],
        *,
        reviewed_candidates_path: Path,
        source_case_cache: dict[Path, dict[str, dict[str, Any]]],
    ) -> str | None:
        direct_reference_step_id = str(candidate.get("reference_step_id") or "").strip()
        if direct_reference_step_id:
            return direct_reference_step_id
        source_case = self._source_case(
            candidate,
            reviewed_candidates_path=reviewed_candidates_path,
            source_case_cache=source_case_cache,
        )
        if source_case is None:
            return None
        reference_step_id = str(source_case.get("reference_step_id") or "").strip()
        return reference_step_id or None

    def _result_compare_options(
        self,
        candidate: dict[str, Any],
        *,
        reviewed_candidates_path: Path,
        source_case_cache: dict[Path, dict[str, dict[str, Any]]],
    ) -> dict[str, Any]:
        option_keys = (
            "l2_compare_reference_columns_only",
            "numeric_abs_tol",
            "numeric_rel_tol",
            "ignore_row_order",
            "ignore_observed_prefix",
            "strict_column_set",
        )
        source_case = self._source_case(
            candidate,
            reviewed_candidates_path=reviewed_candidates_path,
            source_case_cache=source_case_cache,
        )
        options: dict[str, Any] = {}
        for payload in (source_case, candidate):
            if not isinstance(payload, dict):
                continue
            for key in option_keys:
                if key in payload and payload[key] is not None:
                    options[key] = payload[key]
        return options

    def _source_case(
        self,
        candidate: dict[str, Any],
        *,
        reviewed_candidates_path: Path,
        source_case_cache: dict[Path, dict[str, dict[str, Any]]],
    ) -> dict[str, Any] | None:
        source_case_id = str(candidate.get("source_case_id") or "").strip()
        source_dataset = str(candidate.get("source_dataset") or "").strip()
        if not source_case_id or not source_dataset:
            return None
        source_dataset_path = self._resolve_source_dataset_path(
            source_dataset,
            reviewed_candidates_path=reviewed_candidates_path,
        )
        if source_dataset_path is None:
            return None
        if source_dataset_path not in source_case_cache:
            _meta, source_cases = load_evaluation_cases(source_dataset_path)
            source_case_cache[source_dataset_path] = {
                str(item.get("id") or ""): item for item in source_cases if isinstance(item, dict)
            }
        return source_case_cache[source_dataset_path].get(source_case_id)

    def _resolve_source_dataset_path(
        self,
        source_dataset: str,
        *,
        reviewed_candidates_path: Path,
    ) -> Path | None:
        raw_path = Path(source_dataset)
        if raw_path.is_absolute() and raw_path.exists():
            return raw_path
        root_dir = Path(__file__).resolve().parents[2]
        for base_path in (Path.cwd(), root_dir, reviewed_candidates_path.parent):
            candidate_path = (base_path / raw_path).resolve()
            if candidate_path.exists():
                return candidate_path
        return None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge reviewed demo enterprise holdout candidates into approved dataset."
    )
    parser.add_argument(
        "--reviewed-candidates",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_holdout_candidates.reviewed.json"
        ),
        help="Path to reviewed candidate JSON.",
    )
    parser.add_argument(
        "--output-dataset",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_shadow_holdout.json"
        ),
        help="Where to write approved holdout dataset.",
    )
    parser.add_argument(
        "--output-manifest",
        default=str(
            Path(__file__).resolve().parents[2]
            / "configs"
            / "evaluation"
            / "demo_enterprise_shadow_holdout_manifest.json"
        ),
        help="Where to write merge manifest.",
    )
    args = parser.parse_args()

    manifest = ReviewedDemoEnterpriseHoldoutMerger().merge(
        reviewed_candidates_path=Path(args.reviewed_candidates),
        output_dataset_path=Path(args.output_dataset),
        output_manifest_path=Path(args.output_manifest),
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
