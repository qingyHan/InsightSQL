"""评测数据集构建测试。

覆盖主 suite 与 calibration case 数量、数据集生成规模和 manifest 契约。"""

from evaluation.datasets.dataset_builder import (
    build_calibration_cases,
    build_manifest,
    build_suite_cases,
)


def test_dataset_builder_generates_100_plus_suite_and_50_case_calibration() -> None:
    suite_cases = build_suite_cases()
    calibration_cases = build_calibration_cases()
    manifest = build_manifest(suite_cases, calibration_cases)

    assert len(suite_cases) >= 100
    assert len(calibration_cases) == 50
    assert len({item["id"] for item in suite_cases}) == len(suite_cases)
    assert len({item["id"] for item in calibration_cases}) == len(calibration_cases)
    assert manifest["suite"]["count"] == len(suite_cases)
    assert manifest["calibration"]["count"] == len(calibration_cases)
