from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.models.query_contracts import (
    StructuredQueryRequest,
)

ROOT = Path(__file__).resolve().parents[2]


def default_dataset_paths(root: Path = ROOT) -> list[Path]:
    return [
        root / "modeling" / "exports" / "combined" / "nl_ir.jsonl",
        root / "modeling" / "exports" / "combined" / "nl_ir_instruction.jsonl",
        root / "modeling" / "exports" / "combined" / "nl_ir_chat.jsonl",
        root / "modeling" / "exports" / "sessions" / "session_nl_ir.jsonl",
    ]


class IRDatasetValidator:
    def validate(
        self, dataset_paths: list[Path], *, output_path: Path | None = None
    ) -> dict[str, Any]:
        reports: list[dict[str, Any]] = []
        total_records = 0
        total_valid = 0
        total_invalid = 0

        for dataset_path in dataset_paths:
            rows = self._read_jsonl(dataset_path)
            invalid_cases: list[dict[str, Any]] = []
            valid_count = 0
            for index, row in enumerate(rows, start=1):
                payload = self._extract_ir_payload(row)
                if payload is None:
                    invalid_cases.append(
                        {
                            "line_number": index,
                            "record_id": row.get("id"),
                            "reason": "未找到可验证的 IR payload",
                        }
                    )
                    continue
                try:
                    StructuredQueryRequest.model_validate(payload)
                    valid_count += 1
                except ValidationError as exc:
                    invalid_cases.append(
                        {
                            "line_number": index,
                            "record_id": row.get("id"),
                            "reason": exc.errors(),
                        }
                    )

            record_count = len(rows)
            invalid_count = len(invalid_cases)
            reports.append(
                {
                    "dataset_path": str(dataset_path),
                    "record_count": record_count,
                    "valid_count": valid_count,
                    "invalid_count": invalid_count,
                    "valid_rate": round(valid_count / record_count, 4) if record_count else 1.0,
                    "invalid_cases": invalid_cases[:20],
                }
            )
            total_records += record_count
            total_valid += valid_count
            total_invalid += invalid_count

        payload = {
            "datasets": reports,
            "summary": {
                "dataset_count": len(reports),
                "record_count": total_records,
                "valid_count": total_valid,
                "invalid_count": total_invalid,
                "valid_rate": round(total_valid / total_records, 4) if total_records else 1.0,
                "ir_version": StructuredQueryRequest().ir_version,
            },
        }
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return payload

    def _extract_ir_payload(self, row: dict[str, Any]) -> dict[str, Any] | None:
        candidate = row.get("target_ir")
        if isinstance(candidate, dict):
            return candidate
        candidate = row.get("structured_request")
        if isinstance(candidate, dict):
            return candidate
        output = row.get("output")
        if isinstance(output, str):
            try:
                parsed = json.loads(output)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                return parsed
        messages = row.get("messages")
        if isinstance(messages, list) and messages:
            last_message = messages[-1]
            if isinstance(last_message, dict) and last_message.get("role") == "assistant":
                content = last_message.get("content")
                if isinstance(content, str):
                    try:
                        parsed = json.loads(content)
                    except json.JSONDecodeError:
                        parsed = None
                    if isinstance(parsed, dict):
                        return parsed
        return None

    def _read_jsonl(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            raise FileNotFoundError(f"数据集不存在：{path}")
        rows: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rows.append(json.loads(line))
        return rows


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate exported NL->IR datasets against the current IR schema."
    )
    parser.add_argument(
        "--datasets",
        nargs="+",
        default=[str(path) for path in default_dataset_paths()],
        help="One or more JSONL datasets to validate.",
    )
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "modeling"
            / "reports"
            / "ir-dataset-validation-latest.json"
        ),
        help="Where to write validation report JSON.",
    )
    args = parser.parse_args()
    payload = IRDatasetValidator().validate(
        [Path(item) for item in args.datasets], output_path=Path(args.output)
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
