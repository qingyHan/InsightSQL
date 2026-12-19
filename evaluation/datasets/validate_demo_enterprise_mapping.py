from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAPPING = ROOT / "datasets" / "demo_enterprise" / "manifests" / "raw_to_analytics_mapping.json"
DEFAULT_RAW_DB = ROOT / "runtime" / "demo_enterprise" / "generated" / "demo_enterprise_raw.sqlite"
DEFAULT_ANALYTICS_DB = (
    ROOT / "runtime" / "demo_enterprise" / "generated" / "demo_enterprise_analytics.sqlite"
)


def _load_table_info(db_path: Path) -> dict[str, dict[str, Any]]:
    connection = sqlite3.connect(db_path)
    try:
        rows = connection.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        info: dict[str, dict[str, Any]] = {}
        for name, object_type in rows:
            count = connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            info[name] = {"object_type": object_type, "row_count": int(count)}
        return info
    finally:
        connection.close()


class DemoEnterpriseMappingValidator:
    def validate(
        self,
        *,
        mapping_path: Path,
        raw_db_path: Path,
        analytics_db_path: Path,
        output_path: Path | None = None,
    ) -> dict[str, Any]:
        mapping_payload = json.loads(mapping_path.read_text(encoding="utf-8"))
        mappings = mapping_payload.get("mappings", []) if isinstance(mapping_payload, dict) else []
        raw_info = _load_table_info(raw_db_path)
        analytics_info = _load_table_info(analytics_db_path)

        reports: list[dict[str, Any]] = []
        raw_present_count = 0
        analytics_target_present_count = 0
        analytics_target_total = 0

        for item in mappings:
            if not isinstance(item, dict):
                continue
            raw_table = str(item.get("raw_table", ""))
            analytics_targets = [
                str(target)
                for target in item.get("analytics_targets", [])
                if isinstance(target, str)
            ]
            raw_present = raw_table in raw_info
            raw_present_count += int(raw_present)
            target_reports = []
            for target in analytics_targets:
                analytics_target_total += 1
                target_present = target in analytics_info
                analytics_target_present_count += int(target_present)
                target_reports.append(
                    {
                        "name": target,
                        "present": target_present,
                        "object_type": analytics_info.get(target, {}).get("object_type"),
                        "row_count": analytics_info.get(target, {}).get("row_count"),
                    }
                )
            reports.append(
                {
                    "raw_table": raw_table,
                    "raw_present": raw_present,
                    "raw_row_count": raw_info.get(raw_table, {}).get("row_count"),
                    "analytics_targets": target_reports,
                    "mapping_note": item.get("mapping_note", ""),
                }
            )

        summary = {
            "mapping_count": len(reports),
            "raw_present_count": raw_present_count,
            "raw_coverage_rate": round(raw_present_count / len(reports), 4) if reports else 1.0,
            "analytics_target_count": analytics_target_total,
            "analytics_target_present_count": analytics_target_present_count,
            "analytics_coverage_rate": round(
                analytics_target_present_count / analytics_target_total, 4
            )
            if analytics_target_total
            else 1.0,
        }
        payload = {
            "mapping_path": str(mapping_path),
            "raw_db_path": str(raw_db_path),
            "analytics_db_path": str(analytics_db_path),
            "summary": summary,
            "mappings": reports,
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

    def render_markdown(self, payload: dict[str, Any]) -> str:
        lines = [
            "# Demo Enterprise Mapping Validation",
            "",
            "## Summary",
            "",
            f"- Raw coverage: `{payload['summary']['raw_present_count']} / {payload['summary']['mapping_count']}`",
            f"- Analytics target coverage: `{payload['summary']['analytics_target_present_count']} / {payload['summary']['analytics_target_count']}`",
            "",
            "| Raw Table | Raw Rows | Analytics Targets | Note |",
            "|---|---:|---|---|",
        ]
        for item in payload["mappings"]:
            targets = ", ".join(
                f"{target['name']}({target['row_count'] if target['row_count'] is not None else 'missing'})"
                for target in item["analytics_targets"]
            )
            lines.append(
                f"| `{item['raw_table']}` | {item['raw_row_count'] if item['raw_row_count'] is not None else 'missing'} | {targets} | {item['mapping_note']} |"
            )
        lines.append("")
        return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate demo_enterprise raw->analytics mapping against generated SQLite assets."
    )
    parser.add_argument("--mapping", default=str(DEFAULT_MAPPING))
    parser.add_argument("--raw-db", default=str(DEFAULT_RAW_DB))
    parser.add_argument("--analytics-db", default=str(DEFAULT_ANALYTICS_DB))
    parser.add_argument(
        "--output",
        default=str(
            ROOT / "modeling" / "reports" / "demo-enterprise-mapping-validation-latest.json"
        ),
    )
    args = parser.parse_args()

    payload = DemoEnterpriseMappingValidator().validate(
        mapping_path=Path(args.mapping),
        raw_db_path=Path(args.raw_db),
        analytics_db_path=Path(args.analytics_db),
        output_path=Path(args.output),
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
