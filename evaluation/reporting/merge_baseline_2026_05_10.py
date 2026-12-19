"""合并 183 case L3 baseline，输出失败归因 + stage timing 统计。

输入：
- llm-api-sme-suite-codex-20260510-0154.json (158/183 含 25 timeout 损伤)
- llm-api-sme-suite-missing25-20260510-0435.json (25 missing 重跑)
- llm-api-sme-suite-failed16-20260510-1347.json (16 failed 用 LLM stage timeout 降级 + ranking prefix evaluator 重跑)

输出：
- llm-api-sme-suite-merged183-baseline-20260510.json (完整 183/183 baseline)
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Callable
from pathlib import Path

REPORTS = Path(__file__).resolve().parents[1] / "reports"

BASE = REPORTS / "llm-api-sme-suite-codex-20260510-0154.json"
MISSING = REPORTS / "llm-api-sme-suite-missing25-20260510-0435.json"
FAILED16 = REPORTS / "llm-api-sme-suite-failed16-20260510-1347.json"
OUT = REPORTS / "llm-api-sme-suite-merged183-baseline-20260510.json"


def main() -> None:
    base = {c["id"]: c for c in json.loads(BASE.read_text())["cases"]}
    miss = {c["id"]: c for c in json.loads(MISSING.read_text())["cases"]}
    failed = json.loads(FAILED16.read_text())["cases"]

    by_id = dict(base)
    for c in miss.values():
        by_id[c["id"]] = c
    for c in failed:
        by_id[c["id"]] = c

    cases = list(by_id.values())

    out_payload = {
        "meta": {
            "total_cases": len(cases),
            "merged_from": [str(BASE.name), str(MISSING.name), str(FAILED16.name)],
            "merged_at": "2026-05-10T14:30+08:00",
            "merge_strategy": "base ← missing25 ← failed16 (latter wins)",
        },
        "cases": cases,
    }
    OUT.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2))
    print(f"wrote {OUT}: {len(cases)} cases")

    # ── 整体指标 ──
    n = len(cases)

    def rate(predicate: Callable[[dict], bool]) -> float:
        return sum(1 for c in cases if predicate(c)) / n

    metrics = {
        "completed": rate(lambda c: c.get("completed", False)),
        "understanding_success": rate(lambda c: c.get("understanding_success", False)),
        "planning_success": rate(lambda c: c.get("planning_success", False)),
        "compilation_success": rate(lambda c: c.get("compilation_success", False)),
        "execution_success": rate(lambda c: c.get("execution_success", False)),
        "sql_result_matched": rate(lambda c: c.get("sql_result_matched") is True),
        "result_end_to_end": rate(lambda c: c.get("result_end_to_end_matched", False)),
        "contract_end_to_end": rate(lambda c: c.get("contract_end_to_end_matched", False)),
        "strict_end_to_end": rate(lambda c: c.get("strict_end_to_end_matched", False)),
        "baseline_end_to_end": rate(lambda c: c.get("end_to_end_matched", False)),
    }
    print(f"\n=== 完整 {n} baseline 指标 ===")
    for k, v in metrics.items():
        print(f"  {k:25s} {v * 100:5.1f}%  ({int(round(v * n))}/{n})")

    # ── 失败归因 ──
    fails: dict[str, list[str]] = {}
    for c in cases:
        if c.get("sql_result_evaluated") and not c.get("sql_result_matched", False):
            d = c.get("sql_result_detail", {}) or {}
            reason = d.get("reason", "unknown")
            fails.setdefault(reason, []).append(c["id"])
        elif not c.get("completed"):
            fails.setdefault("not_completed", []).append(c["id"])
        elif not c.get("understanding_success"):
            fails.setdefault("understanding_fail", []).append(c["id"])

    print("\n=== failure 分组 ===")
    for k, v in fails.items():
        print(f"  {k:30s} {len(v):2d} -> {v}")

    # ── stage timing ──
    print("\n=== stage timing (ms) median / p95 ===")
    stage_keys = [
        "stage_time_to_understanding_ms",
        "stage_time_to_sql_draft_ms",
        "stage_time_to_first_result_ms",
        "stage_time_to_completion_ms",
        "stage_end_to_end_ms",
    ]
    for s in stage_keys:
        vals = [c[s] for c in cases if isinstance(c.get(s), (int, float))]
        if vals:
            med = statistics.median(vals)
            srt = sorted(vals)
            p95 = srt[max(0, int(len(srt) * 0.95) - 1)]
            print(f"  {s:38s} n={len(vals):3d}  median={med:6.0f}  p95={p95:6.0f}")
        else:
            print(f"  {s:38s} (no samples)")

    # ── timeout case ──
    timeouts = [c["id"] for c in cases if c.get("timeout")]
    print(f"\n=== timeout case ({len(timeouts)}) ===")
    print(f"  {timeouts}")


if __name__ == "__main__":
    main()
