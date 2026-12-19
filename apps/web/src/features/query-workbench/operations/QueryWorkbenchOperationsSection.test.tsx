// 前端测试：覆盖查询工作台 operations 区域的 pipeline timeline 展示契约。

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { QueryEvent, QuerySession, QuerySessionBriefing, SafetyDecision } from "../../../types/api";
import { QueryWorkbenchOperationsSection } from "./QueryWorkbenchOperationsSection";

function buildSession(overrides: Partial<QuerySession> = {}): QuerySession {
  const session: QuerySession = {
    id: "session-1",
    tenant_id: "default",
    user_id: "demo-admin",
    user_role: "admin",
    datasource_id: "demo-ds",
    raw_question: "最近7天各门店营收怎么样",
    status: "executing",
    approval_status: "approved",
    clarification_questions: [],
    clarification_answers: {},
    structured_request: {} as QuerySession["structured_request"],
    query_plan: {
      decomposition_score: 0,
      route_score: 0,
      strategy: "single_sql",
      explanation: "",
      steps: [],
      planning_signal_trace: [],
    },
    grounded_context: {},
    sql_draft: { approval_required: true, steps: [] },
    execution_result: {
      status: "success",
      datasets: [],
      elapsed_ms: 0,
      warnings: [],
      derived_metrics: {},
    },
    chart_specs: [],
    insight_report: {
      summary: "",
      current_state: [],
      comparison: [],
      anomalies: [],
      reasons: [],
      suggestions: [],
    },
    follow_up_context: {},
    repair_attempts: [],
    state_history: [],
    audit_log: [],
    version: 1,
    created_at: "2026-06-05T00:00:00Z",
    updated_at: "2026-06-05T00:00:00Z",
  };
  return { ...session, ...overrides };
}

function buildPipelineEvent(payload: Record<string, unknown>): QueryEvent {
  return {
    event_type: "pipeline_stage",
    session_id: "session-1",
    timestamp: "2026-06-05T00:00:00Z",
    payload,
  };
}

function renderOperationsSection({
  activeSession = buildSession(),
  liveEvents = [],
  sessionBriefing = null,
}: {
  activeSession?: QuerySession;
  liveEvents?: QueryEvent[];
  sessionBriefing?: QuerySessionBriefing | null;
} = {}) {
  return render(
    <QueryWorkbenchOperationsSection
      cardSize="small"
      activeSession={activeSession}
      liveEvents={liveEvents}
      sessionDiagnosticMetrics={{
        repairAttemptCount: 0,
        preflightRepairAttemptCount: 0,
        runtimeRepairAttemptCount: 0,
        repairCategoryCounts: {},
        latestRepairCategories: [],
      }}
      sessionTimingMetrics={{}}
      sessionBriefing={sessionBriefing}
      repairHotspotSummary="当前还没有明显修复热点。"
      latestRepairSummary="当前没有额外修复分类记录。"
      submitting={false}
      canRunQueries={true}
      onResume={vi.fn()}
      renderLiveEventSummary={(event) => event.event_type}
      formatRepairCategory={(category) => category ?? "无"}
      formatElapsedMetric={(elapsedMs) => (elapsedMs === undefined ? "待记录" : `${elapsedMs}ms`)}
      formatTargetStatus={(withinTarget) => (withinTarget === undefined ? "待记录" : "达标")}
      targetTagColor={() => "blue"}
    />,
  );
}

describe("QueryWorkbenchOperationsSection pipeline timeline", () => {
  it("renders pipeline_stage events as a structured timeline", () => {
    renderOperationsSection({
      liveEvents: [
        buildPipelineEvent({
          stage: "planning",
          status: "succeeded",
          module: "planning",
          message: "逻辑计划完成",
          summary: { step_count: 2 },
          guard_flags: [{ code: "compiled_step_graph_drift" }],
        }),
      ],
    });

    expect(screen.getByText("Pipeline 阶段时间线")).toBeInTheDocument();
    expect(screen.getByText("查询规划")).toBeInTheDocument();
    expect(screen.getByText("逻辑计划完成")).toBeInTheDocument();
    expect(screen.getByText("防护：compiled_step_graph_drift")).toBeInTheDocument();
    expect(screen.queryByText("Guard：compiled_step_graph_drift")).not.toBeInTheDocument();
  });

  it("filters pipeline timeline with the local search box", () => {
    renderOperationsSection({
      liveEvents: [
        buildPipelineEvent({
          stage: "planning",
          status: "succeeded",
          module: "planning",
          message: "逻辑计划完成",
        }),
        buildPipelineEvent({
          stage: "execution",
          status: "failed",
          module: "execution",
          message: "SQL 执行失败",
        }),
      ],
    });

    fireEvent.change(screen.getByPlaceholderText("搜索阶段、模块、摘要"), {
      target: { value: "执行失败" },
    });

    expect(screen.getByText("SQL 执行失败")).toBeInTheDocument();
    expect(screen.queryByText("逻辑计划完成")).not.toBeInTheDocument();
  });

  it("filters live events with the local search box", () => {
    renderOperationsSection({
      liveEvents: [
        {
          event_type: "state_transition",
          session_id: "session-1",
          timestamp: "2026-06-05T00:00:00Z",
          payload: { status: "planning" },
        },
        {
          event_type: "execution_failed",
          session_id: "session-1",
          timestamp: "2026-06-05T00:00:01Z",
          payload: { message: "SQL 执行失败" },
        },
      ],
    });

    fireEvent.click(screen.getByRole("tab", { name: "事件" }));
    fireEvent.change(screen.getByPlaceholderText("搜索事件类型、摘要"), {
      target: { value: "execution_failed" },
    });

    expect(screen.getByText("execution_failed")).toBeInTheDocument();
    expect(screen.queryByText("state_transition")).not.toBeInTheDocument();
  });

  it("renders state history with localized session status labels", () => {
    renderOperationsSection({
      activeSession: buildSession({
        state_history: [
          {
            from_status: "sql_draft_ready",
            to_status: "approval_pending",
            module: "analysis",
            note: "等待用户批准执行",
            actor_user_id: "demo-admin",
            actor_role: "admin",
            timestamp: "2026-06-05T00:00:02Z",
          },
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "事件" }));

    expect(screen.getByText("2026-06-05T00:00:02Z - analysis -> 待审批 (等待用户批准执行)")).toBeInTheDocument();
    expect(screen.queryByText(/approval_pending/)).not.toBeInTheDocument();
  });

  it("renders understanding arbitration rejection diagnostics when trace exposes rejected LLM output", () => {
    renderOperationsSection({
      activeSession: buildSession({
        understanding_trace: {
          llm_arbitration_decisions: [
            {
              slot: "result_limit",
              action: "rejected",
              decision_source: "heuristic",
              resolution_code: "heuristic_confirmed",
              rejection_events: [
                {
                  slot: "result_limit",
                  reason: "implicit_global_top_one",
                  message: "LLM 建议返回 Top1，但问题未显式要求单条结果。",
                },
              ],
            },
          ],
        },
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("理解仲裁拒绝信号")).toBeInTheDocument();
    expect(screen.getByText("结果限制")).toBeInTheDocument();
    expect(screen.getByText("未显式要求 Top1")).toBeInTheDocument();
    expect(screen.getByText("LLM 建议返回 Top1，但问题未显式要求单条结果。")).toBeInTheDocument();
  });

  it("surfaces missing trusted evidence as an explicit quality warning", () => {
    renderOperationsSection();

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("可信证据尚未记录")).toBeInTheDocument();
    expect(screen.getByText("当前会话还没有轨迹事件、语义上下文、安全决策或修复尝试证据。")).toBeInTheDocument();
    expect(screen.queryByText(/没有 trace/)).not.toBeInTheDocument();
  });

  it("renders missing trusted evidence types when only partial evidence is available", () => {
    renderOperationsSection({
      activeSession: buildSession({
        trace_events: [
          {
            trace_id: "trace-understanding",
            session_id: "session-1",
            stage: "understanding",
            status: "succeeded",
            input_summary: { question: "最近7天各门店营收怎么样" },
            output_summary: { metric: "营收" },
            evidence_refs: [],
            risk_flags: [],
            visible_level: "user",
            technical_detail: {},
            timestamp: "2026-06-05T00:00:01Z",
          },
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("可信证据摘要")).toBeInTheDocument();
    expect(screen.getByText("缺失证据类型")).toBeInTheDocument();
    expect(screen.getByText(/语义上下文: 1/)).toBeInTheDocument();
    expect(screen.getByText(/SQL 生成证据: 1/)).toBeInTheDocument();
    expect(screen.getByText(/安全决策: 1/)).toBeInTheDocument();
    expect(screen.queryByText(/修复尝试: 1/)).not.toBeInTheDocument();
  });

  it("renders failed trace samples inside trusted evidence summary", () => {
    renderOperationsSection({
      activeSession: buildSession({
        trace_events: [
          {
            trace_id: "trace-grounding",
            session_id: "session-1",
            stage: "grounding",
            status: "succeeded",
            input_summary: {},
            output_summary: {},
            evidence_refs: [],
            risk_flags: [],
            visible_level: "user",
            technical_detail: {},
            timestamp: "2026-06-05T00:00:01Z",
          },
          {
            trace_id: "trace-execution",
            session_id: "session-1",
            stage: "execution",
            status: "failed",
            input_summary: {},
            output_summary: {},
            evidence_refs: [],
            risk_flags: [{ code: "runtime_binding_drift" }],
            visible_level: "user",
            technical_detail: {},
            message: "SQL execution failed",
            error: { error_type: "SQLITE_ERROR" },
            timestamp: "2026-06-05T00:00:02Z",
          },
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("失败轨迹样本")).toBeInTheDocument();
    expect(
      screen.getByText(
        "trace-execution / SQL 执行 / failed / SQL execution failed / SQLITE_ERROR / runtime_binding_drift",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/trace-execution \/ execution \/ failed/)).not.toBeInTheDocument();
  });

  it("renders repair taxonomy details inside repair attempts", () => {
    renderOperationsSection({
      activeSession: buildSession({
        repair_attempts: [
          {
            attempt_no: 1,
            strategy: "将维度字段映射为 store_name",
            categories: ["missing_column"],
            category: "missing_column",
            success: true,
            hint: "将维度字段映射为 store_name",
            confidence: 0.8,
            error_source: "schema_reference",
            status: "succeeded",
            trigger: "runtime",
            timestamp: "2026-06-05T00:00:01Z",
            repair_taxonomy: {
              failure: { family: "schema_reference" },
              repair: { layer: "semantic_fix", primary_category: "missing_column" },
              outcome: { retryable: true, needs_user_input: false },
            },
          },
        ],
      }),
    });

    expect(screen.getByText("自动修复轨迹")).toBeInTheDocument();
    expect(
      screen.getAllByText((_content, element) => element?.textContent === "failure: schema_reference").length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByText((_content, element) => element?.textContent === "layer: semantic_fix").length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("missing_column")).toBeInTheDocument();
    expect(screen.getByText("修复分类")).toBeInTheDocument();
    expect(screen.getByText("完成")).toBeInTheDocument();
    expect(screen.queryByText("succeeded")).not.toBeInTheDocument();
    expect(screen.queryByText("Taxonomy")).not.toBeInTheDocument();
  });

  it("renders missing execution error type with a localized empty state", () => {
    renderOperationsSection({
      activeSession: buildSession({
        status: "failed",
        execution_result: {
          status: "error",
          datasets: [],
          elapsed_ms: 0,
          warnings: [],
          derived_metrics: {},
          message: "SQL 执行失败",
        },
      }),
    });

    expect(screen.getByText("错误类型：未记录")).toBeInTheDocument();
    expect(screen.queryByText("错误类型：unknown")).not.toBeInTheDocument();
  });

  it("renders grounding evidence summary when grounded context exposes evidence", () => {
    renderOperationsSection({
      activeSession: buildSession({
        grounded_context: {
          grounding_evidence: {
            summary: {
              total_count: 7,
              scope_counts: { metric: 1, dimension: 2, role_scope: 1 },
              status_counts: { grounded: 4, applied: 1 },
              sensitive_field_count: 1,
              role_scope_applied_filter_count: 1,
              role_scope_skipped_filter_count: 0,
              join_path_count: 2,
              trimmed: false,
              required_tables_preserved: true,
            },
          },
        },
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("语义定位证据摘要")).toBeInTheDocument();
    expect(screen.getByText("7 条证据")).toBeInTheDocument();
    expect(screen.getByText("语义定位证据链已记录")).toBeInTheDocument();
    expect(screen.getByText("已应用 1 / 跳过 0")).toBeInTheDocument();
    expect(screen.getByText("证据范围")).toBeInTheDocument();
    expect(screen.getByText("证据状态")).toBeInTheDocument();
    expect(screen.queryByText("Grounding 证据摘要")).not.toBeInTheDocument();
    expect(screen.queryByText("Scope")).not.toBeInTheDocument();
    expect(screen.queryByText("Status")).not.toBeInTheDocument();
    expect(screen.getAllByText((_content, element) => element?.textContent === "指标: 1").length).toBeGreaterThan(0);
    expect(screen.getAllByText((_content, element) => element?.textContent === "已命中: 4").length).toBeGreaterThan(0);
  });

  it("renders result quality summary from follow up context", () => {
    renderOperationsSection({
      activeSession: buildSession({
        follow_up_context: {
          result_quality: {
            visualization: {
              dataset_count: 2,
              non_empty_dataset_count: 1,
              empty_dataset_count: 1,
              chart_count: 1,
              chart_type_counts: { bar: 1 },
              template_counts: { ranking_storyboard: 1 },
              candidate_chart_count: 2,
              interactive_chart_count: 1,
              highlighted_chart_count: 1,
              chart_dataset_ref_drift_count: 1,
              chart_dataset_ref_drift_samples: [
                {
                  chart_title: "幽灵数据集图表",
                  dataset_step_id: "missing",
                  reason: "unknown_dataset_step_id",
                },
                {
                  reason: "missing_dataset_step_id",
                },
              ],
              binding_field_drift_count: 1,
              binding_field_drift_samples: [
                {
                  chart_title: "门店营收",
                  binding_key: "y",
                  field: "old_revenue",
                },
                {
                  binding_key: "color",
                },
              ],
              option_contract_violation_count: 1,
              option_contract_violation_samples: [
                {
                  chart_title: "门店营收",
                  reason: "missing_series_data",
                },
                {
                  option_key: "xAxis",
                },
              ],
              preference_context_available: true,
              uncovered_dataset_ids: ["comparison"],
              warning_codes: [
                "dataset_without_chart",
                "chart_dataset_ref_drift",
                "chart_binding_field_drift",
                "chart_option_contract_violation",
              ],
              coverage_status: "needs_review",
            },
            insight: {
              statement_count: 3,
              section_counts: { current_state: 1, suggestions: 2 },
              suggestion_count: 2,
              actionable_count: 1,
              actionable_suggestion_count: 1,
              non_actionable_suggestion_count: 1,
              suggestion_actionability_coverage: 0.5,
              evidence_ref_count: 3,
              unsupported_statement_count: 0,
              evidence_ref_drift_count: 1,
              evidence_ref_drift_samples: [
                {
                  section: "suggestions",
                  reference: "dataset:missing",
                },
                {
                  section: "suggestions",
                },
              ],
              evidence_field_ref_drift_count: 1,
              evidence_field_ref_drift_samples: [
                {
                  section: "current_state",
                  reference: "dataset:main.old_revenue",
                },
              ],
              average_confidence: 0.82,
              used_fallback: false,
              warning_codes: [
                "insight_evidence_ref_drift",
                "insight_evidence_field_ref_drift",
                "insight_suggestion_without_action",
              ],
              coverage_status: "supported",
            },
          },
        },
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("结果质量摘要")).toBeInTheDocument();
    expect(screen.getByText("结果侧存在可复核信号")).toBeInTheDocument();
    expect(screen.getByText("1 图 / 1 非空数据集")).toBeInTheDocument();
    expect(screen.getByText("3 句 / 3 证据引用")).toBeInTheDocument();
    expect(screen.getByText("1 / 2")).toBeInTheDocument();
    expect(screen.getByText("1 条")).toBeInTheDocument();
    expect(screen.getByText("50%")).toBeInTheDocument();
    expect(screen.getByText("未覆盖数据集：comparison")).toBeInTheDocument();
    expect(screen.getByText("数据集引用漂移：幽灵数据集图表:missing / 未命名图表:未记录")).toBeInTheDocument();
    expect(screen.getByText("字段漂移：门店营收:y=old_revenue / 未命名图表:color=未记录")).toBeInTheDocument();
    expect(screen.getByText("图表契约：门店营收:missing_series_data / 未命名图表:未记录")).toBeInTheDocument();
    expect(screen.getByText("引用漂移：suggestions:dataset:missing / suggestions:未记录")).toBeInTheDocument();
    expect(screen.getByText("字段引用漂移：current_state:dataset:main.old_revenue")).toBeInTheDocument();
    expect(screen.getByText("数据集未覆盖")).toBeInTheDocument();
    expect(screen.getByText("图表数据集引用漂移")).toBeInTheDocument();
    expect(screen.getByText("图表字段漂移")).toBeInTheDocument();
    expect(screen.getAllByText("图表契约异常").length).toBeGreaterThan(0);
    expect(screen.getAllByText("洞察引用漂移").length).toBeGreaterThan(0);
    expect(screen.getAllByText("洞察字段引用漂移").length).toBeGreaterThan(0);
    expect(screen.getByText("建议不可行动")).toBeInTheDocument();
    expect(screen.getByText("洞察回退")).toBeInTheDocument();
    expect(screen.getByText("图表类型")).toBeInTheDocument();
    expect(screen.getByText("图表模板")).toBeInTheDocument();
    expect(screen.getByText("洞察分区")).toBeInTheDocument();
    expect(screen.getByText("质量告警")).toBeInTheDocument();
    expect(screen.queryByText("Fallback")).not.toBeInTheDocument();
    expect(screen.queryByText("Chart")).not.toBeInTheDocument();
    expect(screen.queryByText("Template")).not.toBeInTheDocument();
    expect(screen.queryByText("Insight")).not.toBeInTheDocument();
    expect(screen.queryByText("Warning")).not.toBeInTheDocument();
    expect(screen.getAllByText((_content, element) => element?.textContent === "bar: 1").length).toBeGreaterThan(0);
    expect(
      screen.getAllByText((_content, element) => element?.textContent === "current_state: 1").length,
    ).toBeGreaterThan(0);
    expect(
      screen.getByText("这里汇总图表覆盖、可视化推荐、洞察证据和回退状态，用于判断结果展示是否值得信任。"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/fallback 状态/)).not.toBeInTheDocument();
  });

  it("surfaces the result quality review action from the session briefing", () => {
    renderOperationsSection({
      activeSession: buildSession({
        status: "completed",
        follow_up_context: {
          result_quality: {
            insight: {
              statement_count: 2,
              suggestion_count: 1,
              actionable_count: 0,
              actionable_suggestion_count: 0,
              non_actionable_suggestion_count: 1,
              suggestion_actionability_coverage: 0,
              warning_codes: ["insight_suggestion_without_action"],
              coverage_status: "needs_review",
            },
          },
        },
      }),
      sessionBriefing: {
        exported_at: "2026-06-19T00:00:00Z",
        session_id: "session-1",
        current_stage: "completed",
        stage_summary: [],
        blockers: [],
        next_actions: [
          {
            key: "result_quality_review",
            label: "先复核结果可信证据",
            target: "canvas",
            reason: "结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和 fallback 状态。",
          },
        ],
        recommended_follow_ups: [],
        memory_summary: {},
        metrics: {},
      },
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("先复核结果可信证据")).toBeInTheDocument();
    expect(
      screen.getByText("结果质量摘要存在建议不可行动告警，应先核对图表覆盖、洞察证据和回退状态。"),
    ).toBeInTheDocument();
    expect(screen.queryByText(/fallback 状态/)).not.toBeInTheDocument();
  });

  it("renders trusted query evidence from semantic context and safety decisions", () => {
    renderOperationsSection({
      activeSession: buildSession({
        semantic_context: {
          semantic_version: "semantic:demo-datasource:3",
          semantic_revision: {
            semantic_version: "semantic:demo-datasource:3",
            datasource_id: "demo-datasource",
            revision_number: 3,
            is_versioned: true,
          },
          governance_signals: [
            {
              type: "schema_warning",
              severity: "medium",
              message: "orders.legacy_region 不在当前 schema 快照中",
              action: "review_semantic_model",
            },
          ],
          matched_metrics: [
            {
              name: "营收",
              expression: "SUM(amount)",
              source_table: "orders",
              default_time_column: "order_date",
              permission_constraints: {
                sensitive_fields: [{ table: "orders", field: "customer_phone", access: "deny" }],
                role_policies: [{ role: "analyst" }],
              },
            },
          ],
          matched_dimensions: [{ name: "区域" }],
          matched_terms: [{ term: "收入", target_type: "metric", target_name: "营收" }],
          time_rules: [{ phrase: "上月", mode: "relative_month", value: -1 }],
          sensitive_fields: [{ table: "orders", field: "customer_phone", access: "deny" }],
          role_policies: [{ role: "analyst" }],
          example_queries: [],
          schema_warnings: ["orders.legacy_region 不在当前 schema 快照中"],
        },
        safety_decisions: [
          {
            decision: "block",
            reason: "查询命中了敏感字段 customer_phone，默认不允许访问",
            policy: "sensitive_field",
            visible_to_user: true,
            risk_level: "high",
          },
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("可信证据摘要")).toBeInTheDocument();
    expect(screen.getByText("可信证据类型")).toBeInTheDocument();
    expect(screen.getByText(/语义上下文: 1/)).toBeInTheDocument();
    expect(screen.getByText(/安全决策: 1/)).toBeInTheDocument();
    expect(screen.getByText("semantic:demo-datasource:3")).toBeInTheDocument();
    expect(screen.getByText("语义版本 3；Schema 告警 1")).toBeInTheDocument();
    expect(screen.queryByText("revision 3；schema 待治理 1")).not.toBeInTheDocument();
    expect(screen.getByText("语义证据规模")).toBeInTheDocument();
    expect(
      screen.getByText("命中指标 1 / 命中维度 1 / 业务术语 1 / 时间规则 1 / 敏感字段 1 / 权限策略 1 / Schema 告警 1"),
    ).toBeInTheDocument();
    expect(screen.getByText("营收")).toBeInTheDocument();
    expect(screen.getByText("营收 = SUM(amount) · orders · order_date")).toBeInTheDocument();
    expect(screen.getByText("营收：角色 analyst；敏感字段 customer_phone(deny)")).toBeInTheDocument();
    expect(screen.getByText("区域")).toBeInTheDocument();
    expect(screen.getByText("敏感字段拦截")).toBeInTheDocument();
    expect(screen.getByText("查询命中了敏感字段 customer_phone，默认不允许访问")).toBeInTheDocument();
    expect(screen.getByText("Schema：orders.legacy_region 不在当前 schema 快照中")).toBeInTheDocument();
  });

  it("renders SQL generation provenance from draft step evidence", () => {
    renderOperationsSection({
      activeSession: buildSession({
        sql_draft: {
          approval_required: true,
          steps: [
            {
              step_id: "main",
              sql: "SELECT store_name, SUM(amount) AS revenue FROM sales_orders GROUP BY store_name",
              rationale: "按门店聚合营收",
              execution_mode: "sql",
              risk_summary: [],
              target_tables: ["sales_orders"],
              target_fields: ["store_name", "amount"],
              risk_level: "low",
              estimated_scan_level: "medium",
              sensitive_fields: [],
              runtime_bindings: [],
              bind_params: {},
              derived_spec: {
                generation_provenance: {
                  source: "logical_plan_compiler",
                  owner: "multi_source_sql_compiler",
                  compiler_mode: "multi_source_metric_cte",
                  dialect: "sqlite",
                  fallback: false,
                },
              },
            },
            {
              step_id: "fallback-step",
              sql: "SELECT 1",
              rationale: "兜底验证",
              execution_mode: "sql",
              risk_summary: [],
              target_tables: [],
              target_fields: [],
              risk_level: "low",
              estimated_scan_level: "low",
              sensitive_fields: [],
              runtime_bindings: [],
              bind_params: {},
              derived_spec: {
                generation_provenance: {
                  fallback: true,
                  fallback_reason: "SQL IR 缺少聚合计划，改用安全模板",
                },
              },
            },
          ],
        },
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("可信证据摘要")).toBeInTheDocument();
    expect(screen.getByText(/SQL 生成证据: 2/)).toBeInTheDocument();
    expect(screen.getByText("SQL 生成证据")).toBeInTheDocument();
    expect(screen.getByText("main")).toBeInTheDocument();
    expect(screen.getByText("logical_plan_compiler")).toBeInTheDocument();
    expect(screen.getByText("multi_source_sql_compiler")).toBeInTheDocument();
    expect(screen.getByText("multi_source_metric_cte")).toBeInTheDocument();
    expect(screen.getByText("sqlite")).toBeInTheDocument();
    expect(screen.getByText("未触发回退")).toBeInTheDocument();
    expect(screen.getByText("已触发回退")).toBeInTheDocument();
    expect(screen.getByText("来源未记录")).toBeInTheDocument();
    expect(screen.getByText("Owner 未记录")).toBeInTheDocument();
    expect(screen.getByText("编译模式未记录")).toBeInTheDocument();
    expect(screen.queryByText("未触发 fallback")).not.toBeInTheDocument();
    expect(screen.queryByText("已触发 fallback")).not.toBeInTheDocument();
    expect(screen.queryByText("unknown_source")).not.toBeInTheDocument();
  });

  it("renders missing semantic record names without leaking unknown", () => {
    renderOperationsSection({
      activeSession: buildSession({
        semantic_context: {
          semantic_version: "semantic:demo-datasource:3",
          matched_metrics: [{}],
          matched_dimensions: [{}],
          matched_terms: [],
          time_rules: [{}],
          sensitive_fields: [],
          role_policies: [],
          example_queries: [],
          schema_warnings: [],
        },
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getAllByText("未记录").length).toBeGreaterThanOrEqual(3);
    expect(screen.queryByText("unknown")).not.toBeInTheDocument();
  });

  it("renders structured safety block details when safety decision exposes fields and remediation", () => {
    renderOperationsSection({
      activeSession: buildSession({
        safety_decisions: [
          {
            decision: "block",
            reason: "查询命中了敏感字段 customer_phone，默认不允许访问",
            policy: "sensitive_field",
            visible_to_user: true,
            risk_level: "high",
            blocked_fields: [{ table: "sales_orders", field: "customer_phone", access: "deny" }],
            remediation: "请移除敏感字段 customer_phone，或在语义层为该字段配置脱敏访问策略。",
          } as SafetyDecision,
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("拦截字段：sales_orders.customer_phone(deny)")).toBeInTheDocument();
    expect(screen.getByText("请移除敏感字段 customer_phone，或在语义层为该字段配置脱敏访问策略。")).toBeInTheDocument();
  });

  it("renders readonly safety block statement details", () => {
    renderOperationsSection({
      activeSession: buildSession({
        safety_decisions: [
          {
            decision: "block",
            reason: "仅允许 SELECT / CTE 查询，检测到高风险语句",
            policy: "readonly_query",
            visible_to_user: true,
            risk_level: "critical",
            blocked_statement: "DELETE",
            remediation: "请改写为 SELECT 或 WITH 只读查询，并移除写入、DDL 或多语句片段。",
          } as SafetyDecision,
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("只读查询拦截")).toBeInTheDocument();
    expect(screen.getByText("拦截语句：DELETE")).toBeInTheDocument();
    expect(screen.getByText("请改写为 SELECT 或 WITH 只读查询，并移除写入、DDL 或多语句片段。")).toBeInTheDocument();
  });

  it("renders trusted trace events when trace contract is available", () => {
    renderOperationsSection({
      activeSession: buildSession({
        semantic_context: {
          semantic_version: "semantic:demo-datasource:3",
          matched_metrics: [],
          matched_dimensions: [],
          matched_terms: [],
          time_rules: [],
          sensitive_fields: [],
          role_policies: [],
          example_queries: [],
          schema_warnings: [],
        },
        repair_attempts: [
          {
            attempt_no: 1,
            strategy: "将维度字段映射为 store_name",
            categories: ["missing_column"],
            category: "missing_column",
            success: true,
            hint: "将维度字段映射为 store_name",
            confidence: 0.8,
            error_source: "schema_reference",
            status: "succeeded",
            trigger: "runtime",
            timestamp: "2026-06-05T00:00:03Z",
            repair_taxonomy: {},
          },
        ],
        trace_events: [
          {
            trace_id: "trace-understanding",
            session_id: "session-1",
            stage: "understanding",
            status: "succeeded",
            input_summary: { question: "最近7天各门店营收怎么样" },
            output_summary: { metric: "营收" },
            evidence_refs: [{ type: "metric", name: "营收" }],
            risk_flags: [],
            duration_ms: 120,
            visible_level: "user",
            technical_detail: {},
            timestamp: "2026-06-05T00:00:01Z",
            module: "query_understanding",
            user_summary: "识别出营收指标和最近7天时间范围",
          },
          {
            trace_id: "trace-execution",
            session_id: "session-1",
            stage: "execution",
            status: "failed",
            input_summary: { sql: "SELECT missing_column FROM orders" },
            output_summary: {},
            evidence_refs: [],
            risk_flags: [{ code: "schema_reference", severity: "high" }],
            duration_ms: 240,
            visible_level: "technical",
            technical_detail: {},
            timestamp: "2026-06-05T00:00:02Z",
            module: "query_execution",
            message: "字段 missing_column 不存在",
          },
        ],
      }),
    });

    fireEvent.click(screen.getByRole("tab", { name: "质量" }));

    expect(screen.getByText("Trace 事件摘要")).toBeInTheDocument();
    expect(screen.getByText("可信证据类型")).toBeInTheDocument();
    expect(screen.getByText(/Trace 事件: 2/)).toBeInTheDocument();
    expect(screen.getByText(/语义上下文: 1/)).toBeInTheDocument();
    expect(screen.getByText(/修复尝试: 1/)).toBeInTheDocument();
    expect(screen.getByText("2 条轨迹事件 / 1 个失败 / 1 个风险标记")).toBeInTheDocument();
    expect(screen.getByText("问题理解")).toBeInTheDocument();
    expect(screen.getByText("识别出营收指标和最近7天时间范围")).toBeInTheDocument();
    expect(screen.getByText("SQL 执行")).toBeInTheDocument();
    expect(screen.getByText("字段 missing_column 不存在")).toBeInTheDocument();
    expect(screen.getByText("120ms")).toBeInTheDocument();
    expect(screen.getByText("240ms")).toBeInTheDocument();
  });
});
