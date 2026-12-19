#!/usr/bin/env python3
"""测试治理守卫。

该脚本阻止生成物进入测试目录，防止退役目录回流，并要求测试/验证入口声明
自己覆盖的内容。所有后端测试文件和前端测试文件已进入中文文件级说明强制阶段。
"""

from __future__ import annotations

from tools.ci.test_governance_backend import backend_test_governance_violations
from tools.ci.test_governance_frontend import frontend_test_governance_violations
from tools.ci.test_governance_scripts import (
    dev_script_current_cleanup_naming_violations,
    script_entry_purpose_violations,
    verification_script_purpose_violations,
)


def main() -> int:
    failures: list[str] = []
    failures.extend(backend_test_governance_violations())
    failures.extend(frontend_test_governance_violations())
    failures.extend(verification_script_purpose_violations())
    failures.extend(script_entry_purpose_violations())
    failures.extend(dev_script_current_cleanup_naming_violations())

    if failures:
        print("[test-governance] FAIL")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("[test-governance] OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
