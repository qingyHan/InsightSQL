from __future__ import annotations

import math
from typing import cast

from app.application.insight.llm_candidate import InsightLLMCandidateParser
from app.application.llm.few_shot import FewShotService
from app.application.llm.stage_runner import LLMStageRunner
from app.core.config import get_settings
from app.domain.result.insight_evidence_policy import InsightEvidencePolicy
from app.infrastructure.llm.data_policy import LLMDataPolicyService
from app.infrastructure.llm.runtime import LLMService
from app.models.enums import EvidenceLevel
from app.models.query_contracts import (
    StructuredQueryRequest,
)
from app.models.result_schemas import (
    ExecutionResult,
    InsightItem,
    InsightReport,
)


class InsightService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.llm_service = LLMService()
        self.llm_stage_runner = LLMStageRunner(self.llm_service)
        self.llm_candidate_parser = InsightLLMCandidateParser()
        self.few_shot_service = FewShotService()
        self.data_policy_service = LLMDataPolicyService()
        self.evidence_policy = InsightEvidencePolicy()

    async def build_followup(
        self,
        result: ExecutionResult,
        request: StructuredQueryRequest,
        prior_report: InsightReport,
    ) -> tuple[InsightReport, dict[str, object]]:
        """Multi-round insight: generate delta insights from prior context."""
        report, trace = await self.build(result, request)
        delta_items = self._build_followup_deltas(prior_report, report)
        if delta_items:
            report.reasons.extend(delta_items)
            trace["followup_delta_count"] = len(delta_items)
        trace["is_followup"] = True
        trace["prior_summary"] = prior_report.summary
        return report, trace

    def _build_followup_deltas(
        self, prior: InsightReport, current: InsightReport
    ) -> list[InsightItem]:
        delta_items: list[InsightItem] = []
        prior_anomaly_stmts = {item.statement for item in prior.anomalies}
        current_anomaly_stmts = {item.statement for item in current.anomalies}
        new_anomalies = current_anomaly_stmts - prior_anomaly_stmts
        resolved_anomalies = prior_anomaly_stmts - current_anomaly_stmts
        if new_anomalies:
            delta_items.append(
                InsightItem(
                    level=self._derive_evidence_level(0.82),
                    statement=f"New {len(new_anomalies)} anomalies vs prior round.",
                    evidence_refs=["report:current_state"],
                    confidence=0.82,
                    actionability=True,
                )
            )
        if resolved_anomalies:
            delta_items.append(
                InsightItem(
                    level=self._derive_evidence_level(0.78),
                    statement=f"{len(resolved_anomalies)} prior anomalies resolved.",
                    evidence_refs=["report:current_state"],
                    confidence=0.78,
                )
            )
        prior_suggestions = [i for i in prior.suggestions if i.actionability]
        if prior_suggestions and not current.suggestions:
            delta_items.append(
                InsightItem(
                    level=self._derive_evidence_level(0.72),
                    statement="Prior actionable suggestions lack new data support.",
                    evidence_refs=["report:current_state"],
                    confidence=0.72,
                    actionability=True,
                )
            )
        return delta_items

    async def build(
        self, result: ExecutionResult, request: StructuredQueryRequest
    ) -> tuple[InsightReport, dict[str, object]]:
        report = InsightReport(summary="系统已基于查询结果生成结构化洞察。")

        if result.datasets:
            main_dataset = result.datasets[0]
            row_count = main_dataset.row_count
            dataset_confidence = min(0.99, 0.7 + row_count * 0.005) if row_count > 0 else 0.3
            dataset_level = self._derive_evidence_level(dataset_confidence)
            report.current_state.append(
                InsightItem(
                    level=dataset_level,
                    statement=f"主查询返回 {row_count} 行结果，可直接用于后续分析。",
                    evidence_refs=[f"dataset:{main_dataset.step_id}"],
                    confidence=dataset_confidence,
                )
            )
            if main_dataset.rows and len(main_dataset.columns) >= 2:
                top_row = main_dataset.rows[0]
                first_dimension = main_dataset.columns[0]
                metric_field = self._select_primary_numeric_field(main_dataset)
                if metric_field is not None:
                    metric_values = self._collect_numeric_series(main_dataset.rows, metric_field)
                    is_statistical_outlier = False
                    outlier_z_score = 0.0
                    if len(metric_values) >= 5:
                        sorted_vals = sorted(metric_values)
                        n = len(sorted_vals)
                        q1_pos = 0.25 * (n - 1)
                        q3_pos = 0.75 * (n - 1)
                        q1 = sorted_vals[int(q1_pos)] + (q1_pos % 1) * (
                            sorted_vals[min(int(q1_pos) + 1, n - 1)] - sorted_vals[int(q1_pos)]
                        )
                        q3 = sorted_vals[int(q3_pos)] + (q3_pos % 1) * (
                            sorted_vals[min(int(q3_pos) + 1, n - 1)] - sorted_vals[int(q3_pos)]
                        )
                        iqr = q3 - q1
                        top_value = self._coerce_finite_float(top_row.get(metric_field))
                        if iqr > 0 and top_value is not None:
                            outlier_z_score = (top_value - q3) / iqr
                            is_statistical_outlier = outlier_z_score > 1.5

                    anomaly_confidence = (
                        min(0.95, 0.5 + row_count * 0.01) if row_count >= 3 else 0.45
                    )
                    leading_value = self._display_value(top_row.get(first_dimension))
                    if is_statistical_outlier:
                        anomaly_confidence = min(0.97, anomaly_confidence + 0.1)
                        statement = (
                            f"当前结果中 {leading_value} 在 {metric_field} 上统计显著偏高"
                            f"（IQR 偏离 {outlier_z_score:.1f} 倍）。"
                        )
                    else:
                        statement = f"当前结果中 {leading_value} 在 {metric_field} 上表现最显著。"

                    report.anomalies.append(
                        InsightItem(
                            level=self._derive_evidence_level(anomaly_confidence),
                            statement=statement,
                            evidence_refs=[f"dataset:{main_dataset.step_id}:row:0"],
                            confidence=anomaly_confidence,
                            actionability=is_statistical_outlier,
                        )
                    )

        comparison_delta = self._coerce_finite_float(result.derived_metrics.get("comparison_delta"))
        if comparison_delta is not None:
            ratio = result.derived_metrics.get("comparison_ratio")
            ratio_text = f"，相对变化 {ratio:.2%}" if isinstance(ratio, (int, float)) else ""
            report.comparison.append(
                InsightItem(
                    level=self._derive_evidence_level(0.92),
                    statement=f"当期相比对比基线变化 {comparison_delta:+.2f}{ratio_text}。",
                    evidence_refs=["derived:comparison_delta"],
                    confidence=0.92,
                )
            )
            if comparison_delta < 0:
                report.suggestions.append(
                    InsightItem(
                        level=self._derive_evidence_level(0.68),
                        statement="建议优先复核主要贡献维度，并结合库存、渠道或客群做二次下钻。",
                        evidence_refs=["derived:comparison_delta"],
                        confidence=0.68,
                        actionability=True,
                    )
                )

        comparison_metric_deltas = result.derived_metrics.get("comparison_metric_deltas")
        if isinstance(comparison_metric_deltas, dict) and comparison_metric_deltas:
            numeric_metric_deltas = self._coerce_numeric_mapping(comparison_metric_deltas)
            if not numeric_metric_deltas:
                numeric_metric_deltas = {}
        else:
            numeric_metric_deltas = {}
        if numeric_metric_deltas:
            top_metric_name, top_metric_delta = max(
                numeric_metric_deltas.items(),
                key=lambda item: abs(item[1]),
            )
            metric_ratio = None
            comparison_metric_ratios = result.derived_metrics.get("comparison_metric_ratios")
            if isinstance(comparison_metric_ratios, dict):
                metric_ratio = comparison_metric_ratios.get(top_metric_name)
            ratio_text = (
                f"，相对变化 {metric_ratio:.2%}" if isinstance(metric_ratio, (int, float)) else ""
            )
            report.comparison.append(
                InsightItem(
                    level=self._derive_evidence_level(0.9),
                    statement=f"多指标对比中，{top_metric_name} 的总量变化最显著，变化值为 {top_metric_delta:.2f}{ratio_text}。",
                    evidence_refs=["derived:comparison_metric_deltas"],
                    confidence=0.9,
                )
            )

            comparable_metric_deltas = {
                name: delta for name, delta in numeric_metric_deltas.items() if delta != 0
            }
            if len(comparable_metric_deltas) >= 2 and top_metric_delta != 0:
                top_direction = 1 if top_metric_delta > 0 else -1
                same_direction_metrics = [
                    name
                    for name, delta in comparable_metric_deltas.items()
                    if name != top_metric_name and (1 if delta > 0 else -1) == top_direction
                ]
                opposite_metrics = [
                    name
                    for name, delta in comparable_metric_deltas.items()
                    if name != top_metric_name and (1 if delta > 0 else -1) != top_direction
                ]
                if same_direction_metrics:
                    confidence = min(0.95, 0.8 + len(same_direction_metrics) * 0.03)
                    report.reasons.append(
                        InsightItem(
                            level=self._derive_evidence_level(confidence),
                            statement=(
                                f"{top_metric_name} 的变化得到 {', '.join(same_direction_metrics[:3])} 的同方向印证，"
                                f"说明变化具有系统性而非单一指标波动。"
                            ),
                            evidence_refs=["derived:comparison_metric_deltas"],
                            confidence=confidence,
                            actionability=True,
                        )
                    )
                if opposite_metrics:
                    report.anomalies.append(
                        InsightItem(
                            level=self._derive_evidence_level(0.72),
                            statement=(
                                f"注意：{', '.join(opposite_metrics[:3])} 与 {top_metric_name} 变化方向相反，"
                                f"可能存在结构性矛盾，建议深入排查。"
                            ),
                            evidence_refs=["derived:comparison_metric_deltas"],
                            confidence=0.72,
                            actionability=True,
                        )
                    )

        auto_derived_columns = result.derived_metrics.get("auto_derived_columns")
        if isinstance(auto_derived_columns, dict) and result.datasets:
            main_dataset = result.datasets[0]
            derived_fields = auto_derived_columns.get(main_dataset.step_id, [])
            for derived_field in derived_fields[:2]:
                ranked_rows = [
                    (index, row)
                    for index, row in enumerate(main_dataset.rows)
                    if isinstance(row.get(derived_field), (int, float))
                ]
                if not ranked_rows:
                    continue
                best_index, best_row = max(
                    ranked_rows, key=lambda item: float(item[1].get(derived_field, 0))
                )
                leading_dimension = main_dataset.columns[0] if main_dataset.columns else "对象"
                report.reasons.append(
                    InsightItem(
                        level=self._derive_evidence_level(0.88),
                        statement=(
                            f"在自动补充的关联指标中，{self._display_value(best_row.get(leading_dimension))}的{derived_field}最高，"
                            f"达到 {float(best_row.get(derived_field, 0)):.4f}。"
                        ),
                        evidence_refs=[
                            f"dataset:{main_dataset.step_id}:row:{best_index}",
                            "derived:auto_derived_columns",
                        ],
                        confidence=0.88,
                        actionability=True,
                    )
                )

        structural_signals = result.derived_metrics.get("structural_signals")
        if isinstance(structural_signals, list) and structural_signals:
            signal_summary = result.derived_metrics.get("structural_signal_summary", {})
            lead_signal_name, lead_signal_count = self._pick_lead_structural_signal(
                signal_summary, structural_signals
            )
            report.comparison.append(
                InsightItem(
                    level=self._derive_evidence_level(0.9),
                    statement=f"结构性变化分析识别出 {len(structural_signals)} 个跨指标信号，其中“{lead_signal_name}”出现 {lead_signal_count} 次。",
                    evidence_refs=["derived:structural_signals"],
                    confidence=0.9,
                )
            )
            for signal in structural_signals[:2]:
                reason_item = self._build_structural_signal_reason(signal)
                if reason_item is not None:
                    report.reasons.append(reason_item)
            suggestion_item = self._build_structural_signal_suggestion(structural_signals[0])
            if suggestion_item is not None:
                report.suggestions.append(suggestion_item)

        if not report.suggestions:
            report.suggestions.append(
                InsightItem(
                    level=self._derive_evidence_level(0.63),
                    statement="建议结合门店、品类或渠道维度继续追问，以获得更具体的经营结论。",
                    evidence_refs=["report:current_state"],
                    confidence=0.63,
                    actionability=True,
                )
            )

        llm_candidate, trace = await self._build_llm_candidate(report, result, request)
        allowed_evidence_refs = self._collect_evidence_refs(result)
        if llm_candidate:
            report = self._merge_llm_candidate(report, llm_candidate, allowed_evidence_refs)
        report, evidence_validation = self.validate_report_evidence(report, result)
        trace["evidence_validation"] = evidence_validation
        trace["report"] = report.model_dump(mode="json")
        return report, trace

    async def _build_llm_candidate(
        self,
        report: InsightReport,
        result: ExecutionResult,
        request: StructuredQueryRequest,
    ) -> tuple[dict[str, object], dict[str, object]]:
        allowed_evidence_refs = self._collect_evidence_refs(result)
        few_shot_examples = self.few_shot_service.select(
            "insight",
            request.metrics[0] if request.metrics else request.intent_type.value,
            intent=request.intent_type.value,
            semantic_hints=request.model_dump(mode="json"),
        )
        variables = {
            "structured_request": request.model_dump(mode="json"),
            "result_summary": {
                "dataset_count": len(result.datasets),
                "derived_metrics": result.derived_metrics,
                "warnings": result.warnings,
            },
            "current_report": report.model_dump(mode="json"),
            "allowed_evidence_refs": allowed_evidence_refs,
            "few_shot_examples": few_shot_examples,
        }
        data_policy_audit = self.data_policy_service.evaluate_stage_variables("insight", variables)
        if data_policy_audit.get("policy_action") == "block":
            return {}, {
                "stage": "insight",
                "provider": "policy_guard",
                "model": "blocked",
                "attempts": 0,
                "used_fallback": True,
                "llm_fusion_applied": False,
                "error": "LLM 出站策略阻断：洞察阶段 payload 包含禁止外发字段。",
                "data_policy_audit": data_policy_audit,
        }
        timeout_seconds = max(float(self.settings.insight_llm_timeout_seconds or 0.0), 0.0)
        try:
            self.llm_stage_runner.llm_service = self.llm_service
            payload, trace, timed_out = await self.llm_stage_runner.run(
                "insight",
                route_score=self._route_score(result, request),
                variables=variables,
                executor=self.llm_candidate_parser.parse_stage_response,
                timeout_seconds=timeout_seconds,
            )
            if timed_out or payload is None:
                trace["error"] = f"洞察 LLM 超时（{timeout_seconds:g}s），已降级为结构化启发式洞察。"
                trace["data_policy_audit"] = data_policy_audit
                return {}, trace
            trace["llm_fusion_applied"] = bool(payload.get("candidate"))
            trace["data_policy_audit"] = data_policy_audit
            return cast(dict[str, object], payload.get("candidate", {})), trace
        except Exception as exc:
            return {}, {
                "stage": "insight",
                "provider": "fallback",
                "model": "heuristic",
                "attempts": 0,
                "used_fallback": True,
                "llm_fusion_applied": False,
                "error": str(exc),
                "data_policy_audit": data_policy_audit,
            }

    def _merge_llm_candidate(
        self,
        report: InsightReport,
        candidate: dict[str, object],
        allowed_evidence_refs: list[str],
    ) -> InsightReport:
        merged = report.model_copy(deep=True)
        summary = candidate.get("summary")
        if isinstance(summary, str) and summary.strip():
            merged.summary = summary.strip()

        for section_name in ("current_state", "comparison", "anomalies", "reasons", "suggestions"):
            items = getattr(merged, section_name)
            seen_statements = {item.statement for item in items}
            for item in self._normalize_items(candidate.get(section_name), allowed_evidence_refs):
                if item.statement in seen_statements:
                    continue
                items.append(item)
                seen_statements.add(item.statement)
            setattr(merged, section_name, items)
        return merged

    def _normalize_items(
        self, payload: object, allowed_evidence_refs: list[str]
    ) -> list[InsightItem]:
        if not isinstance(payload, list):
            return []
        items: list[InsightItem] = []
        allowed_refs = set(allowed_evidence_refs)
        for raw_item in payload:
            if not isinstance(raw_item, dict):
                continue
            statement = raw_item.get("statement")
            if not isinstance(statement, str) or not statement.strip():
                continue
            level_raw = raw_item.get("level")
            level = EvidenceLevel.B
            if isinstance(level_raw, str):
                for evidence_level in EvidenceLevel:
                    if level_raw == evidence_level.value:
                        level = evidence_level
                        break
            confidence = raw_item.get("confidence")
            if not isinstance(confidence, (int, float)):
                confidence = 0.65
            actionability = bool(raw_item.get("actionability", False))
            evidence_refs = raw_item.get("evidence_refs")
            if not isinstance(evidence_refs, list):
                evidence_refs = []
            normalized_refs = [
                ref for ref in evidence_refs if isinstance(ref, str) and ref in allowed_refs
            ]
            items.append(
                InsightItem(
                    level=level,
                    statement=statement.strip(),
                    evidence_refs=normalized_refs,
                    confidence=max(0.1, min(float(confidence), 0.99)),
                    actionability=actionability,
                )
            )
        return items

    def validate_report_evidence(
        self,
        report: InsightReport,
        result: ExecutionResult,
    ) -> tuple[InsightReport, dict[str, object]]:
        return self.evidence_policy.validate_report_evidence(report, result)

    def _select_primary_numeric_field(self, dataset) -> str | None:
        numeric_counts: list[tuple[int, str]] = []
        for column in dataset.columns[1:]:
            count = sum(
                1 for row in dataset.rows if self._coerce_finite_float(row.get(column)) is not None
            )
            if count > 0:
                numeric_counts.append((count, column))
        if not numeric_counts:
            return None
        numeric_counts.sort(key=lambda item: (-item[0], item[1]))
        return numeric_counts[0][1]

    def _collect_numeric_series(self, rows: list[dict[str, object]], field: str) -> list[float]:
        values: list[float] = []
        for row in rows:
            numeric_value = self._coerce_finite_float(row.get(field))
            if numeric_value is not None:
                values.append(numeric_value)
        return values

    def _coerce_numeric_mapping(self, payload: dict[object, object]) -> dict[str, float]:
        numeric_items: dict[str, float] = {}
        for key, value in payload.items():
            numeric_value = self._coerce_finite_float(value)
            if numeric_value is None:
                continue
            numeric_items[str(key)] = numeric_value
        return numeric_items

    def _pick_lead_structural_signal(
        self,
        signal_summary: object,
        structural_signals: list[object],
    ) -> tuple[str, int]:
        if isinstance(signal_summary, dict):
            numeric_summary = self._coerce_numeric_mapping(signal_summary)
            if numeric_summary:
                lead_signal_name, lead_signal_count = max(
                    numeric_summary.items(),
                    key=lambda item: (item[1], item[0]),
                )
                return lead_signal_name, int(lead_signal_count)
        return "结构性变化", len(structural_signals)

    def _display_value(self, value: object, *, fallback: str = "该对象") -> str:
        if value is None:
            return fallback
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or fallback
        return str(value)

    def _coerce_finite_float(self, value: object) -> float | None:
        if not isinstance(value, (int, float)):
            return None
        numeric_value = float(value)
        if not math.isfinite(numeric_value):
            return None
        return numeric_value

    def _collect_evidence_refs(self, result: ExecutionResult) -> list[str]:
        refs: list[str] = []
        for dataset in result.datasets:
            refs.append(f"dataset:{dataset.step_id}")
            for row_index in range(min(dataset.row_count, 3)):
                refs.append(f"dataset:{dataset.step_id}:row:{row_index}")
        for key in result.derived_metrics:
            refs.append(f"derived:{key}")
        refs.append("report:current_state")
        return refs

    def _route_score(self, result: ExecutionResult, request: StructuredQueryRequest) -> int:
        score = 0
        if len(result.datasets) > 1:
            score += 1
        if request.comparison_basis:
            score += 1
        if request.intent_type.value in {"reason", "anomaly"}:
            score += 1
        if len(request.dimensions) >= 2:
            score += 1
        return score

    def _build_structural_signal_reason(self, signal: dict[str, object]) -> InsightItem | None:
        signal_type = str(signal.get("signal_type", ""))
        dimension_value = self._display_value(signal.get("dimension_value"), fallback="该对象")
        deltas = signal.get("deltas", {})
        if not isinstance(deltas, dict):
            deltas = {}
        evidence_refs = self._structural_signal_refs(signal)

        if signal_type == "增收不增利":
            revenue_delta = self._format_number(deltas.get("营收"))
            margin_delta = self._format_percentage(deltas.get("毛利率"))
            statement = f"{dimension_value}呈现“增收不增利”信号：营收较基线增加 {revenue_delta}，但毛利率下降 {margin_delta}。"
        elif signal_type == "利润增速跑输营收":
            revenue_growth = self._format_percentage(deltas.get("营收增长率"))
            profit_growth = self._format_percentage(deltas.get("毛利增长率"))
            statement = f"{dimension_value}的营收增速为 {revenue_growth}，但毛利增速仅为 {profit_growth}，利润表现落后于收入扩张。"
        elif signal_type == "订单涨但客单价跌":
            orders_delta = self._format_number(deltas.get("订单数"))
            ticket_delta = self._format_number(deltas.get("客单价"))
            statement = f"{dimension_value}出现“订单涨但客单价跌”信号：订单数增加 {orders_delta}，但客单价下降 {ticket_delta}。"
        else:
            return None

        return InsightItem(
            level=self._derive_evidence_level(0.89),
            statement=statement,
            evidence_refs=evidence_refs,
            confidence=0.89,
            actionability=True,
        )

    def _build_structural_signal_suggestion(self, signal: dict[str, object]) -> InsightItem | None:
        signal_type = str(signal.get("signal_type", ""))
        dimension_value = self._display_value(signal.get("dimension_value"), fallback="该对象")
        evidence_refs = self._structural_signal_refs(signal)

        suggestion_map = {
            "增收不增利": f"建议优先复核 {dimension_value} 的折扣策略、低毛利品类占比和促销渠道结构，确认收入增长是否被利润空间稀释。",
            "利润增速跑输营收": f"建议拆解 {dimension_value} 的品类毛利结构和渠道成本，确认是否存在高营收低毛利的增长来源。",
            "订单涨但客单价跌": f"建议检查 {dimension_value} 的引流活动和商品组合，确认订单增长是否主要依赖低价成交。",
        }
        statement = suggestion_map.get(signal_type)
        if not statement:
            return None

        return InsightItem(
            level=self._derive_evidence_level(0.76),
            statement=statement,
            evidence_refs=evidence_refs,
            confidence=0.76,
            actionability=True,
        )

    def _structural_signal_refs(self, signal: dict[str, object]) -> list[str]:
        refs = ["derived:structural_signals"]
        current_step_id = self._display_value(signal.get("current_step_id"), fallback="main")
        baseline_step_id = self._display_value(
            signal.get("baseline_step_id"), fallback="comparison"
        )
        current_row_index = signal.get("current_row_index")
        baseline_row_index = signal.get("baseline_row_index")
        if isinstance(current_row_index, int):
            refs.append(f"dataset:{current_step_id}:row:{current_row_index}")
        if isinstance(baseline_row_index, int):
            refs.append(f"dataset:{baseline_step_id}:row:{baseline_row_index}")
        return refs

    def _format_number(self, value: object) -> str:
        numeric_value = self._coerce_finite_float(value)
        if numeric_value is not None:
            return f"{numeric_value:.2f}"
        return "0.00"

    def _format_percentage(self, value: object) -> str:
        numeric_value = self._coerce_finite_float(value)
        if numeric_value is not None:
            return f"{numeric_value:.2%}"
        return "0.00%"

    @staticmethod
    def _derive_evidence_level(confidence: float) -> EvidenceLevel:
        """根据置信度动态计算证据级别，取代硬编码 A/B/C。"""
        if confidence >= 0.85:
            return EvidenceLevel.A
        if confidence >= 0.60:
            return EvidenceLevel.B
        return EvidenceLevel.C
