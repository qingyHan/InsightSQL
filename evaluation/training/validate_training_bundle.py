from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


class TrainingBundleValidator:
    def validate(
        self, bundle_manifest_path: Path, *, output_path: Path | None = None
    ) -> dict[str, Any]:
        bundle_manifest_path = bundle_manifest_path.resolve()
        manifest = json.loads(bundle_manifest_path.read_text(encoding="utf-8"))
        repo_root = self._detect_repo_root(bundle_manifest_path)
        variants = manifest.get("variants", {})
        report = {
            "bundle_manifest_path": str(bundle_manifest_path),
            "base_model": manifest.get("base_model"),
            "variants": {},
            "valid": True,
        }

        for variant, variant_payload in variants.items():
            split_manifest = variant_payload["split_manifest"]
            files = split_manifest.get("files", {})

            train_rows = self._load_jsonl(
                self._resolve_path(bundle_manifest_path.parent, repo_root, Path(files["train"]))
            )
            valid_rows = self._load_jsonl(
                self._resolve_path(bundle_manifest_path.parent, repo_root, Path(files["valid"]))
            )
            test_rows = self._load_jsonl(
                self._resolve_path(bundle_manifest_path.parent, repo_root, Path(files["test"]))
            )

            train_ids = self._collect_ids(train_rows)
            valid_ids = self._collect_ids(valid_rows)
            test_ids = self._collect_ids(test_rows)

            variant_report = {
                "format": variant,
                "counts": {
                    "train": len(train_rows),
                    "valid": len(valid_rows),
                    "test": len(test_rows),
                    "total": len(train_rows) + len(valid_rows) + len(test_rows),
                },
                "overlap": {
                    "train_valid": sorted(train_ids & valid_ids),
                    "train_test": sorted(train_ids & test_ids),
                    "valid_test": sorted(valid_ids & test_ids),
                },
                "missing_required_payload_count": (
                    self._count_invalid_records(train_rows, variant)
                    + self._count_invalid_records(valid_rows, variant)
                    + self._count_invalid_records(test_rows, variant)
                ),
                "duplicate_id_count": (
                    self._duplicate_count(train_rows)
                    + self._duplicate_count(valid_rows)
                    + self._duplicate_count(test_rows)
                ),
            }
            variant_report["valid"] = (
                variant_report["missing_required_payload_count"] == 0
                and variant_report["duplicate_id_count"] == 0
                and not any(variant_report["overlap"].values())
            )
            report["variants"][variant] = variant_report
            report["valid"] = report["valid"] and variant_report["valid"]

        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return report

    def _detect_repo_root(self, bundle_manifest_path: Path) -> Path:
        for parent in bundle_manifest_path.parents:
            if parent.name == "modeling":
                return parent.parent
        return Path(__file__).resolve().parents[2]

    def _resolve_path(self, base_dir: Path, repo_root: Path, raw_path: Path) -> Path:
        if raw_path.is_absolute():
            return raw_path
        base_candidate = (base_dir / raw_path).resolve()
        if base_candidate.exists():
            return base_candidate
        normalized_parts = [part for part in raw_path.parts if part not in ("..", ".")]
        if normalized_parts:
            repo_candidate = (repo_root / Path(*normalized_parts)).resolve()
            if repo_candidate.exists():
                return repo_candidate
        return base_candidate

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

    def _collect_ids(self, rows: list[dict[str, Any]]) -> set[str]:
        return {str(row.get("id")) for row in rows if row.get("id")}

    def _duplicate_count(self, rows: list[dict[str, Any]]) -> int:
        seen: set[str] = set()
        duplicates = 0
        for row in rows:
            row_id = str(row.get("id", ""))
            if not row_id:
                continue
            if row_id in seen:
                duplicates += 1
            seen.add(row_id)
        return duplicates

    def _count_invalid_records(self, rows: list[dict[str, Any]], variant: str) -> int:
        invalid = 0
        for row in rows:
            if variant == "chat":
                if not isinstance(row.get("messages"), list) or not row.get("messages"):
                    invalid += 1
            elif variant == "instruction":
                if (
                    not isinstance(row.get("instruction"), str)
                    or not row.get("instruction", "").strip()
                ):
                    invalid += 1
                elif "output" not in row:
                    invalid += 1
            else:
                question = row.get("question")
                target_ir = row.get("target_ir")
                if not isinstance(question, str) or not question.strip() or target_ir is None:
                    invalid += 1
        return invalid


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate generated NL->IR training bundle splits and payload integrity."
    )
    parser.add_argument(
        "--bundle-manifest",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "configs"
            / "generated"
            / "bundle_manifest.json"
        ),
        help="Path to generated bundle_manifest.json",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "reports"
            / "training-bundle-validation-latest.json"
        ),
        help="Where to write validation report JSON.",
    )
    args = parser.parse_args()
    report = TrainingBundleValidator().validate(
        Path(args.bundle_manifest), output_path=Path(args.output)
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
