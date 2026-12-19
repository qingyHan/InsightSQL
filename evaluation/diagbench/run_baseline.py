"""DiagBench 对抗基线运行器：前沿模型直连数据的通用分析基线。

评测协议中的"通用基线"：给前沿模型场景公开视图（问题 + 分析窗口）、三个宽视图的
schema 与一个只读 SQL 工具循环（与参考实现相同的查询预算），模型自主调查并输出
根因结论与证据要点；产出与参考实现同构的 InvestigationReport，用同一个四维评分器
打分，与参考实现成绩同表对比得出 Δ。

公平性与安全边界：
- 基线与参考实现拿到完全相同的场景公开视图，注入参数与标准答案保密；
- 数据库以 SQLite 只读模式（mode=ro）打开，另加 SELECT 单语句白名单双保险；
- 查询预算与参考实现一致（12 次）；预算耗尽后强制要求输出最终结论。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[2]
for _candidate in (_ROOT, _ROOT / "apps" / "api"):
    if str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))

from app.domain.investigation.contracts import (  # noqa: E402
    EvidenceRecord,
    InvestigationQuestion,
    InvestigationReport,
    RootCauseClaim,
)
from evaluation.diagbench.run_diagbench import ensure_demo_sqlite  # noqa: E402
from evaluation.diagbench.scenario_loader import (  # noqa: E402
    DiagBenchScenario,
    load_scenarios,
)
from evaluation.diagbench.scoring import (  # noqa: E402
    DiagBenchScorer,
    ScenarioScore,
    aggregate_scores,
)

_DEFAULT_REPORT_JSON = _ROOT / "modeling" / "reports" / "diagbench-baseline-latest.json"
_DEFAULT_REPORT_MD = _ROOT / "modeling" / "reports" / "diagbench-baseline-latest.md"
_REFERENCE_REPORT_JSON = _ROOT / "modeling" / "reports" / "diagbench-latest.json"

_MAX_QUERIES = 12
_MAX_MODEL_CALLS = 18
_MAX_RESULT_ROWS = 25
_MAX_CELL_CHARS = 40

_BASELINE_VIEWS = (
    "vw_sales_order_item_enriched",
    "vw_refund_enriched",
    "vw_inventory_snapshot_enriched",
)

_SYSTEM_PROMPT = (
    "你是资深经营数据分析师。你要通过只读 SQLite 数据库调查一个经营异常问题，"
    "找出具体根因（定位到具体分段，如品类×区域/渠道，并说明变化方向与幅度）。\n"
    "交互协议：每轮你只输出一个 JSON 对象，二选一：\n"
    '1. {"action": "sql", "query": "SELECT ..."} —— 执行一条只读查询；\n'
    '2. {"action": "final", "statement": "一句话根因结论（必须包含具体分段名称与方向）", '
    '"findings": ["证据要点1（含具体数字）", "证据要点2"]} —— 给出最终结论。\n'
    f"规则：最多 {_MAX_QUERIES} 次查询；只允许单条 SELECT（无分号、无写操作）；"
    "SQLite 日期用 strftime 处理；除 JSON 外不要输出任何文字。"
)


class ReadOnlySqliteExecutor:
    """只读 SQLite 执行器：mode=ro 硬只读 + SELECT 单语句白名单。"""

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path

    def execute(self, sql: str) -> tuple[list[str], list[tuple[Any, ...]]]:
        normalized = sql.strip().rstrip(";").strip()
        upper = normalized.upper()
        if not (upper.startswith("SELECT") or upper.startswith("WITH")):
            raise ValueError("仅允许 SELECT/WITH 只读查询")
        if ";" in normalized:
            raise ValueError("仅允许单条查询")
        connection = sqlite3.connect(f"file:{self._database_path}?mode=ro", uri=True)
        try:
            cursor = connection.execute(normalized)
            columns = [item[0] for item in cursor.description or []]
            rows = cursor.fetchmany(_MAX_RESULT_ROWS + 1)
            return columns, rows
        finally:
            connection.close()


def build_schema_description(database_path: Path) -> str:
    connection = sqlite3.connect(f"file:{database_path}?mode=ro", uri=True)
    try:
        blocks: list[str] = []
        for view in _BASELINE_VIEWS:
            cursor = connection.execute(f"PRAGMA table_info({view})")
            columns = [f"{row[1]}({row[2]})" for row in cursor.fetchall()]
            blocks.append(f"- {view}: {', '.join(columns)}")
        return "可用视图（只读）：\n" + "\n".join(blocks)
    finally:
        connection.close()


def extract_json_object(text: str) -> dict[str, Any] | None:
    """从模型输出中提取第一个完整 JSON 对象（容忍代码块与前后杂讯）。"""
    start = text.find("{")
    while start != -1:
        depth = 0
        for index in range(start, len(text)):
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start : index + 1]
                    try:
                        payload = json.loads(candidate)
                    except json.JSONDecodeError:
                        break
                    if isinstance(payload, dict):
                        return payload
                    break
        start = text.find("{", start + 1)
    return None


def format_result(columns: list[str], rows: list[tuple[Any, ...]]) -> str:
    truncated = len(rows) > _MAX_RESULT_ROWS
    rows = rows[:_MAX_RESULT_ROWS]

    def cell(value: Any) -> str:
        text = "" if value is None else str(value)
        return text[:_MAX_CELL_CHARS]

    lines = [" | ".join(columns)]
    for row in rows:
        lines.append(" | ".join(cell(value) for value in row))
    if truncated:
        lines.append(f"...（仅显示前 {_MAX_RESULT_ROWS} 行）")
    return "\n".join(lines)


def build_baseline_report(
    scenario: DiagBenchScenario,
    statement: str,
    findings: list[str],
    query_count: int,
) -> InvestigationReport:
    evidence = tuple(
        EvidenceRecord(
            evidence_id=f"baseline_finding_{index}",
            description="基线模型自述证据要点",
            sql="",
            bind_params={},
            row_count=0,
            finding=finding,
        )
        for index, finding in enumerate(findings)
        if finding.strip()
    )
    claims: tuple[RootCauseClaim, ...] = ()
    if statement.strip():
        claims = (
            RootCauseClaim(
                claim_id="baseline:root_cause",
                statement=statement.strip(),
                evidence_ids=tuple(record.evidence_id for record in evidence),
                confidence=0.5,
            ),
        )
    return InvestigationReport(
        question=InvestigationQuestion(
            text=scenario.public.question,
            analysis_start=scenario.public.analysis_start,
            analysis_end=scenario.public.analysis_end,
        ),
        playbook_id="baseline_llm_direct",
        claims=claims,
        evidence=evidence,
        narrative="",
        query_count=query_count,
    )


async def run_baseline_scenario(
    scenario: DiagBenchScenario,
    executor: ReadOnlySqliteExecutor,
    schema_description: str,
) -> tuple[InvestigationReport, list[dict[str, str]]]:
    from app.infrastructure.llm.provider import LLMProviderService
    from app.infrastructure.llm.routing import ModelRoutingService

    routing = ModelRoutingService()
    decision = routing.choose("diagbench_baseline", route_score=10)
    provider = LLMProviderService()

    transcript: list[dict[str, str]] = []
    query_count = 0
    parse_failures = 0
    task_brief = (
        f"调查问题：{scenario.public.question}\n"
        f"分析时间窗：{scenario.public.analysis_start} ~ {scenario.public.analysis_end}\n"
        f"{schema_description}"
    )

    for _call_index in range(_MAX_MODEL_CALLS):
        user_prompt = task_brief + "\n\n" + _render_transcript(transcript) + "\n请输出下一个 JSON。"
        response = None
        for attempt in range(3):
            try:
                response = await provider.generate(
                    decision,
                    system_prompt=_SYSTEM_PROMPT,
                    user_prompt=user_prompt,
                )
                break
            except Exception as exc:  # noqa: BLE001 - 网络/超时按重试处理，重试耗尽则降级
                if attempt == 2:
                    transcript.append(
                        {
                            "role": "system",
                            "content": f"模型调用连续失败（{type(exc).__name__}），场景中止。",
                        }
                    )
                await asyncio.sleep(2 * (attempt + 1))
        if response is None:
            break
        payload = extract_json_object(response.content)
        if payload is None:
            parse_failures += 1
            transcript.append(
                {"role": "system", "content": "上一条输出不是合法 JSON，请重新输出。"}
            )
            if parse_failures >= 3:
                break
            continue
        action = str(payload.get("action") or "").strip().lower()
        if action == "final":
            statement = str(payload.get("statement") or "")
            findings = [str(item) for item in payload.get("findings") or []]
            transcript.append({"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)})
            return (
                build_baseline_report(scenario, statement, findings, query_count),
                transcript,
            )
        if action == "sql":
            query = str(payload.get("query") or "")
            transcript.append({"role": "assistant", "content": json.dumps(payload, ensure_ascii=False)})
            if query_count >= _MAX_QUERIES:
                transcript.append(
                    {"role": "system", "content": "查询预算已用尽，请立即输出 final JSON。"}
                )
                continue
            try:
                columns, rows = executor.execute(query)
                result_text = format_result(columns, rows)
            except Exception as exc:  # noqa: BLE001 - 把执行错误原样反馈给模型
                result_text = f"查询错误：{exc}"
            query_count += 1
            transcript.append({"role": "system", "content": f"查询结果：\n{result_text}"})
            continue
        transcript.append(
            {"role": "system", "content": "action 只能是 sql 或 final，请重新输出。"}
        )
    return build_baseline_report(scenario, "", [], query_count), transcript


def _render_transcript(transcript: list[dict[str, str]]) -> str:
    if not transcript:
        return "（尚无调查记录）"
    lines = ["调查记录："]
    for entry in transcript:
        prefix = "你" if entry["role"] == "assistant" else "系统"
        lines.append(f"[{prefix}] {entry['content']}")
    return "\n".join(lines)


async def run_baseline(
    *,
    manifest_path: Path | None = None,
    force_rebuild: bool = False,
) -> dict[str, Any]:
    database_path = ensure_demo_sqlite(force_rebuild=force_rebuild)
    executor = ReadOnlySqliteExecutor(database_path)
    schema_description = build_schema_description(database_path)
    scorer = DiagBenchScorer()
    scores: list[ScenarioScore] = []
    details: list[dict[str, Any]] = []
    for scenario in load_scenarios(manifest_path):
        report, transcript = await run_baseline_scenario(scenario, executor, schema_description)
        score = scorer.score(report, scenario.ground_truth)
        scores.append(score)
        details.append(
            {
                "scenario_id": scenario.public.scenario_id,
                "difficulty": scenario.public.difficulty,
                "question": scenario.public.question,
                "claims": [
                    {"statement": claim.statement, "evidence_ids": list(claim.evidence_ids)}
                    for claim in report.claims
                ],
                "findings": [record.finding for record in report.evidence],
                "query_count": report.query_count,
                "score": score.as_dict(),
                "transcript": transcript,
            }
        )
    return {
        "benchmark": "InsightSQL-DiagBench",
        "version": "0.1",
        "system_under_test": "baseline_llm_direct(qwen-remote,readonly-sql-loop)",
        "protocol_note": "基线仅接收场景公开视图与 schema；注入参数与标准答案保密；只读 SQL、同查询预算。",
        "summary": aggregate_scores(scores),
        "scenarios": details,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    reference_summary = _load_reference_summary()
    lines = [
        "# InsightSQL-DiagBench 对抗基线成绩",
        "",
        f"- 被测系统: `{payload['system_under_test']}`",
        f"- 协议: {payload['protocol_note']}",
        "",
        "## 基线 vs 参考实现",
        "",
        "| 指标 | 通用基线 | 参考实现 | Δ（参考-基线） |",
        "|---|---:|---:|---:|",
    ]
    metric_labels = [
        ("diagnosis_accuracy", "诊断正确率"),
        ("avg_evidence_completeness", "证据完备率"),
        ("overall_hallucination_rate", "根因幻觉率"),
        ("avg_query_count", "平均查询次数"),
    ]
    for key, label in metric_labels:
        baseline_value = summary.get(key)
        reference_value = reference_summary.get(key) if reference_summary else None
        delta = (
            round(reference_value - baseline_value, 4)
            if isinstance(baseline_value, int | float) and isinstance(reference_value, int | float)
            else "-"
        )
        lines.append(f"| {label} | {baseline_value} | {reference_value} | {delta} |")
    lines.extend(["", "## 分场景成绩", ""])
    lines.append("| 场景 | 难度 | 诊断正确 | 证据完备率 | 幻觉率 | 查询次数 |")
    lines.append("|---|---|---|---:|---:|---:|")
    for detail in payload["scenarios"]:
        score = detail["score"]
        lines.append(
            f"| `{detail['scenario_id']}` | {detail['difficulty']} "
            f"| {'✅' if score['diagnosis_correct'] else '❌'} "
            f"| {score['evidence_completeness']} | {score['hallucination_rate']} "
            f"| {score['query_count']} |"
        )
    lines.extend(["", "## 基线结论原文", ""])
    for detail in payload["scenarios"]:
        lines.append(f"### `{detail['scenario_id']}`")
        if detail["claims"]:
            for claim in detail["claims"]:
                lines.append(f"- 结论: {claim['statement']}")
        else:
            lines.append("- 结论: 无（未给出最终结论）")
        for finding in detail["findings"]:
            lines.append(f"  - 证据要点: {finding}")
        lines.append("")
    return "\n".join(lines)


def _load_reference_summary() -> dict[str, Any] | None:
    if not _REFERENCE_REPORT_JSON.exists():
        return None
    payload = json.loads(_REFERENCE_REPORT_JSON.read_text(encoding="utf-8"))
    summary = payload.get("summary")
    return summary if isinstance(summary, dict) else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the DiagBench adversarial baseline.")
    parser.add_argument("--manifest", default=None)
    parser.add_argument("--output-json", default=str(_DEFAULT_REPORT_JSON))
    parser.add_argument("--output-md", default=str(_DEFAULT_REPORT_MD))
    parser.add_argument("--force-rebuild", action="store_true")
    args = parser.parse_args()

    payload = asyncio.run(
        run_baseline(
            manifest_path=Path(args.manifest) if args.manifest else None,
            force_rebuild=args.force_rebuild,
        )
    )
    output_json = Path(args.output_json)
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(args.output_md).write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
