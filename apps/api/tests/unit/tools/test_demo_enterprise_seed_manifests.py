"""Demo enterprise seed manifest portability tests.

覆盖 demo enterprise 数据生成脚本的 manifest 路径口径，避免生成产物绑定本机绝对路径。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from tools.data.demo_enterprise.generate_demo_enterprise_raw_seed import (
    build_raw_seed_bundle,
)
from tools.data.demo_enterprise.generate_demo_enterprise_seed import generate_seed_bundle


def test_demo_enterprise_seed_manifests_use_portable_paths(tmp_path: Path) -> None:
    analytics_manifest = generate_seed_bundle(
        output_dir=tmp_path / "generated",
        start_month=date(2025, 1, 1),
        months=1,
        seed=7,
    )
    raw_manifest = build_raw_seed_bundle(
        output_dir=tmp_path / "generated" / "raw",
        start_month=date(2025, 1, 1),
        months=1,
        seed=7,
    )

    assert not Path(str(analytics_manifest["output_dir"])).is_absolute()
    assert not Path(str(raw_manifest["output_dir"])).is_absolute()
    assert not Path(str(raw_manifest["source_analytics_output"])).is_absolute()
