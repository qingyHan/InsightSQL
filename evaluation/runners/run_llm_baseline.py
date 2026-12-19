"""LLM 模式评测入口脚本。

直接读取 .env 中已配置的 LLM 后端（INSIGHTSQL_LLM_BACKEND），
自动运行 LLM vs heuristic 对比评测。

用法（Windows PowerShell）：
    PYTHONPATH=apps/api:. apps/api/.venv/bin/python -m evaluation.runners.run_llm_baseline
    PYTHONPATH=apps/api:. apps/api/.venv/bin/python -m evaluation.runners.run_llm_baseline

    # 跳过 heuristic 基线（已有报告时）
    PYTHONPATH=apps/api:. apps/api/.venv/bin/python -m evaluation.runners.run_llm_baseline --skip-heuristic

    # 指定数据集
    PYTHONPATH=apps/api:. apps/api/.venv/bin/python -m evaluation.runners.run_llm_baseline --dataset configs\\evaluation\\sme_suite.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = ROOT / "evaluation" / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_DATASET = ROOT / "configs" / "evaluation" / "sme_suite.json"


def _load_dotenv_llm_backend() -> str:
    """从 .env 文件读取 INSIGHTSQL_LLM_BACKEND 配置。"""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return "api"
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == "INSIGHTSQL_LLM_BACKEND":
            return value.strip()
    return "api"


def _load_dotenv(env: dict[str, str]) -> dict[str, str]:
    """从 .env 加载所有 INSIGHTSQL_ 配置到 env dict 中（不覆盖已有值）。"""
    env_path = ROOT / ".env"
    if not env_path.exists():
        return env
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if key.startswith("INSIGHTSQL_") and key not in env:
            env[key] = value
    return env


def _run_with_backend(backend: str, dataset: Path, tag: str) -> dict:
    """以指定 LLM 后端运行评测。"""
    env = os.environ.copy()
    _load_dotenv(env)  # 加载 .env 中的 API 配置
    env["INSIGHTSQL_EVAL_LLM_BACKEND"] = backend

    output_path = REPORTS_DIR / f"llm-baseline-{tag}-latest.json"
    cmd = [
        sys.executable,
        "-m",
        "evaluation.runners.run",
        "--dataset",
        str(dataset),
        "--output",
        str(output_path),
    ]
    print(f"\n{'=' * 60}")
    print(f"运行评测: backend={backend}")
    print(
        f"数据集: {dataset.name} ({sum(1 for _ in json.loads(dataset.read_text(encoding='utf-8')))} cases)"
    )
    print(f"输出: {output_path.name}")
    print(f"{'=' * 60}\n")

    env["PYTHONPATH"] = f"{ROOT / 'apps' / 'api'}{os.pathsep}{ROOT}" + (
        f"{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else ""
    )
    result = subprocess.run(cmd, cwd=str(ROOT), env=env, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ERROR] {tag} 评测失败:")
        stderr = result.stderr[-2000:] if len(result.stderr) > 2000 else result.stderr
        print(stderr)
        return {"error": stderr[-500:], "tag": tag, "backend": backend}

    if output_path.exists():
        report = json.loads(output_path.read_text(encoding="utf-8"))
        summary = report.get("summary", {})
        print(f"[OK] {tag} 评测完成")
        print(f"  completed_rate:      {summary.get('completed_rate', 'N/A')}")
        print(f"  intent_accuracy:     {summary.get('intent_accuracy', 'N/A')}")
        print(f"  metric_accuracy:     {summary.get('metric_accuracy', 'N/A')}")
        print(f"  fallback_case_rate:  {summary.get('fallback_case_rate', 'N/A')}")
        print(f"  repair_activation:   {summary.get('repair_activation_rate', 'N/A')}")
        return report
    return {"error": "output not found", "tag": tag}


def _extract_key_metrics(report: dict) -> dict:
    """提取关键对比指标。"""
    s = report.get("summary", {})
    return {
        "case_count": s.get("case_count", 0),
        "completed_rate": s.get("completed_rate", 0),
        "intent_accuracy": s.get("intent_accuracy", 0),
        "metric_accuracy": s.get("metric_accuracy", 0),
        "dimension_accuracy": s.get("dimension_accuracy", 0),
        "strategy_accuracy": s.get("strategy_accuracy", 0),
        "execution_success_rate": s.get("execution_success_rate", 0),
        "sql_result_match_rate": s.get("sql_result_match_rate", 0),
        "repair_activation_rate": s.get("repair_activation_rate", 0),
        "fallback_case_rate": s.get("fallback_case_rate", 0),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM vs heuristic 对比评测")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET), help="评测数据集路径")
    parser.add_argument("--skip-heuristic", action="store_true", help="跳过 heuristic 基线")
    args = parser.parse_args()
    dataset = Path(args.dataset)

    if not dataset.exists():
        print(f"[ERROR] 数据集不存在: {dataset}")
        sys.exit(1)

    # 自动从 .env 读取 LLM 后端配置
    llm_backend = _load_dotenv_llm_backend()
    print(f"[INFO] 从 .env 读取 LLM 后端: {llm_backend}")

    # 1. LLM 模式评测
    llm_report = _run_with_backend(llm_backend, dataset, "llm")

    # 2. Heuristic 基线
    if args.skip_heuristic:
        heuristic_path = REPORTS_DIR / "llm-baseline-heuristic-latest.json"
        if heuristic_path.exists():
            heuristic_report = json.loads(heuristic_path.read_text(encoding="utf-8"))
            print("\n[INFO] 复用已有 heuristic 基线")
        else:
            heuristic_report = _run_with_backend("heuristic", dataset, "heuristic")
    else:
        heuristic_report = _run_with_backend("heuristic", dataset, "heuristic")

    # 3. 对比报告
    if "error" not in llm_report and "error" not in heuristic_report:
        h = _extract_key_metrics(heuristic_report)
        llm_metrics = _extract_key_metrics(llm_report)

        print(f"\n{'=' * 60}")
        print(f"LLM ({llm_backend}) vs Heuristic 对比")
        print(f"{'=' * 60}")
        print(f"  {'指标':<28s}  {'Heuristic':>10s}  {'LLM':>10s}  {'Delta':>10s}")
        print(f"  {'-' * 28}  {'-' * 10}  {'-' * 10}  {'-' * 10}")

        comparison = {}
        for key in h:
            hv, lv = h[key], llm_metrics[key]
            delta = (
                round(lv - hv, 4)
                if isinstance(hv, (int, float)) and isinstance(lv, (int, float))
                else None
            )
            comparison[key] = {"heuristic": hv, "llm": lv, "delta": delta}
            ds = f"{delta:+.4f}" if delta is not None else "N/A"
            print(f"  {key:<28s}  {str(hv):>10s}  {str(lv):>10s}  {ds:>10s}")

        output = REPORTS_DIR / "llm-vs-heuristic-latest.json"
        output.write_text(
            json.dumps(
                {
                    "llm_backend": llm_backend,
                    "dataset": dataset.name,
                    "comparison": comparison,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\n对比报告: {output}")
    else:
        print("\n[WARN] 部分评测失败")


if __name__ == "__main__":
    main()
