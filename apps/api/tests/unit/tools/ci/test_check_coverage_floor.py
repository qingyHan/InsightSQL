"""覆盖率门槛脚本测试。

覆盖 coverage XML 行覆盖率解析、缺失/损坏报告处理和 CLI 退出码。
不覆盖真实 pytest coverage 生成流程或 CI 平台配置。
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

# 将 tools/ci 加入路径，验证脚本模块可以直接导入。
sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "tools" / "ci"))

from check_coverage_floor import main, parse_coverage_xml


class TestParseCoverageXml:
    """验证 parse_coverage_xml 的覆盖率解析边界。"""

    def test_parses_line_rate_from_root(self, tmp_path: Path) -> None:
        """验证根节点 line-rate 能直接转换为百分比。"""
        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <coverage line-rate="0.84" branch-rate="0.5">
                <packages/>
            </coverage>
        """)
        report = tmp_path / "coverage.xml"
        report.write_text(xml_content)

        result = parse_coverage_xml(report)
        assert result == 84.0

    def test_parses_line_rate_from_classes(self, tmp_path: Path) -> None:
        """验证缺少根 line-rate 时可从 class 节点计算。"""
        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <coverage>
                <packages>
                    <package name="app">
                        <classes>
                            <class name="Foo" filename="foo.py" line-rate="0.75">
                                <lines>
                                    <line number="1" hits="1"/>
                                    <line number="2" hits="1"/>
                                    <line number="3" hits="1"/>
                                    <line number="4" hits="0"/>
                                </lines>
                            </class>
                        </classes>
                    </package>
                </packages>
            </coverage>
        """)
        report = tmp_path / "coverage.xml"
        report.write_text(xml_content)

        result = parse_coverage_xml(report)
        assert result == 75.0

    def test_raises_file_not_found(self, tmp_path: Path) -> None:
        """验证缺失覆盖率报告时抛出 FileNotFoundError。"""
        with pytest.raises(FileNotFoundError, match="Coverage report not found"):
            parse_coverage_xml(tmp_path / "nonexistent.xml")

    def test_raises_value_error_on_empty_report(self, tmp_path: Path) -> None:
        """验证没有行覆盖数据的报告会抛出 ValueError。"""
        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <coverage>
                <packages/>
            </coverage>
        """)
        report = tmp_path / "coverage.xml"
        report.write_text(xml_content)

        with pytest.raises(ValueError, match="No lines found"):
            parse_coverage_xml(report)


class TestMain:
    """验证 main CLI 入口的退出码契约。"""

    def test_pass_when_coverage_above_floor(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """验证覆盖率高于门槛时退出码为 0。"""
        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <coverage line-rate="0.84" branch-rate="0.5">
                <packages/>
            </coverage>
        """)
        report = tmp_path / "coverage.xml"
        report.write_text(xml_content)

        monkeypatch.setattr(sys, "argv", ["check_coverage_floor.py", "--floor", "80", "--report", str(report)])
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 0

    def test_fail_when_coverage_below_floor(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """验证覆盖率低于门槛时退出码为 1。"""
        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <coverage line-rate="0.79" branch-rate="0.5">
                <packages/>
            </coverage>
        """)
        report = tmp_path / "coverage.xml"
        report.write_text(xml_content)

        monkeypatch.setattr(sys, "argv", ["check_coverage_floor.py", "--floor", "80", "--report", str(report)])
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 1

    def test_pass_at_exact_boundary(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """验证覆盖率刚好等于门槛时退出码为 0。"""
        xml_content = textwrap.dedent("""\
            <?xml version="1.0" ?>
            <coverage line-rate="0.80" branch-rate="0.5">
                <packages/>
            </coverage>
        """)
        report = tmp_path / "coverage.xml"
        report.write_text(xml_content)

        monkeypatch.setattr(sys, "argv", ["check_coverage_floor.py", "--floor", "80", "--report", str(report)])
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 0

    def test_exit_2_on_missing_report(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """验证 CLI 报告路径缺失时退出码为 2。"""
        monkeypatch.setattr(
            sys,
            "argv",
            ["check_coverage_floor.py", "--floor", "80", "--report", str(tmp_path / "missing.xml")],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code == 2
