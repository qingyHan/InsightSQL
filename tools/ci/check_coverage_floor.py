#!/usr/bin/env python3
"""验证测试覆盖率 XML 报告是否达到绝对下限。

该守卫覆盖 coverage.xml 的 line-rate 读取与下限判断，避免 pytest
--cov-fail-under 在初期采用较低阈值时造成覆盖率逐步下滑。

用法：
    python tools/ci/check_coverage_floor.py --floor 80 --report coverage.xml

当 line coverage 低于 floor 时退出码为 1。

边界行为：coverage >= floor 通过；coverage < floor 失败。
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def parse_coverage_xml(report_path: Path) -> float:
    """Parse coverage XML report and return line coverage percentage.

    Args:
        report_path: Path to coverage.xml file.

    Returns:
        Line coverage as a percentage (0-100).

    Raises:
        FileNotFoundError: If report_path does not exist.
        ValueError: If XML is malformed or missing required attributes.
    """
    if not report_path.exists():
        raise FileNotFoundError(f"Coverage report not found: {report_path}")

    tree = ET.parse(report_path)
    root = tree.getroot()

    # Try to get line-rate from root element first
    line_rate = root.get("line-rate")
    if line_rate is not None:
        return round(float(line_rate) * 100, 2)

    # Fallback: compute from packages/classes
    total_lines = 0
    covered_lines = 0
    for package in root.findall(".//package"):
        for cls in package.findall(".//class"):
            for line in cls.findall(".//line"):
                total_lines += 1
                if int(line.get("hits", "0")) > 0:
                    covered_lines += 1

    if total_lines == 0:
        raise ValueError("No lines found in coverage report")

    return round((covered_lines / total_lines) * 100, 2)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Check coverage floor threshold.",
        epilog="Exit 0 if coverage >= floor, exit 1 otherwise.",
    )
    parser.add_argument(
        "--floor",
        type=float,
        required=True,
        help="Minimum line coverage percentage (e.g., 80)",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("coverage.xml"),
        help="Path to coverage XML report (default: coverage.xml)",
    )
    args = parser.parse_args()

    try:
        coverage = parse_coverage_xml(args.report)
    except (FileNotFoundError, ValueError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)

    if coverage >= args.floor:
        print(f"PASS: line coverage {coverage:.2f}% >= floor {args.floor:.2f}%")
        sys.exit(0)
    else:
        print(
            f"FAIL: line coverage {coverage:.2f}% < floor {args.floor:.2f}% "
            f"(gap: {args.floor - coverage:.2f}pp)",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
