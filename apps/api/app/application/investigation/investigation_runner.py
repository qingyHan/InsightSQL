"""调查编排器：按 playbook 执行「趋势定位 → 分段归因 → 证据门控结论」的调查循环。

编排规则：
- 每一步查询都经过 InvestigationQueryTool（编译 + 安全校验 + 预算）；
- 观测判定全部由 domain ObservationPolicy 的显式阈值规则完成；
- 结论生成前必须通过 Evidence-Gate：必需证据缺失则拒绝给出根因论断（宁可拒答）；
- 报告携带完整证据链（SQL + 绑定参数 + 数据摘要 + 观测结论），全程可回放。
"""

from __future__ import annotations

from datetime import date

from app.application.investigation.playbooks import DecomposeStep, Playbook, TrendStep
from app.application.investigation.query_tool import InvestigationQueryTool
from app.domain.investigation.contracts import (
    EvidenceRecord,
    InvestigationQuestion,
    InvestigationReport,
    RootCauseClaim,
)
from app.domain.investigation.evidence_gate_policy import EvidenceGatePolicy
from app.domain.investigation.observation_policy import (
    ObservationPolicy,
    SegmentShift,
    SegmentShiftResult,
    TrendAnomalyResult,
    TrendPoint,
)
from app.domain.sql.ir import SqlIRFilter, SqlIROrderBy, SqlIRQuery, SqlIRSelectItem

_BUCKET_EXPRESSION = "strftime('%Y-%m', {column})"


class InvestigationRunner:
    """playbook 驱动的调查编排器。"""

    def __init__(
        self,
        *,
        query_tool: InvestigationQueryTool,
        observation_policy: ObservationPolicy | None = None,
        evidence_gate: EvidenceGatePolicy | None = None,
    ) -> None:
        self._query_tool = query_tool
        self._observation = observation_policy or ObservationPolicy()
        self._gate = evidence_gate or EvidenceGatePolicy()

    def run(self, question: InvestigationQuestion, playbook: Playbook) -> InvestigationReport:
        months = _month_buckets(question.analysis_start, question.analysis_end)
        evidence: list[EvidenceRecord] = []
        notes: list[str] = []

        anomaly_months, baseline_months = self._locate_windows(
            question, playbook, months, evidence, notes
        )
        if not anomaly_months:
            return self._build_report(question, playbook, [], evidence, notes)

        inherited_filters: list[tuple[str, str]] = []
        claim_source: tuple[DecomposeStep, SegmentShift] | None = None
        step_shifts: list[tuple[DecomposeStep, SegmentShiftResult]] = []
        for step in playbook.decompose:
            shift_top, shift_result = self._run_decompose_step(
                step,
                anomaly_months,
                baseline_months,
                inherited_filters,
                evidence,
                notes,
            )
            if shift_result is not None:
                step_shifts.append((step, shift_result))
            if shift_top is None:
                continue
            if step.inherit_outlier_filters:
                inherited_filters = list(zip(step.segment_columns, shift_top.segment))
            if step.evidence_id in playbook.required_evidence or claim_source is None:
                claim_source = (step, shift_top)

        claim_source = self._apply_cross_metric_corroboration(
            claim_source, step_shifts, evidence, notes
        )
        claims = self._build_claims(playbook, anomaly_months, claim_source, evidence, notes)
        return self._build_report(question, playbook, claims, evidence, notes)

    def _apply_cross_metric_corroboration(
        self,
        claim_source: tuple[DecomposeStep, SegmentShift] | None,
        step_shifts: list[tuple[DecomposeStep, SegmentShiftResult]],
        evidence: list[EvidenceRecord],
        notes: list[str],
    ) -> tuple[DecomposeStep, SegmentShift] | None:
        """跨指标交叉验证：同一分段空间上多个指标同时越界的分段优先作为归因分段。

        单指标窗口内小基数分段可能出现随机尖刺；被注入的真实根因通常在多个
        相关指标上同步越界。仅当 ≥2 个同分段空间步骤对同一分段给出越界证据时
        才改判，改判后同步重写对应证据记录，保证证据链与结论一致。
        """
        if claim_source is None:
            return None
        claim_step, claim_top = claim_source
        group = [
            (step, result)
            for step, result in step_shifts
            if step.segment_columns == claim_step.segment_columns
        ]
        if len(group) < 2:
            return claim_source
        segment_stats: dict[tuple[str, ...], list[float]] = {}
        for _step, result in group:
            for shift in result.outliers:
                magnitude = (
                    abs(shift.rel_delta) if shift.rel_delta is not None else float("inf")
                )
                stats = segment_stats.setdefault(shift.segment, [0.0, 0.0])
                stats[0] += 1.0
                stats[1] += magnitude
        corroborated = [
            (segment, stats) for segment, stats in segment_stats.items() if stats[0] >= 2
        ]
        if not corroborated:
            return claim_source
        corroborated.sort(key=lambda item: (item[1][0], item[1][1]), reverse=True)
        best_segment = corroborated[0][0]
        if best_segment == claim_top.segment:
            return claim_source
        claim_result = next(result for step, result in group if step is claim_step)
        best_shift = next(
            (shift for shift in claim_result.outliers if shift.segment == best_segment),
            None,
        )
        if best_shift is None:
            return claim_source
        # 主指标优势守卫：佐证只在主指标接近平手时裁决，不得用多个弱尖刺
        # 推翻主指标上的显著优势信号（候选主指标强度须达到榜首的一半以上）。
        top_magnitude = (
            abs(claim_top.rel_delta) if claim_top.rel_delta is not None else float("inf")
        )
        best_magnitude = (
            abs(best_shift.rel_delta) if best_shift.rel_delta is not None else float("inf")
        )
        if best_magnitude < 0.5 * top_magnitude:
            return claim_source
        corroborating_steps = sum(
            1
            for _step, result in group
            if any(shift.segment == best_segment for shift in result.outliers)
        )
        note = (
            f"跨指标交叉验证：{best_shift.label()}在 {corroborating_steps} 个指标上同时越界，"
            f"改判为归因分段（单指标最高尖刺 {claim_top.label()} 无其他指标佐证）"
        )
        notes.append(note)
        for index, record in enumerate(evidence):
            if record.evidence_id == claim_step.evidence_id:
                new_finding = _segment_finding(claim_step, best_shift)
                evidence[index] = EvidenceRecord(
                    evidence_id=record.evidence_id,
                    description=record.description,
                    sql=record.sql,
                    bind_params=record.bind_params,
                    row_count=record.row_count,
                    finding=f"{new_finding}（经跨指标交叉验证确认）",
                    metrics={
                        "baseline_value": round(best_shift.baseline_value, 6),
                        "anomaly_value": round(best_shift.anomaly_value, 6),
                        "segment": list(best_shift.segment),
                        "corroborating_steps": corroborating_steps,
                    },
                )
                break
        return (claim_step, best_shift)

    def _locate_windows(
        self,
        question: InvestigationQuestion,
        playbook: Playbook,
        months: list[str],
        evidence: list[EvidenceRecord],
        notes: list[str],
    ) -> tuple[list[str], list[str]]:
        if playbook.trend is None:
            recent = max(1, playbook.recent_months)
            if len(months) <= recent:
                notes.append("分析窗口过短，无法划分基线与近期窗口")
                return [], []
            notes.append(f"未配置趋势步骤，按最近 {recent} 个月与历史基线对比")
            return months[-recent:], months[:-recent]

        trend = playbook.trend
        result = self._query_tool.run(_trend_query(trend, question))
        points = _trend_points(result.rows, trend, months)
        anomaly = self._observation.detect_trend_anomaly(
            points,
            direction=trend.direction,
            rel_threshold=trend.rel_threshold,
            min_abs_delta=trend.min_abs_delta,
        )
        if not anomaly.detected:
            notes.append(f"{trend.metric_label}未检测到显著{_direction_word(trend.direction)}异常")
            return [], []
        finding = _trend_finding(trend, anomaly)
        evidence.append(
            EvidenceRecord(
                evidence_id=trend.evidence_id,
                description=trend.goal,
                sql=result.sql,
                bind_params=result.bind_params,
                row_count=result.row_count,
                finding=finding,
                metrics={
                    "baseline_value": round(anomaly.baseline_value, 6),
                    "anomaly_value": round(anomaly.anomaly_value, 6),
                    "anomaly_buckets": list(anomaly.anomaly_buckets),
                },
            )
        )
        notes.append(finding)
        return list(anomaly.anomaly_buckets), list(anomaly.baseline_buckets)

    def _run_decompose_step(
        self,
        step: DecomposeStep,
        anomaly_months: list[str],
        baseline_months: list[str],
        inherited_filters: list[tuple[str, str]],
        evidence: list[EvidenceRecord],
        notes: list[str],
    ) -> tuple[SegmentShift | None, SegmentShiftResult | None]:
        baseline_result = self._query_tool.run(
            _decompose_query(step, baseline_months, inherited_filters)
        )
        anomaly_result = self._query_tool.run(
            _decompose_query(step, anomaly_months, inherited_filters)
        )
        baseline_scale = max(1, len(baseline_months))
        anomaly_scale = max(1, len(anomaly_months))
        baseline_segments = _segment_values(baseline_result.rows, step, scale=baseline_scale)
        anomaly_segments = _segment_values(anomaly_result.rows, step, scale=anomaly_scale)
        shift = self._observation.compare_segment_shift(
            baseline_segments,
            anomaly_segments,
            direction=step.direction,
            rel_threshold=step.rel_threshold,
            min_abs_delta=step.min_abs_delta,
        )
        if not shift.outliers:
            notes.append(f"{step.goal}：未发现显著分段位移")
            return None, shift
        top = shift.outliers[0]
        finding = _segment_finding(step, top)
        evidence.append(
            EvidenceRecord(
                evidence_id=step.evidence_id,
                description=step.goal,
                sql=anomaly_result.sql,
                bind_params=anomaly_result.bind_params,
                row_count=anomaly_result.row_count,
                finding=finding,
                metrics={
                    "baseline_value": round(top.baseline_value, 6),
                    "anomaly_value": round(top.anomaly_value, 6),
                    "segment": list(top.segment),
                },
            )
        )
        notes.append(finding)
        if step.stable_evidence_id and shift.stable:
            stable_finding = _stable_finding(step, shift.stable)
            evidence.append(
                EvidenceRecord(
                    evidence_id=step.stable_evidence_id,
                    description=f"{step.goal}（平稳分段对照）",
                    sql=baseline_result.sql,
                    bind_params=baseline_result.bind_params,
                    row_count=baseline_result.row_count,
                    finding=stable_finding,
                    metrics={"stable_segment_count": len(shift.stable)},
                )
            )
            notes.append(stable_finding)
        return top, shift

    def _build_claims(
        self,
        playbook: Playbook,
        anomaly_months: list[str],
        claim_source: tuple[DecomposeStep, SegmentShift] | None,
        evidence: list[EvidenceRecord],
        notes: list[str],
    ) -> list[RootCauseClaim]:
        if claim_source is None:
            notes.append("未定位到显著的分段根因，不给出根因论断")
            return []
        missing = self._gate.missing_required_evidence(list(playbook.required_evidence), evidence)
        if missing:
            notes.append(f"必需证据缺失（{', '.join(missing)}），按证据门禁拒绝给出根因论断")
            return []
        step, top = claim_source
        rel_delta = top.rel_delta
        statement = playbook.conclusion_template.format(
            window="/".join(anomaly_months) if playbook.trend is not None else "近期",
            segment=top.label(),
            metric_label=step.metric_label,
            delta_pct=round(abs(rel_delta) * 100, 1) if rel_delta is not None else "-",
            delta_abs=round(abs(top.abs_delta), 2),
        )
        supported_ids = tuple(record.evidence_id for record in evidence if record.finding.strip())
        confidence = 0.9 if not missing else 0.6
        return [
            RootCauseClaim(
                claim_id=f"{playbook.playbook_id}:root_cause",
                statement=statement,
                evidence_ids=supported_ids,
                confidence=confidence,
            )
        ]

    def _build_report(
        self,
        question: InvestigationQuestion,
        playbook: Playbook,
        claims: list[RootCauseClaim],
        evidence: list[EvidenceRecord],
        notes: list[str],
    ) -> InvestigationReport:
        accepted_claims, violations = self._gate.enforce(claims, evidence)
        return InvestigationReport(
            question=question,
            playbook_id=playbook.playbook_id,
            claims=tuple(accepted_claims),
            evidence=tuple(evidence),
            narrative="；".join(notes),
            query_count=self._query_tool.query_count,
            gate_violations=tuple(violations),
        )


def _month_buckets(start: str, end: str) -> list[str]:
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    buckets: list[str] = []
    cursor = date(start_date.year, start_date.month, 1)
    while cursor < end_date:
        buckets.append(cursor.strftime("%Y-%m"))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return buckets


def _direction_word(direction: str) -> str:
    return "上升" if direction == "rise" else "下降"


def _trend_query(trend: TrendStep, question: InvestigationQuestion) -> SqlIRQuery:
    bucket_expression = _BUCKET_EXPRESSION.format(column=trend.time_column)
    select_items = [
        SqlIRSelectItem(expression=bucket_expression, alias="bucket"),
        SqlIRSelectItem(expression=trend.numerator.expression, alias=trend.numerator.alias),
    ]
    if trend.denominator is not None:
        select_items.append(
            SqlIRSelectItem(
                expression=trend.denominator.expression, alias=trend.denominator.alias
            )
        )
    return SqlIRQuery(
        source_table=trend.source_table,
        select=select_items,
        filters=[
            SqlIRFilter(
                expression=f"{trend.time_column} >= :analysis_start",
                params={"analysis_start": question.analysis_start},
            ),
            SqlIRFilter(
                expression=f"{trend.time_column} < :analysis_end",
                params={"analysis_end": question.analysis_end},
            ),
        ],
        group_by=[bucket_expression],
        order_by=[SqlIROrderBy(expression=bucket_expression, direction="ASC")],
    )


def _trend_points(
    rows: list[dict[str, object]],
    trend: TrendStep,
    months: list[str],
) -> list[TrendPoint]:
    observed: dict[str, TrendPoint] = {}
    for row in rows:
        bucket = str(row.get("bucket") or "")
        if not bucket:
            continue
        numerator = _as_float(row.get(trend.numerator.alias))
        denominator = (
            _as_float(row.get(trend.denominator.alias)) if trend.denominator is not None else None
        )
        observed[bucket] = TrendPoint(bucket=bucket, numerator=numerator, denominator=denominator)
    if trend.denominator is not None:
        return [observed[bucket] for bucket in months if bucket in observed]
    return [
        observed.get(bucket, TrendPoint(bucket=bucket, numerator=0.0)) for bucket in months
    ]


def _decompose_query(
    step: DecomposeStep,
    months: list[str],
    inherited_filters: list[tuple[str, str]],
) -> SqlIRQuery:
    bucket_expression = _BUCKET_EXPRESSION.format(column=step.time_column)
    month_params = {f"month_{index}": bucket for index, bucket in enumerate(months)}
    month_placeholders = ", ".join(f":{name}" for name in month_params)
    filters = [
        SqlIRFilter(
            expression=f"{bucket_expression} IN ({month_placeholders})",
            params=dict(month_params),
        )
    ]
    for index, (column, value) in enumerate(inherited_filters):
        filters.append(
            SqlIRFilter(
                expression=f"{column} = :segment_{index}",
                params={f"segment_{index}": value},
            )
        )
    select_items = [
        SqlIRSelectItem(expression=column, alias=None) for column in step.segment_columns
    ]
    select_items.append(
        SqlIRSelectItem(expression=step.numerator.expression, alias=step.numerator.alias)
    )
    if step.denominator is not None:
        select_items.append(
            SqlIRSelectItem(expression=step.denominator.expression, alias=step.denominator.alias)
        )
    return SqlIRQuery(
        source_table=step.source_table,
        select=select_items,
        filters=filters,
        group_by=list(step.segment_columns),
    )


def _segment_values(
    rows: list[dict[str, object]],
    step: DecomposeStep,
    *,
    scale: int,
) -> dict[tuple[str, ...], float]:
    values: dict[tuple[str, ...], float] = {}
    for row in rows:
        segment = tuple(str(row.get(column) or "") for column in step.segment_columns)
        numerator = _as_float(row.get(step.numerator.alias))
        if step.denominator is not None:
            denominator = _as_float(row.get(step.denominator.alias))
            values[segment] = numerator / denominator if denominator else 0.0
        else:
            values[segment] = numerator / scale
    return values


def _trend_finding(trend: TrendStep, anomaly: TrendAnomalyResult) -> str:
    direction_word = _direction_word(trend.direction)
    buckets = "/".join(anomaly.anomaly_buckets)
    relative_change = anomaly.relative_change
    if relative_change is not None:
        magnitude = f"{direction_word}约 {abs(relative_change) * 100:.1f}%"
    else:
        magnitude = f"{direction_word}约 {abs(anomaly.anomaly_value - anomaly.baseline_value):.2f}"
    return (
        f"{trend.metric_label}在 {buckets} 相对基线明显{direction_word}"
        f"（基线 {anomaly.baseline_value:.4f} → 异常 {anomaly.anomaly_value:.4f}，{magnitude}）"
    )


def _segment_finding(step: DecomposeStep, top: SegmentShift) -> str:
    direction_word = _direction_word(step.direction)
    rel_delta = top.rel_delta
    if rel_delta is not None:
        magnitude = f"{direction_word}约 {abs(rel_delta) * 100:.1f}%"
    else:
        magnitude = f"{direction_word}约 {abs(top.abs_delta):.2f}"
    return (
        f"{top.label()}的{step.metric_label}由基线 {top.baseline_value:.2f} "
        f"变为 {top.anomaly_value:.2f}（{magnitude}）"
    )


def _stable_finding(step: DecomposeStep, stable: tuple[SegmentShift, ...]) -> str:
    max_shift = 0.0
    for shift in stable:
        rel_delta = shift.rel_delta
        if rel_delta is not None:
            max_shift = max(max_shift, abs(rel_delta))
    return (
        f"其余 {len(stable)} 个分段的{step.metric_label}保持稳定"
        f"（最大偏移约 {max_shift * 100:.1f}%）"
    )


def _as_float(value: object) -> float:
    if value is None:
        return 0.0
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        return 0.0
