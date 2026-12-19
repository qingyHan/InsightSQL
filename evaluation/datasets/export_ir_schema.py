from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.models.query_contracts import (
    StructuredQueryRequest,
)


def export_ir_schema(output_path: Path) -> dict[str, object]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    schema = StructuredQueryRequest.model_json_schema()
    output_path.write_text(json.dumps(schema, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "schema_name": "StructuredQueryRequest",
        "ir_version": StructuredQueryRequest().ir_version,
        "output_path": str(output_path),
        "property_count": len(schema.get("properties", {})),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export the official current IR JSON schema.")
    parser.add_argument(
        "--output",
        default=str(
            Path(__file__).resolve().parents[2]
            / "packages"
            / "contracts"
            / "schemas"
            / "structured_query_request.ir-v1.schema.json"
        ),
        help="Where to write the current IR JSON schema.",
    )
    args = parser.parse_args()
    payload = export_ir_schema(Path(args.output))
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
