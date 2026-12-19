"""Demo enterprise mapping 校验测试。

覆盖 schema/query mapping report 生成和映射质量诊断契约。"""

from __future__ import annotations

from pathlib import Path

from evaluation.datasets.enterprise_demo_environment import (
    DEMO_ENTERPRISE_RAW_SQLITE,
    DEMO_ENTERPRISE_SQLITE,
    ensure_demo_enterprise_raw_sqlite,
    ensure_demo_enterprise_sqlite,
)
from evaluation.datasets.validate_demo_enterprise_mapping import DemoEnterpriseMappingValidator


def test_demo_enterprise_mapping_validation_builds_report(tmp_path: Path) -> None:
    ensure_demo_enterprise_raw_sqlite(force_rebuild=False)
    ensure_demo_enterprise_sqlite(force_rebuild=False)
    mapping_path = (
        Path(__file__).resolve().parents[5]
        / "datasets"
        / "demo_enterprise"
        / "manifests"
        / "raw_to_analytics_mapping.json"
    )
    output_path = tmp_path / "mapping_report.json"

    payload = DemoEnterpriseMappingValidator().validate(
        mapping_path=mapping_path,
        raw_db_path=DEMO_ENTERPRISE_RAW_SQLITE,
        analytics_db_path=DEMO_ENTERPRISE_SQLITE,
        output_path=output_path,
    )

    assert payload["summary"]["raw_coverage_rate"] == 1.0
    assert payload["summary"]["analytics_coverage_rate"] == 1.0
    assert output_path.exists()
    assert output_path.with_suffix(".md").exists()
