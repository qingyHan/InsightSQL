from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROJECT_ARTIFACT_DIRS = frozenset({"configs", "datasets", "evaluation", "modeling"})


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else {}


def _without_materialized_at(payload: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in payload.items() if key != "materialized_at"}


def _stable_artifact_path(path: Path) -> str:
    try:
        relative_path = path.resolve().relative_to(ROOT.resolve())
    except ValueError:
        return str(path)
    if relative_path.parts and relative_path.parts[0] in PROJECT_ARTIFACT_DIRS:
        return relative_path.as_posix()
    return str(path)


def _portable_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return Path(os.path.relpath(resolved, ROOT)).as_posix()


class RealHoldoutCurrentReviewPoolMaterializer:
    def materialize(self, *, rebased_preview_path: Path, output_path: Path) -> dict[str, Any]:
        payload = _read_json(rebased_preview_path)
        existing_payload = _read_json(output_path)
        next_payload = {
            **payload,
            "source_rebased_preview_path": _stable_artifact_path(rebased_preview_path),
        }
        existing_materialized_at = str(existing_payload.get("materialized_at", "")).strip()
        materialized_at = (
            existing_materialized_at
            if existing_materialized_at
            and _without_materialized_at(existing_payload) == next_payload
            else datetime.now(UTC).isoformat()
        )
        materialized_payload = {
            **next_payload,
            "materialized_at": materialized_at,
        }
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(materialized_payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return {
            "output_path": _portable_path(output_path),
            "candidate_count": len(materialized_payload.get("candidates", [])),
            "excluded_candidate_count": len(materialized_payload.get("excluded_candidates", [])),
            "historical_review_archive_count": len(
                materialized_payload.get("historical_review_archive", [])
            ),
        }


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(
        description="Materialize current actionable real holdout review pool."
    )
    parser.add_argument(
        "--rebased-preview",
        default=str(
            root
            / "configs"
            / "evaluation"
            / "real_holdout_candidates.reviewed.rebased-preview.json"
        ),
    )
    parser.add_argument(
        "--output",
        default=str(
            root / "configs" / "evaluation" / "real_holdout_candidates.reviewed.current.json"
        ),
    )
    args = parser.parse_args()

    payload = RealHoldoutCurrentReviewPoolMaterializer().materialize(
        rebased_preview_path=Path(args.rebased_preview),
        output_path=Path(args.output),
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
