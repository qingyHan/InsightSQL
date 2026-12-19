// 前端测试：覆盖查询工作台反馈提交时携带可信复核上下文，便于进入 runtime-feedback / evaluation 飞轮。

import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { QuerySession, QuerySessionBriefing, QuerySessionFeedback } from "../../types/api";
import { submitSessionFeedback } from "../../services/api";
import { useQueryWorkbenchSessionActions } from "./useQueryWorkbenchSessionActions";

vi.mock("antd", () => ({
  message: {
    destroy: vi.fn(),
    error: vi.fn(),
    loading: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
  },
}));

vi.mock("../../services/api", () => ({
  approveSession: vi.fn(),
  clarifySession: vi.fn(),
  createFollowUpSession: vi.fn(),
  createSession: vi.fn(),
  createSessionApprovalTask: vi.fn(),
  resumeSession: vi.fn(),
  submitSessionFeedback: vi.fn(),
}));

vi.mock("../../utils/backgroundTasks", () => ({
  waitForBackgroundTaskCompletion: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("../../utils/clipboard", () => ({
  copyCommand: vi.fn().mockResolvedValue(undefined),
}));

vi.mock("../../utils/queryExportHelpers", () => ({
  exportArchiveZip: vi.fn().mockResolvedValue(undefined),
  exportBriefingMarkdown: vi.fn().mockResolvedValue(undefined),
  exportEvidencePack: vi.fn().mockResolvedValue(undefined),
  exportHandoffMarkdown: vi.fn().mockResolvedValue(undefined),
  exportReportHtml: vi.fn().mockResolvedValue(undefined),
  exportReportPdf: vi.fn().mockResolvedValue(undefined),
  exportShareMarkdown: vi.fn().mockResolvedValue(undefined),
}));

function buildSession(overrides: Partial<QuerySession> = {}): QuerySession {
  const session: QuerySession = {
    id: "session-1",
    tenant_id: "default",
    user_id: "demo-admin",
    user_role: "admin",
    datasource_id: "demo-ds",
    raw_question: "最近7天各门店营收怎么样",
    status: "completed",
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
    follow_up_context: {
      result_quality: {
        visualization: {
          warning_codes: ["dataset_without_chart"],
          coverage_status: "needs_review",
        },
        insight: {
          warning_codes: ["insight_suggestion_without_action"],
          coverage_status: "needs_review",
        },
      },
    },
    repair_attempts: [],
    state_history: [],
    audit_log: [],
    version: 1,
    created_at: "2026-06-19T00:00:00Z",
    updated_at: "2026-06-19T00:00:00Z",
  };
  return { ...session, ...overrides };
}

function buildSessionBriefing(): QuerySessionBriefing {
  return {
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
  };
}

function buildFeedback(): QuerySessionFeedback {
  return {
    id: "feedback-1",
    session_id: "session-1",
    tenant_id: "default",
    actor_user_id: "demo-admin",
    actor_role: "admin",
    feedback_type: "result_quality",
    helpful: false,
    rating: 2,
    comment: "建议不可行动，需要复核。",
    tags: ["result_quality"],
    ui_context: {},
    trace: {},
    created_at: "2026-06-19T00:00:00Z",
    updated_at: "2026-06-19T00:00:00Z",
  };
}

describe("useQueryWorkbenchSessionActions", () => {
  beforeEach(() => {
    vi.mocked(submitSessionFeedback).mockReset();
  });

  it("submits result quality review context for feedback flywheel exports", async () => {
    vi.mocked(submitSessionFeedback).mockResolvedValue(buildFeedback());
    const setFeedbackSubmitting = vi.fn();

    const { result } = renderHook(() =>
      useQueryWorkbenchSessionActions({
        activeSession: buildSession({
          trace_events: [
            {
              trace_id: "trace-understanding",
              session_id: "session-1",
              stage: "understanding",
              status: "succeeded",
              input_summary: {},
              output_summary: {},
              evidence_refs: [],
              risk_flags: [],
              visible_level: "user",
              technical_detail: {},
              timestamp: "2026-06-19T00:00:01Z",
            },
          ],
          semantic_context: {
            semantic_version: "semantic:demo-ds:1",
            matched_metrics: [{ name: "营收" }],
            matched_dimensions: [{ name: "门店" }],
            matched_terms: [{ term: "销售额" }],
            time_rules: [{ phrase: "最近7天" }],
            sensitive_fields: [{ table: "orders", field: "customer_phone" }],
            role_policies: [{ role: "analyst" }],
            example_queries: [],
            schema_warnings: ["orders.legacy_store_id 不在当前 schema 快照中"],
          },
          safety_decisions: [
            {
              decision: "allow",
              reason: "只读查询安全校验通过",
              policy: "readonly_query",
              visible_to_user: true,
              risk_level: "low",
            },
          ],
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
                  },
                },
              },
            ],
          },
          repair_attempts: [
            {
              attempt_no: 1,
              strategy: "补齐缺失字段映射",
              categories: ["missing_column"],
              category: "missing_column",
              success: true,
              hint: "补齐缺失字段映射",
              confidence: 0.8,
              error_source: "schema_reference",
              status: "succeeded",
              trigger: "runtime",
              timestamp: "2026-06-19T00:00:02Z",
              repair_taxonomy: {},
            },
          ],
        }),
        sessionBriefing: buildSessionBriefing(),
        datasourceId: "demo-ds",
        clarificationAnswers: {},
        chartFilters: [],
        chartOverrides: {},
        feedbackType: "result_quality",
        feedbackHelpful: false,
        feedbackRating: 2,
        feedbackComment: "建议不可行动，需要复核。",
        feedbackTags: ["weak_evidence"],
        onReload: vi.fn().mockResolvedValue(undefined),
        setActiveSessionId: vi.fn(),
        setClarificationAnswers: vi.fn(),
        setFeedbackEntries: vi.fn(),
        setFeedbackComment: vi.fn(),
        setFeedbackTags: vi.fn(),
        setSubmitting: vi.fn(),
        setFeedbackSubmitting,
      }),
    );

    await act(async () => {
      await result.current.handleSubmitFeedback();
    });

    expect(submitSessionFeedback).toHaveBeenCalledWith(
      "session-1",
      expect.objectContaining({
        feedback_type: "result_quality",
        helpful: false,
        ui_context: expect.objectContaining({
          result_quality_observed: true,
          result_quality_needs_review: true,
          result_quality_warning_codes: ["dataset_without_chart", "insight_suggestion_without_action"],
          result_quality_warning_labels: ["数据集未覆盖", "建议不可行动"],
          trusted_observability_evidence_type_distribution: {
            trace_events: 1,
            semantic_context: 1,
            sql_generation_provenance: 1,
            safety_decisions: 1,
            repair_attempts: 1,
          },
          trusted_observability_semantic_evidence_counts: {
            semantic_matched_metric_count: 1,
            semantic_matched_dimension_count: 1,
            semantic_matched_term_count: 1,
            semantic_time_rule_count: 1,
            semantic_sensitive_field_count: 1,
            semantic_role_policy_count: 1,
            semantic_schema_warning_count: 1,
          },
          result_quality_review_action: expect.objectContaining({
            key: "result_quality_review",
            target: "canvas",
          }),
        }),
      }),
    );
    expect(setFeedbackSubmitting).toHaveBeenNthCalledWith(1, true);
    expect(setFeedbackSubmitting).toHaveBeenLastCalledWith(false);
  });

  it("submits missing trusted evidence distribution for incomplete observability", async () => {
    vi.mocked(submitSessionFeedback).mockResolvedValue(buildFeedback());

    const { result } = renderHook(() =>
      useQueryWorkbenchSessionActions({
        activeSession: buildSession({
          trace_events: [
            {
              trace_id: "trace-understanding",
              session_id: "session-1",
              stage: "understanding",
              status: "succeeded",
              input_summary: {},
              output_summary: {},
              evidence_refs: [],
              risk_flags: [],
              visible_level: "user",
              technical_detail: {},
              timestamp: "2026-06-19T00:00:01Z",
            },
          ],
        }),
        sessionBriefing: buildSessionBriefing(),
        datasourceId: "demo-ds",
        clarificationAnswers: {},
        chartFilters: [],
        chartOverrides: {},
        feedbackType: "result_quality",
        feedbackHelpful: false,
        feedbackRating: 2,
        feedbackComment: "证据不完整，需要复核。",
        feedbackTags: ["weak_evidence"],
        onReload: vi.fn().mockResolvedValue(undefined),
        setActiveSessionId: vi.fn(),
        setClarificationAnswers: vi.fn(),
        setFeedbackEntries: vi.fn(),
        setFeedbackComment: vi.fn(),
        setFeedbackTags: vi.fn(),
        setSubmitting: vi.fn(),
        setFeedbackSubmitting: vi.fn(),
      }),
    );

    await act(async () => {
      await result.current.handleSubmitFeedback();
    });

    expect(submitSessionFeedback).toHaveBeenCalledWith(
      "session-1",
      expect.objectContaining({
        ui_context: expect.objectContaining({
          trusted_observability_evidence_type_distribution: {
            trace_events: 1,
          },
          trusted_observability_missing_evidence_distribution: {
            safety_decisions: 1,
            semantic_context: 1,
            sql_generation_provenance: 1,
          },
        }),
      }),
    );
  });

  it("submits failed trace samples with feedback context", async () => {
    vi.mocked(submitSessionFeedback).mockResolvedValue(buildFeedback());

    const { result } = renderHook(() =>
      useQueryWorkbenchSessionActions({
        activeSession: buildSession({
          trace_events: [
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
              message: "SQL 执行失败",
              error: { error_type: "SQLITE_ERROR" },
              timestamp: "2026-06-19T00:00:01Z",
            },
          ],
        }),
        sessionBriefing: buildSessionBriefing(),
        datasourceId: "demo-ds",
        clarificationAnswers: {},
        chartFilters: [],
        chartOverrides: {},
        feedbackType: "result_quality",
        feedbackHelpful: false,
        feedbackRating: 2,
        feedbackComment: "SQL 执行失败，需要复核。",
        feedbackTags: ["execution_failed"],
        onReload: vi.fn().mockResolvedValue(undefined),
        setActiveSessionId: vi.fn(),
        setClarificationAnswers: vi.fn(),
        setFeedbackEntries: vi.fn(),
        setFeedbackComment: vi.fn(),
        setFeedbackTags: vi.fn(),
        setSubmitting: vi.fn(),
        setFeedbackSubmitting: vi.fn(),
      }),
    );

    await act(async () => {
      await result.current.handleSubmitFeedback();
    });

    expect(submitSessionFeedback).toHaveBeenCalledWith(
      "session-1",
      expect.objectContaining({
        ui_context: expect.objectContaining({
          trusted_observability_trace_failure_samples: [
            "trace-execution / SQL 执行 / failed / SQL 执行失败 / SQLITE_ERROR / runtime_binding_drift",
          ],
        }),
      }),
    );
  });
});
