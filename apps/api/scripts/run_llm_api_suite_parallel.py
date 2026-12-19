"""LLM API 全量评测的分片并行驱动器。

使用场景：
  - 您需要跑一个大型 suite（例如 183 条 SME），但不希望阻塞太久
  - InsightSQL 评测 runner 本身是串行的（每 case 内部会走真实 LLM 多阶段调用）
  - 本脚本会：
      1. 把数据集切成 N 个分片
      2. 每个分片用独立的子进程 + 独立的 eval SQLite 跑 `python -m evaluation.runners.run`
      3. 子进程完成后合并 JSON 报告

用法：
    cd <repo-root>
    PYTHONPATH=apps/api:. apps/api/.venv/bin/python -m scripts.run_llm_api_suite_parallel \
        --dataset configs/evaluation/sme_suite.json \
        --workers 3 \
        --backend api \
        --output evaluation/reports/llm-api-suite-latest.json

等价于串行的：
    python -m evaluation.runners.run --dataset configs/evaluation/sme_suite.json --output evaluation/reports/xxx.json

但会把整体时间缩短到接近 1/N（受 LLM API QPS 限制）。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[3]
API_DIR = ROOT_DIR / "apps" / "api"


# ---------------------------------------------------------------------------
# Data loading & splitting
# ---------------------------------------------------------------------------

def _load_cases(dataset_path: Path) -> tuple[dict, list[dict]]:
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return {}, raw
    cases = raw.get("cases") or []
    meta = {k: v for k, v in raw.items() if k != "cases"}
    return meta, cases


def _split_dataset(dataset_path: Path, n: int, tmp_dir: Path) -> list[Path]:
    meta, cases = _load_cases(dataset_path)
    return _split_cases(meta, cases, n, tmp_dir)


def _split_cases(meta: dict, cases: list[dict], n: int, tmp_dir: Path) -> list[Path]:
    total = len(cases)
    if total == 0:
        raise ValueError("Dataset is empty")

    n = max(1, min(n, total))
    # 轮询分片：保证每片题型分布均匀（比连续切更公平）
    shards: list[list[dict]] = [[] for _ in range(n)]
    for i, case in enumerate(cases):
        shards[i % n].append(case)

    tmp_dir.mkdir(parents=True, exist_ok=True)
    shard_paths: list[Path] = []
    for idx, shard in enumerate(shards):
        payload = {**meta, "cases": shard} if meta else shard
        shard_file = tmp_dir / f"shard_{idx:02d}.json"
        shard_file.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        shard_paths.append(shard_file)
    return shard_paths


def _filter_cases_by_id(cases: list[dict], case_ids: set[str]) -> list[dict]:
    if not case_ids:
        return cases
    return [case for case in cases if str(case.get("id") or "").strip() in case_ids]


def _dotenv_has_key(key: str) -> bool:
    if os.environ.get(key):
        return True
    for path in (ROOT_DIR / ".env", API_DIR / ".env"):
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            name, value = stripped.split("=", 1)
            if name.strip() == key and value.strip():
                return True
    return False


# ---------------------------------------------------------------------------
# Shard execution (top-level function for ProcessPoolExecutor)
# ---------------------------------------------------------------------------

@dataclass
class ShardResult:
    shard_name: str
    output_path: Path
    log_path: Path
    returncode: int
    elapsed: float
    retry_count: int


def _run_shard(
    shard_path: Path,
    output_path: Path,
    log_path: Path,
    *,
    backend_mode: str,
    max_retries: int,
    retry_delay: float,
    case_timeout_seconds: float | None,
    shard_timeout_seconds: float | None,
    abort_after_consecutive_timeouts: int = 1,
) -> ShardResult:
    """在子进程中运行单个 shard，支持重试。日志写入 log_path。"""
    cmd = [
        sys.executable,
        "-m",
        "evaluation.runners.run",
        "--dataset",
        str(shard_path),
        "--output",
        str(output_path),
        "--abort-after-consecutive-timeouts",
        str(abort_after_consecutive_timeouts),
    ]
    if case_timeout_seconds is not None and case_timeout_seconds > 0:
        cmd.extend(["--case-timeout-seconds", f"{case_timeout_seconds:g}"])
    env = {**os.environ}
    env["PYTHONPATH"] = (
        f"{API_DIR}{os.pathsep}{ROOT_DIR}"
        + (f"{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else "")
    )
    env["INSIGHTSQL_EVAL_LLM_BACKEND"] = backend_mode
    env.setdefault(
        "INSIGHTSQL_EVAL_SYSTEM_DATABASE_PATH",
        str(shard_path.with_suffix(".db")),
    )

    attempt = 0
    t0 = time.perf_counter()
    while True:
        attempt += 1
        with open(log_path, "a" if attempt > 1 else "w", encoding="utf-8") as log_f:
            log_f.write(f"\n{'=' * 60}\n")
            log_f.write(f"[{shard_path.name}] attempt {attempt} started at {time.strftime('%H:%M:%S')}\n")
            log_f.write(f"{'=' * 60}\n")
            log_f.flush()

            proc = subprocess.Popen(
                cmd, cwd=str(ROOT_DIR), env=env,
                stdout=log_f, stderr=subprocess.STDOUT,
            )
            try:
                proc.wait(timeout=shard_timeout_seconds if shard_timeout_seconds and shard_timeout_seconds > 0 else None)
            except subprocess.TimeoutExpired:
                log_f.write(
                    f"\n[{shard_path.name}] shard timeout after {shard_timeout_seconds:g}s; killing process.\n"
                )
                log_f.flush()
                proc.kill()
                proc.wait()
                proc.returncode = 124

        rc = proc.returncode or 0
        if rc == 0 or attempt > max_retries:
            break

        # 瞬时失败：重试
        with open(log_path, "a", encoding="utf-8") as log_f:
            log_f.write(f"\n[{shard_path.name}] attempt {attempt} failed (rc={rc}), "
                        f"retrying in {retry_delay:.0f}s...\n")
        time.sleep(retry_delay)

    elapsed = time.perf_counter() - t0
    return ShardResult(
        shard_name=shard_path.name,
        output_path=output_path,
        log_path=log_path,
        returncode=rc,
        elapsed=elapsed,
        retry_count=attempt - 1,
    )


# ---------------------------------------------------------------------------
# Merge with integrity check
# ---------------------------------------------------------------------------

def _case_id(case: dict) -> str | None:
    value = case.get("id")
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _summarize_cases(cases: list[dict]) -> tuple[dict, dict, str | None]:
    try:
        from evaluation.runners.run import EvaluationRunner

        runner = EvaluationRunner()
        return runner._summarize(cases), runner._summarize_breakdowns(cases), None
    except Exception as exc:  # pragma: no cover - keeps report merge usable after partial failures
        return {}, {}, f"{type(exc).__name__}: {exc}"


def _merge_reports(
    output_paths: list[Path],
    merged_path: Path,
    dataset_path: Path,
    expected_cases: list[dict],
) -> tuple[int, list[str]]:
    """合并分片报告，返回 (实际 case 数, 错误列表)。"""
    errors: list[str] = []
    merged_cases: list[dict] = []
    expected_total = len(expected_cases)
    expected_case_ids = [_case_id(case) for case in expected_cases]
    expected_case_ids = [case_id for case_id in expected_case_ids if case_id]
    expected_order = {case_id: index for index, case_id in enumerate(expected_case_ids)}

    for p in output_paths:
        if not p.exists():
            errors.append(f"shard report missing: {p}")
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        cases = data.get("cases") or (data if isinstance(data, list) else [])
        if isinstance(cases, list):
            merged_cases.extend(cases)

    actual = len(merged_cases)
    merged_cases.sort(
        key=lambda case: expected_order.get(_case_id(case) or "", expected_total + actual)
    )
    observed_case_ids = [_case_id(case) for case in merged_cases]
    observed_case_ids = [case_id for case_id in observed_case_ids if case_id]
    observed_counter = Counter(observed_case_ids)
    duplicate_case_ids = sorted(
        case_id for case_id, count in observed_counter.items() if count > 1
    )
    missing_case_ids = sorted(
        set(expected_case_ids) - set(observed_case_ids),
        key=lambda case_id: expected_order.get(case_id, expected_total),
    )
    unexpected_case_ids = sorted(set(observed_case_ids) - set(expected_case_ids))
    anonymous_case_count = actual - len(observed_case_ids)
    if actual != expected_total:
        errors.append(
            f"case count mismatch: expected {expected_total}, got {actual} "
            f"(missing {expected_total - actual} cases)"
        )
    if duplicate_case_ids:
        errors.append(f"duplicate case ids: {', '.join(duplicate_case_ids)}")
    if missing_case_ids:
        errors.append(f"missing case ids: {', '.join(missing_case_ids)}")
    if unexpected_case_ids:
        errors.append(f"unexpected case ids: {', '.join(unexpected_case_ids)}")
    if anonymous_case_count:
        errors.append(f"anonymous case count: {anonymous_case_count}")

    summary, breakdown, summary_error = _summarize_cases(merged_cases)

    merged = {
        "dataset_path": str(dataset_path),
        "mode": "full",
        "parallel_workers": len(output_paths),
        "expected_case_count": expected_total,
        "actual_case_count": actual,
        "summary": summary,
        "breakdown": breakdown,
        "integrity": {
            "complete": not errors,
            "expected_case_count": expected_total,
            "actual_case_count": actual,
            "missing_case_ids": missing_case_ids,
            "duplicate_case_ids": duplicate_case_ids,
            "unexpected_case_ids": unexpected_case_ids,
            "anonymous_case_count": anonymous_case_count,
        },
        "cases": merged_cases,
    }
    if summary_error:
        merged["summary_error"] = summary_error
    merged_path.parent.mkdir(parents=True, exist_ok=True)
    merged_path.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return actual, errors


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="LLM API 全量评测分片并行驱动器")
    parser.add_argument("--dataset", required=True, type=Path, help="评测数据集 JSON")
    parser.add_argument("--output", required=True, type=Path, help="合并后输出 JSON")
    parser.add_argument("--workers", type=int, default=3, help="并行分片数（默认 3）")
    parser.add_argument(
        "--backend",
        default="api",
        choices=["api", "heuristic", "local", "local_api", "compatible_api"],
        help="INSIGHTSQL_EVAL_LLM_BACKEND；默认 api（走远程）",
    )
    parser.add_argument("--tmp-dir", type=Path, default=ROOT_DIR / ".runtime" / "llm_api_shards")
    parser.add_argument("--max-retries", type=int, default=2, help="每个分片的最大重试次数（默认 2）")
    parser.add_argument("--retry-delay", type=float, default=10.0, help="重试间隔秒数（默认 10）")
    parser.add_argument(
        "--case-ids",
        default="",
        help="只运行指定 case ids，逗号分隔；用于 high-risk targeted 复测",
    )
    parser.add_argument(
        "--case-timeout-seconds",
        type=float,
        default=float(os.environ.get("INSIGHTSQL_EVAL_CASE_TIMEOUT_SECONDS", "0") or 0),
        help="透传给 evaluation.runners.run 的单 case timeout；0 表示禁用",
    )
    parser.add_argument(
        "--abort-after-consecutive-timeouts",
        type=int,
        default=int(
            os.environ.get("INSIGHTSQL_EVAL_ABORT_AFTER_CONSECUTIVE_TIMEOUTS", "3") or 3
        ),
        help=(
            "透传给 evaluation.runners.run：连续多少个 case 超时后中断 shard。"
            " 默认 3（全量评测场景容忍偶发单 case 超时，修复 2026-05-10 损伤 25/183 问题）。"
            " 本地快速验证可设为 1，0/负值为永不中断。"
        ),
    )
    parser.add_argument(
        "--shard-timeout-seconds",
        type=float,
        default=float(os.environ.get("INSIGHTSQL_EVAL_SHARD_TIMEOUT_SECONDS", "0") or 0),
        help="子进程硬超时；到时 kill shard，0 表示禁用",
    )
    parser.add_argument(
        "--stagger", type=float, default=2.0,
        help="分片启动间隔秒数，降低 API 并发冲击（默认 2）",
    )
    args = parser.parse_args()

    if args.backend == "api" and not _dotenv_has_key("INSIGHTSQL_API_KEY"):
        print("[ERROR] 需要 INSIGHTSQL_API_KEY 环境变量（backend=api）", file=sys.stderr)
        return 2

    # ── 1. 预期 case 数 ──────────────────────────────────────────────────
    dataset_meta, loaded_cases = _load_cases(args.dataset)
    requested_case_ids = {item.strip() for item in args.case_ids.split(",") if item.strip()}
    all_cases = _filter_cases_by_id(loaded_cases, requested_case_ids)
    if requested_case_ids:
        found_case_ids = {str(case.get("id") or "").strip() for case in all_cases}
        missing_case_ids = sorted(requested_case_ids - found_case_ids)
        if missing_case_ids:
            print(f"[ERROR] case ids not found: {', '.join(missing_case_ids)}", file=sys.stderr)
            return 2
    expected_total = len(all_cases)
    print(f"[INFO] dataset: {args.dataset.name} ({expected_total} cases)")

    # ── 2. 分片 ──────────────────────────────────────────────────────────
    shard_paths = _split_cases(dataset_meta, all_cases, args.workers, args.tmp_dir)
    shard_outputs = [p.with_suffix(".report.json") for p in shard_paths]
    shard_logs = [p.with_suffix(".log") for p in shard_paths]
    n_shards = len(shard_paths)

    # 清理本次分片的 report / log 文件
    for p in shard_outputs + shard_logs:
        p.unlink(missing_ok=True)

    print(f"[INFO] shards: {n_shards}, workers={args.workers}, stagger={args.stagger}s")
    for i, sp in enumerate(shard_paths):
        _, shard_cases = _load_cases(sp)
        print(f"  shard {i:02d}: {len(shard_cases)} cases → {sp.name}")

    # ── 3. 并行执行（ProcessPoolExecutor + 交错启动） ──────────────────────
    t0 = time.perf_counter()
    results: list[ShardResult] = []

    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = {}
        for i, (sp, op, lp) in enumerate(zip(shard_paths, shard_outputs, shard_logs)):
            # 交错启动：避免同一瞬间 N 个进程同时打 API
            if i > 0:
                time.sleep(args.stagger)
            print(f"[SHARD {sp.name}] starting → {op.name} (log: {lp.name})")
            fut = executor.submit(
                _run_shard, sp, op, lp,
                backend_mode=args.backend,
                max_retries=args.max_retries,
                retry_delay=args.retry_delay,
                case_timeout_seconds=args.case_timeout_seconds or None,
                shard_timeout_seconds=args.shard_timeout_seconds or None,
                abort_after_consecutive_timeouts=args.abort_after_consecutive_timeouts,
            )
            futures[fut] = sp.name

        for fut in as_completed(futures):
            result = fut.result()
            results.append(result)
            status = "OK" if result.returncode == 0 else f"FAIL(rc={result.returncode})"
            retry_info = f" (retried {result.retry_count}x)" if result.retry_count else ""
            print(f"[SHARD {result.shard_name}] {status} in {result.elapsed:.1f}s{retry_info}")

    elapsed = time.perf_counter() - t0
    print(f"\n[INFO] all {n_shards} shards finished in {elapsed:.1f}s")

    # ── 4. 合并 + 完整性校验 ──────────────────────────────────────────────
    actual_count, merge_errors = _merge_reports(
        shard_outputs,
        args.output,
        args.dataset,
        all_cases,
    )

    # 输出摘要
    print(f"\n{'=' * 60}")
    print(f"合并结果: {actual_count}/{expected_total} cases → {args.output}")
    print(f"{'=' * 60}")
    merged_payload = json.loads(args.output.read_text(encoding="utf-8")) if args.output.exists() else {}
    summary = merged_payload.get("summary") if isinstance(merged_payload, dict) else {}
    if isinstance(summary, dict) and summary:
        def metric(key: str) -> float:
            try:
                return float(summary.get(key, 0.0) or 0.0)
            except (TypeError, ValueError):
                return 0.0

        print(
            "核心指标: "
            f"result_e2e={metric('result_end_to_end_accuracy'):.4f}, "
            f"contract_e2e={metric('contract_end_to_end_accuracy'):.4f}, "
            f"baseline_e2e={metric('end_to_end_accuracy'):.4f}, "
            f"sql_result={metric('sql_result_match_rate'):.4f}"
        )

    any_failure = False
    for r in sorted(results, key=lambda x: x.shard_name):
        status = "PASS" if r.returncode == 0 else "FAIL"
        print(f"  {r.shard_name}: {status} | {r.elapsed:.1f}s | log: {r.log_path.name}")
        if r.returncode != 0:
            any_failure = True

    if merge_errors:
        print("\n[ERROR] 合并问题:")
        for err in merge_errors:
            print(f"  - {err}")
        any_failure = True

    if actual_count != expected_total:
        any_failure = True

    # 输出失败分片的日志摘要
    failed_shards = [r for r in results if r.returncode != 0]
    if failed_shards:
        print("\n[ERROR] 失败分片日志（最后 20 行）:")
        for r in failed_shards:
            print(f"\n--- {r.log_path.name} ---")
            if r.log_path.exists():
                lines = r.log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                for line in lines[-20:]:
                    print(f"  {line}")
            else:
                print("  (log file missing)")

    if any_failure:
        print(f"\n[FAIL] 评测未完成 ({actual_count}/{expected_total} cases)")
        return 1

    print(f"\n[PASS] 全量评测完成 ({actual_count} cases)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
