"""运营产物存储边界测试。

覆盖：API 快照中的仓库内外产物路径脱敏。
不覆盖：真实产物内容读取、HTTP 下载路由和归档打包。
"""

from __future__ import annotations

from pathlib import Path

from app.application.operations.training_artifact_store import TrainingArtifactStore


def test_snapshot_entry_never_exposes_absolute_host_path(tmp_path: Path) -> None:
    project_root = tmp_path / "repo"
    report_path = project_root / "modeling" / "reports" / "report.json"
    report_path.parent.mkdir(parents=True)
    report_path.write_text("{}", encoding="utf-8")
    store = TrainingArtifactStore(project_root=project_root)

    entry = store.snapshot_entry("report", "报告", report_path, kind="report")

    assert entry["path"] == "modeling/reports/report.json"
    assert not Path(entry["path"]).is_absolute()


def test_snapshot_entry_hides_external_directory_structure(tmp_path: Path) -> None:
    project_root = tmp_path / "repo"
    external_path = tmp_path / "external" / "report.json"
    external_path.parent.mkdir(parents=True)
    external_path.write_text("{}", encoding="utf-8")
    store = TrainingArtifactStore(project_root=project_root)

    entry = store.snapshot_entry("report", "报告", external_path, kind="report")

    assert entry["path"] == "report.json"
