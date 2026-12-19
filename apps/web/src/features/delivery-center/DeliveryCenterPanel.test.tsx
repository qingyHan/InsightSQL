// 前端测试：覆盖交付中心对发布评分卡反馈质量门禁的展示契约。

import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DeliveryCenterPanel } from "./DeliveryCenterPanel";

vi.mock("../../services/api", () => ({
  createDeliveryCenterRefreshRun: vi.fn(),
  downloadDeliveryCenterArchiveManifestJson: vi.fn(),
  downloadDeliveryCenterArchiveZip: vi.fn(),
  downloadDeliveryCenterBriefingMarkdown: vi.fn(),
  downloadDeliveryCenterHandoffJson: vi.fn(),
  downloadDeliveryCenterHandoffMarkdown: vi.fn(),
  downloadDeliveryCenterShareMarkdown: vi.fn(),
  getDeliveryCenterBriefing: vi.fn(),
  getDeliveryCenterHandoff: vi.fn(),
  getDeliveryCenterSummary: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../services/api"));

type DeliveryRecommendedCommand = {
  label: string;
  command: string;
  reason: string;
};

function mockDeliveryCenterGatePayload(recommendedCommands: DeliveryRecommendedCommand[] = []) {
  apiMock.getDeliveryCenterSummary.mockResolvedValue({
    exported_at: "2026-06-20T00:00:00Z",
    current_actor: {
      role_label: "管理员",
      user_role: "admin",
    },
    overview: {
      acceptance_passed_count: 3,
      acceptance_check_count: 3,
      report_snapshot_count: 3,
      documentation_asset_count: 2,
      security_baseline_ready_check_count: 5,
      security_baseline_check_count: 5,
      latest_full_verify_generated_at: "2026-06-20T00:00:00Z",
      latest_project_readiness_updated_at: "2026-06-20T00:00:00Z",
      latest_training_ops_refresh_updated_at: "2026-06-20T00:00:00Z",
      latest_training_execution_state_observed: true,
      latest_training_execution_evidence_observed: false,
      latest_training_execution_confirmed: false,
      delivery_ready: false,
      system_verify_ok: true,
      full_verify_ok: false,
      security_baseline_ready: true,
      full_verify_release_scorecard_ready: false,
      full_verify_release_scorecard_status: "review",
      full_verify_release_scorecard_blocker_count: 4,
      full_verify_release_scorecard_blockers: [
        "项目就绪报告已记录真实训练执行证据，但真实训练执行证据尚未通过确认，发布评分卡不能作为发布依据。",
        "运行反馈采集缺口：runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "运行反馈采集缺口：preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
        "模型驱动运行预检未通过：远程 API 对话补全预检失败：HTTP 403。",
      ],
      full_verify_release_scorecard_review_note_count: 3,
      full_verify_release_scorecard_review_notes: [
        "当前真实留出集源池中可用的非规则引擎 / 真实派生唯一问题仅 0 条，距离目标仍差 40 条。",
        "运行反馈来源组合尚未就绪，缺少足够模型驱动反馈，不能支撑真实模型调优结论。",
      ],
      full_verify_release_scorecard_real_holdout_target_unique_question_count: 40,
      full_verify_release_scorecard_real_holdout_source_gap: 40,
      full_verify_release_scorecard_real_holdout_current_review_pool_available: true,
      full_verify_release_scorecard_real_holdout_current_review_pool_candidate_count: 0,
      full_verify_release_scorecard_real_holdout_current_review_pool_pending_count: 0,
      full_verify_release_scorecard_real_holdout_current_review_pool_invalid_approved_count: 0,
      full_verify_release_scorecard_real_holdout_current_review_pool_evaluation_ready: false,
      full_verify_release_scorecard_real_approved_model_backed_unique_question_count: 5,
      full_verify_release_scorecard_real_standalone_ready_unique_question_count: 5,
      full_verify_release_scorecard_model_backed_unique_question_count: 0,
      full_verify_release_scorecard_real_holdout_collection_plan_target_model_backed_unique_question_count: 40,
      full_verify_release_scorecard_real_holdout_collection_plan_current_model_backed_unique_question_count: 5,
      full_verify_release_scorecard_real_holdout_collection_plan_remaining_model_backed_unique_question_count: 35,
      full_verify_release_scorecard_real_holdout_collection_plan_current_session_unique_question_count: 55,
      full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_target_record_count: 10,
      full_verify_release_scorecard_real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound: 10,
      full_verify_release_scorecard_real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: 25,
      full_verify_release_scorecard_real_holdout_collection_plan_requires_additional_question_collection_after_smoke: true,
      full_verify_release_scorecard_real_holdout_collection_plan_requires_model_backed_session_exports: true,
      full_verify_release_scorecard_real_holdout_collection_plan_candidate_refresh_can_clear_gap: false,
      full_verify_release_scorecard_runtime_feedback_gap_blocker_count: 2,
      full_verify_release_scorecard_runtime_feedback_gap_blockers: [
        "运行反馈采集缺口：runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "运行反馈采集缺口：preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
      ],
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_ready: false,
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: "api",
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_message:
        "远程 API 对话补全预检失败：HTTP 403。",
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint:
        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。",
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_model: "xiyan_sql_qwencoder_7b",
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available: false,
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready: true,
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions: false,
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code: 403,
      full_verify_release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code: 30001,
      full_verify_release_scorecard_runtime_feedback_record_count: 55,
      full_verify_release_scorecard_runtime_feedback_provider_mix_ready: false,
      full_verify_release_scorecard_runtime_feedback_export_db_refresh_ok: false,
      full_verify_release_scorecard_runtime_feedback_export_db_refresh_error_type: "OperationalError",
      full_verify_release_scorecard_runtime_feedback_export_db_refresh_message:
        "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
      full_verify_release_scorecard_runtime_feedback_export_system_database_url_redacted:
        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql",
      full_verify_release_scorecard_runtime_feedback_export_system_database_driver: "postgresql+psycopg",
      full_verify_release_scorecard_runtime_feedback_export_system_database_database: "insightsql",
      full_verify_release_scorecard_runtime_feedback_export_record_count: 55,
      full_verify_release_scorecard_runtime_feedback_export_preference_record_count: 55,
      full_verify_release_scorecard_runtime_feedback_export_revision_record_count: 14,
      full_verify_release_scorecard_runtime_feedback_model_backed_record_count: 0,
      full_verify_release_scorecard_runtime_feedback_target_model_backed_record_count: 10,
      full_verify_release_scorecard_runtime_feedback_remaining_model_backed_record_count: 10,
      full_verify_release_scorecard_runtime_feedback_collection_plan_requires_new_sessions: true,
      full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: 12,
      full_verify_release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count: 2,
      full_verify_release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: 0,
      full_verify_release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: 2,
      full_verify_release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: true,
      full_verify_release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: 10,
      full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: 10,
      full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: 2,
      full_verify_release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: 3,
      release_scorecard_runtime_feedback_model_backed_preflight_ready: false,
      release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: "api",
      release_scorecard_runtime_feedback_model_backed_preflight_message: "远程 API 对话补全预检失败：HTTP 403。",
      release_scorecard_runtime_feedback_model_backed_preflight_remediation_hint:
        "远程 API 账户余额或额度不足；请充值、提升额度或切换到可用的统一远程 API 配置后重新刷新训练运营资产。",
      release_scorecard_runtime_feedback_model_backed_preflight_local_model: "xiyan_sql_qwencoder_7b",
      release_scorecard_runtime_feedback_model_backed_preflight_local_selected_model_available: false,
      release_scorecard_runtime_feedback_model_backed_preflight_local_project_ready: true,
      release_scorecard_runtime_feedback_model_backed_preflight_local_supports_chat_completions: false,
      release_scorecard_runtime_feedback_model_backed_preflight_remote_api_configured: true,
      release_scorecard_runtime_feedback_model_backed_preflight_remote_api_reachable: false,
      release_scorecard_runtime_feedback_model_backed_preflight_remote_api_http_status_code: 403,
      release_scorecard_runtime_feedback_model_backed_preflight_remote_api_error_code: 30001,
      runtime_feedback_export_db_refresh_ok: false,
      runtime_feedback_export_db_refresh_error_type: "OperationalError",
      runtime_feedback_export_db_refresh_message:
        "System database unavailable; refreshed governance reports from existing runtime feedback artifacts.",
      runtime_feedback_export_system_database_url_redacted:
        "postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql",
      runtime_feedback_export_system_database_driver: "postgresql+psycopg",
      runtime_feedback_export_system_database_database: "insightsql",
      runtime_feedback_export_record_count: 1,
      runtime_feedback_export_preference_record_count: 1,
      runtime_feedback_export_revision_record_count: 1,
      real_holdout_source_sufficient: false,
      real_holdout_source_gap: 40,
      demo_holdout_source_sufficient: true,
      demo_holdout_source_gap: 0,
      real_approved_model_backed_unique_question_count: 5,
      real_candidate_model_backed_unique_question_count: 0,
      model_backed_unique_question_count: 0,
      model_backed_unique_question_source: "approved_holdout_dataset",
      real_candidate_included_count: 0,
      real_candidate_included_unique_question_count: 0,
      real_candidate_skipped_non_model_backed_count: 50,
      real_candidate_skipped_duplicate_count: 38,
      real_invalid_derived_candidate_count: 2,
      real_invalid_derived_candidate_reason_distribution: {
        缺少来源分类字段: 1,
        "target_ir 不是对象": 1,
      },
      real_holdout_standalone_ready_unique_question_count: 0,
      real_holdout_standalone_ready_source_gap: 40,
      real_holdout_collection_plan_target_model_backed_unique_question_count: 40,
      real_holdout_collection_plan_current_model_backed_unique_question_count: 0,
      real_holdout_collection_plan_remaining_model_backed_unique_question_count: 40,
      real_holdout_collection_plan_current_session_unique_question_count: 2,
      real_holdout_collection_plan_session_only_smoke_target_record_count: 10,
      real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound: 10,
      real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap: 30,
      real_holdout_collection_plan_requires_additional_question_collection_after_smoke: true,
      real_holdout_collection_plan_requires_model_backed_session_exports: true,
      real_holdout_collection_plan_candidate_refresh_can_clear_gap: false,
      missing_session_export_dir_count: 1,
      missing_session_export_dirs: ["modeling/exports/sessions-local"],
      release_scorecard_runtime_feedback_result_quality_status: "review",
      release_scorecard_runtime_feedback_result_quality_message: "发布反馈质量仍需人工复核。",
      release_scorecard_runtime_feedback_result_quality_feedback_count: 5,
      release_scorecard_runtime_feedback_result_quality_needs_review_count: 0,
      release_scorecard_runtime_feedback_result_quality_review_action_count: 3,
      release_scorecard_runtime_feedback_result_quality_review_clear: true,
      release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution: {
        semantic_context: 4,
        trace_events: 6,
      },
      release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution: {
        repair_attempts: 2,
        sql_generation_provenance: 2,
      },
      release_scorecard_runtime_feedback_trusted_observability_missing_record_count: 2,
      release_scorecard_runtime_feedback_trusted_observability_coverage_clear: false,
      release_scorecard_runtime_feedback_trusted_observability_status: "review",
      release_scorecard_runtime_feedback_trusted_observability_message: "发布反馈可信观测缺失执行证据。",
      release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_metric_count: 8,
        semantic_schema_warning_count: 2,
      },
      release_scorecard_runtime_feedback_trusted_observability_trace_failure_record_count: 1,
      release_scorecard_runtime_feedback_trusted_observability_trace_failure_samples: [
        "trace-runtime / execution / failed / SQL execution failed / SQLITE_ERROR",
      ],
      release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: {
        semantic_context: 20,
        trace_events: 20,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: {
        safety_decisions: 2,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count: 2,
      release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear: false,
      release_scorecard_runtime_feedback_training_pack_trusted_observability_status: "review",
      release_scorecard_runtime_feedback_training_pack_trusted_observability_message:
        "发布训练包可信观测缺失训练证据。",
      release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_metric_count: 20,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution: {
        fill_safety_decisions: 2,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: 2,
      release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples: [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
      ],
      release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_record_count: 1,
      release_scorecard_runtime_feedback_skipped_result_quality_trace_failure_samples: [
        "trace-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
      ],
      release_scorecard_runtime_feedback_quarantined_needs_review_count: 3,
      release_scorecard_runtime_feedback_warning_code_distribution: {
        chart_dataset_ref_drift: 2,
        insight_evidence_ref_drift: 1,
      },
      release_scorecard_runtime_feedback_warning_label_distribution: {
        交付自定义复核信号: 2,
        洞察引用漂移: 1,
      },
      release_scorecard_runtime_feedback_failed_trace_stage_distribution: {
        insight: 2,
        sql_execution: 1,
      },
      release_scorecard_runtime_feedback_result_quality_quarantine_clear: false,
      release_scorecard_runtime_feedback_result_quality_review_count: 1,
      release_scorecard_runtime_feedback_quality_gate_clear: false,
      runtime_feedback_model_backed_record_count: 2,
      runtime_feedback_target_model_backed_record_count: 10,
      runtime_feedback_remaining_model_backed_record_count: 8,
      release_scorecard_runtime_feedback_collection_gap_blocker_count: 2,
      release_scorecard_runtime_feedback_collection_gap_blockers: [
        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "preference 目标为 10 条，当前仅 1 条，仍缺 9 条。",
      ],
      release_scorecard_runtime_feedback_collection_gap_message:
        "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。",
      release_scorecard_runtime_feedback_collection_plan_requires_new_sessions: false,
      release_scorecard_runtime_feedback_collection_plan_minimum_new_session_count: 0,
      release_scorecard_runtime_feedback_collection_plan_queued_session_candidate_count: 47,
      release_scorecard_runtime_feedback_collection_plan_model_backed_queued_session_candidate_count: 12,
      release_scorecard_runtime_feedback_collection_plan_non_model_backed_queued_session_candidate_count: 35,
      release_scorecard_runtime_feedback_collection_plan_requires_model_backed_sessions: true,
      release_scorecard_runtime_feedback_collection_plan_minimum_new_model_backed_session_count: 8,
      release_scorecard_runtime_feedback_collection_plan_remaining_record_count: 44,
      release_scorecard_runtime_feedback_collection_plan_remaining_preference_count: 4,
      release_scorecard_runtime_feedback_collection_plan_remaining_revision_count: 9,
      release_scorecard_runtime_feedback_collection_plan_needs_preference_labels: true,
      release_scorecard_runtime_feedback_collection_plan_needs_revision_labels: true,
      release_scorecard_runtime_feedback_collection_workbook_planned_feedback_record_count: 44,
      release_scorecard_runtime_feedback_collection_workbook_planned_preference_label_count: 4,
      release_scorecard_runtime_feedback_collection_workbook_planned_revision_label_count: 9,
    },
    security_baseline: {
      summary: {
        ready: true,
        ready_check_count: 5,
        check_count: 5,
      },
      checks: [],
    },
    acceptance_checks: [],
    report_snapshots: [],
    documentation_assets: [],
    snapshot_drift: [],
    report_metadata_gaps: {},
    result_quality_warning_labels: {
      chart_dataset_ref_drift: "后端图表数据集引用漂移",
    },
    failure_attribution_stage_catalog: [
      { key: "sql_execution", label: "后端 SQL 执行" },
      { key: "insight", label: "后端洞察生成" },
    ],
    trusted_observability_evidence_type_labels: {
      semantic_context: "服务端语义上下文",
      safety_decisions: "服务端安全决策",
    },
    trusted_observability_review_action_labels: {
      fill_safety_decisions: "服务端补齐安全决策",
    },
    trusted_observability_semantic_evidence_labels: {
      semantic_schema_warning_count: "服务端 Schema 告警",
    },
    blockers: [
      {
        key: "release_scorecard_gate_open",
        level: "high",
        title: "发布门禁尚未清除",
        description: "全链验收的系统检查已通过，但发布门禁尚未进入就绪：发布门禁状态 需复核，阻塞项 4 项。",
      },
      {
        key: "release_scorecard_runtime_feedback_quality_gate",
        level: "high",
        title: "发布反馈质量门禁尚未清除",
        description: "发布评分卡仍提示运行反馈结果质量或训练隔离待复核。",
      },
      {
        key: "release_scorecard_runtime_feedback_collection_gap",
        level: "high",
        title: "运行反馈采集缺口仍阻断发布",
        description: "发布评分卡仍提示运行反馈采集目标未达标。",
      },
    ],
    next_actions: [
      {
        key: "review_release_feedback_quality_gate",
        label: "先清理发布反馈质量门禁",
        target: "training-ops",
        reason: "交付前应先处理发布评分卡中的结果质量复核和训练隔离证据。",
      },
    ],
  });

  apiMock.getDeliveryCenterBriefing.mockResolvedValue({
    exported_at: "2026-06-20T00:00:00Z",
    current_stage: "release_quality_review_required",
    stage_summary: [],
    blockers: [],
    next_actions: [],
    recommended_commands: recommendedCommands,
    documentation_targets: [],
    report_targets: [],
    metrics: {},
  });

  apiMock.getDeliveryCenterHandoff.mockResolvedValue({
    exported_at: "2026-06-20T00:00:00Z",
    briefing: {
      exported_at: "2026-06-20T00:00:00Z",
      current_stage: "release_quality_review_required",
      stage_summary: [],
      blockers: [],
      next_actions: [],
      recommended_commands: recommendedCommands,
      documentation_targets: [],
      report_targets: [],
      metrics: {},
    },
    operational_highlights: [],
    export_targets: [],
    evidence_summary: {},
  });
}

describe("DeliveryCenterPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockDeliveryCenterGatePayload();
  });

  it("keeps developer commands out of the production delivery view", async () => {
    mockDeliveryCenterGatePayload([
      {
        label: "启动本地模型服务",
        command: "make start-local-llm-vllm",
        reason: "启动本地 OpenAI-compatible 模型服务。",
      },
      {
        label: "验证本地模型服务",
        command: "make verify-local-llm",
        reason: "验证本地模型探测链路。",
      },
      {
        label: "修复模型驱动运行预检",
        command:
          "INSIGHTSQL_LLM_BACKEND=local_api PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. uv run --project apps/api python -m evaluation.workflows.refresh_training_ops_assets",
        reason: "刷新训练运营资产与发布评分卡预检证据。",
      },
      {
        label: "采集模型驱动查询会话并刷新导出",
        command:
          "INSIGHTSQL_LLM_BACKEND=local_api PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. uv run --project apps/api python tools/dev/run_runtime_feedback_smoke.py --target-records 10 --require-model-backed --session-only --refresh-assets",
        reason: "补足模型驱动会话来源。",
      },
      {
        label: "补录真实派生候选问题",
        command: "EDIT configs/evaluation/real_holdout_derived_candidates.json",
        reason: "补齐真实派生候选问题来源证据。",
      },
      {
        label: "全链验收",
        command:
          "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=apps/api:. uv run --project apps/api python tools/dev/full_verify.py",
        reason: "重跑完整验收门禁。",
      },
    ]);

    render(<DeliveryCenterPanel actorRole="admin" />);
    expect(await screen.findByText("当前版本不建议交付")).toBeInTheDocument();
    expect(screen.queryByText("交付命令与后续动作")).not.toBeInTheDocument();
    expect(screen.queryByText("make start-local-llm-vllm")).not.toBeInTheDocument();
    expect(screen.queryByText("EDIT configs/evaluation/real_holdout_derived_candidates.json")).not.toBeInTheDocument();
  });

  it("shows one authoritative delivery verdict before the detailed evidence", async () => {
    render(<DeliveryCenterPanel actorRole="admin" />);

    expect(await screen.findByText("当前版本不建议交付")).toBeInTheDocument();
    expect(screen.getByText("不可交付")).toBeInTheDocument();
    expect(screen.getByText(/核心验收或发布门禁尚未通过/)).toBeInTheDocument();

    const evidenceSummary = screen.getByText("完整门禁、验收与报告证据");
    expect(evidenceSummary.closest("details")).not.toHaveAttribute("open");
  });

  it("distinguishes a load failure from a missing delivery snapshot", async () => {
    apiMock.getDeliveryCenterSummary.mockRejectedValue(new Error("交付接口不可达"));

    render(<DeliveryCenterPanel actorRole="admin" />);

    expect(await screen.findByText("交付中心暂不可用")).toBeInTheDocument();
    expect(screen.getByText("交付接口不可达")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新加载" })).toBeInTheDocument();
  });

  it("renders 发布评分卡运行反馈质量门禁 evidence", async () => {
    render(<DeliveryCenterPanel actorRole="admin" />);

    expect(await screen.findByText("发布反馈质量门禁")).toBeInTheDocument();
    fireEvent.click(screen.getByText("完整门禁、验收与报告证据"));
    expect(screen.getByText("需复核发布质量")).toBeInTheDocument();
    expect(screen.queryByText("release_quality_review_required")).not.toBeInTheDocument();
    expect(screen.getByText("发布门禁尚未清除")).toBeInTheDocument();
    expect(screen.getByText("全链验收发布门禁")).toBeInTheDocument();
    expect(screen.queryByText("full verify 发布门禁")).not.toBeInTheDocument();
    expect(screen.getByText("未通过 · 需复核")).toBeInTheDocument();
    expect(screen.queryByText("未通过 · review")).not.toBeInTheDocument();
    expect(screen.queryByText(/status=review|状态 review|blockers=4/)).not.toBeInTheDocument();
    expect(screen.getByText("发布门禁复核项")).toBeInTheDocument();
    expect(screen.getByText("3 项")).toBeInTheDocument();
    expect(screen.getByText("发布门禁阻塞项")).toBeInTheDocument();
    expect(screen.getByText("4 项")).toBeInTheDocument();
    expect(screen.getByText("发布门禁阻塞明细")).toBeInTheDocument();
    expect(screen.getByText(/真实训练执行证据尚未通过确认/)).toBeInTheDocument();
    expect(screen.getByText(/模型驱动运行预检未通过/)).toBeInTheDocument();
    expect(screen.getByText("发布门禁复核说明")).toBeInTheDocument();
    expect(screen.getByText(/缺少足够模型驱动反馈/)).toBeInTheDocument();
    expect(screen.getByText("运行反馈阻塞明细")).toBeInTheDocument();
    expect(screen.getAllByText(/运行反馈目标为 50 条/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/偏好反馈目标为 10 条/).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/runtime feedback 目标为 50 条/)).not.toBeInTheDocument();
    expect(screen.queryByText(/preference 目标为 10 条/)).not.toBeInTheDocument();
    expect(screen.getByText("发布门禁源池缺口")).toBeInTheDocument();
    expect(screen.getAllByText("40 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁源池目标")).toBeInTheDocument();
    expect(screen.getByText("发布门禁当前审核池")).toBeInTheDocument();
    expect(screen.getByText("0 条，待审 0 条，异常批准 0 条，未就绪")).toBeInTheDocument();
    expect(screen.getByText("发布门禁模型样本")).toBeInTheDocument();
    expect(screen.getByText("发布门禁已批准模型驱动")).toBeInTheDocument();
    expect(screen.getByText("发布门禁独立可用")).toBeInTheDocument();
    expect(screen.getByText("发布门禁真实源池采集计划")).toBeInTheDocument();
    expect(
      screen.getByText("目标 40 条，当前 5 条，剩余 35 条；探测最多新增 10 条，最好仍缺 25 条"),
    ).toBeInTheDocument();
    expect(screen.getByText("发布门禁真实源池采集判断")).toBeInTheDocument();
    expect(screen.getByText("需模型驱动会话导出，是；需继续补题，是；候选刷新可清缺口，否")).toBeInTheDocument();
    expect(screen.getByText("发布门禁模型预检")).toBeInTheDocument();
    expect(screen.getAllByText("未通过 · 统一远程 API").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁预检原因")).toBeInTheDocument();
    expect(screen.getAllByText(/远程 API 对话补全预检失败：HTTP 403/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁预检修复建议")).toBeInTheDocument();
    expect(screen.getAllByText(/远程 API 账户余额或额度不足/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁兼容模型")).toBeInTheDocument();
    expect(screen.getAllByText("xiyan_sql_qwencoder_7b").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁兼容模型可用性")).toBeInTheDocument();
    expect(screen.getAllByText("模型未加载").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁兼容运行环境")).toBeInTheDocument();
    expect(screen.getAllByText("项目就绪").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁兼容对话接口")).toBeInTheDocument();
    expect(screen.getAllByText("不支持").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁远程 API 状态码")).toBeInTheDocument();
    expect(screen.getAllByText("HTTP 403").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁远程 API 错误码")).toBeInTheDocument();
    expect(screen.getByText("发布门禁反馈总量")).toBeInTheDocument();
    expect(screen.getByText("发布门禁反馈数据库刷新")).toBeInTheDocument();
    expect(screen.getAllByText("使用既有产物 · 数据库操作异常").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁反馈数据库刷新原因")).toBeInTheDocument();
    expect(
      screen.getAllByText("系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁反馈数据源")).toBeInTheDocument();
    expect(
      screen.getAllByText("postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("发布门禁反馈导出计数")).toBeInTheDocument();
    expect(screen.getByText("反馈 55 / 偏好 55 / 修订 14")).toBeInTheDocument();
    expect(screen.queryByText(/insightsql:secret/)).not.toBeInTheDocument();
    expect(screen.getByText("发布门禁模型驱动反馈")).toBeInTheDocument();
    expect(screen.getByText("0 / 10，剩余 10 条")).toBeInTheDocument();
    expect(screen.getByText("发布门禁反馈来源")).toBeInTheDocument();
    expect(screen.getByText("来源未就绪")).toBeInTheDocument();
    expect(screen.getByText("兼容模型")).toBeInTheDocument();
    expect(screen.getByText("兼容模型可用性")).toBeInTheDocument();
    expect(screen.getByText("兼容运行环境")).toBeInTheDocument();
    expect(screen.getByText("兼容对话接口")).toBeInTheDocument();
    expect(screen.getByText("发布门禁采集队列")).toBeInTheDocument();
    expect(screen.getByText("2 个，模型驱动 0 个，非模型驱动 2 个")).toBeInTheDocument();
    expect(screen.getByText("发布门禁会话缺口")).toBeInTheDocument();
    expect(screen.getByText("至少 12 个")).toBeInTheDocument();
    expect(screen.getByText("发布门禁模型驱动会话缺口")).toBeInTheDocument();
    expect(screen.getByText("至少 10 个")).toBeInTheDocument();
    expect(screen.getByText("发布门禁工作簿排程")).toBeInTheDocument();
    expect(screen.getByText("反馈 10 条，偏好 2 条，修订 3 条")).toBeInTheDocument();
    expect(screen.queryByText("未通过 · api")).not.toBeInTheDocument();
    expect(screen.queryByText("review")).not.toBeInTheDocument();
    expect(screen.getByText("门禁反馈样本")).toBeInTheDocument();
    expect(screen.getByText("结果质量说明")).toBeInTheDocument();
    expect(screen.getByText("发布反馈质量仍需人工复核。")).toBeInTheDocument();
    expect(screen.getByText("门禁复核行动")).toBeInTheDocument();
    expect(screen.getByText("门禁训练隔离")).toBeInTheDocument();
    expect(screen.getByText("门禁待复核项")).toBeInTheDocument();
    expect(screen.getByText("隔离未清除")).toBeInTheDocument();
    expect(screen.getByText("1 项")).toBeInTheDocument();
    expect(screen.getByText("采集缺口")).toBeInTheDocument();
    expect(screen.getByText("采集缺口明细")).toBeInTheDocument();
    expect(screen.getByText("采集缺口说明")).toBeInTheDocument();
    expect(screen.getByText("运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。")).toBeInTheDocument();
    expect(screen.getAllByText("2 项").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("模型后端预检")).toBeInTheDocument();
    expect(screen.getByText("模型驱动反馈缺口")).toBeInTheDocument();
    expect(screen.getByText("2 / 10，剩余 8 条")).toBeInTheDocument();
    expect(screen.getByText("反馈数据库刷新")).toBeInTheDocument();
    expect(screen.getAllByText("使用既有产物 · 数据库操作异常").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("反馈数据库刷新原因")).toBeInTheDocument();
    expect(
      screen.getAllByText("系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("feedback DB 刷新")).not.toBeInTheDocument();
    expect(screen.queryByText("使用既有产物 · OperationalError")).not.toBeInTheDocument();
    expect(screen.queryByText("fallback · OperationalError")).not.toBeInTheDocument();
    expect(screen.queryByText(/System database unavailable/)).not.toBeInTheDocument();
    expect(screen.queryByText(/existing runtime feedback artifacts/)).not.toBeInTheDocument();
    expect(screen.getByText("反馈数据源")).toBeInTheDocument();
    expect(screen.queryByText("feedback 数据源")).not.toBeInTheDocument();
    expect(
      screen.getAllByText("postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("反馈导出计数")).toBeInTheDocument();
    expect(screen.getByText("反馈 1 / 偏好 1 / 修订 1")).toBeInTheDocument();
    expect(screen.queryByText("feedback 导出计数")).not.toBeInTheDocument();
    expect(screen.queryByText("feedback 1 / preference 1 / revision 1")).not.toBeInTheDocument();
    expect(screen.getAllByText("未通过 · 统一远程 API").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("未通过 · api")).not.toBeInTheDocument();
    expect(screen.getByText("预检原因")).toBeInTheDocument();
    expect(screen.getAllByText(/远程 API 对话补全预检失败：HTTP 403/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("预检修复建议")).toBeInTheDocument();
    expect(screen.getAllByText(/远程 API 账户余额或额度不足/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("远程 API 配置")).toBeInTheDocument();
    expect(screen.getByText("已配置")).toBeInTheDocument();
    expect(screen.getByText("远程 API 连通性")).toBeInTheDocument();
    expect(screen.getByText("不可达")).toBeInTheDocument();
    expect(screen.getByText("远程 API 状态码")).toBeInTheDocument();
    expect(screen.getAllByText("HTTP 403").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("远程 API 错误码")).toBeInTheDocument();
    expect(screen.getAllByText("30001").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/api\.example\.test/)).not.toBeInTheDocument();
    expect(screen.queryByText(/provider\/model-a/)).not.toBeInTheDocument();
    expect(screen.queryByText("远程 API 错误正文")).not.toBeInTheDocument();
    expect(screen.queryByText(/code 30001/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Sorry, your account balance is insufficient/)).not.toBeInTheDocument();
    expect(screen.getByText("真实源池状态")).toBeInTheDocument();
    expect(screen.getByText("源池不足")).toBeInTheDocument();
    expect(screen.getByText("真实源池缺口")).toBeInTheDocument();
    expect(screen.getAllByText("40 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("模型驱动源问题")).toBeInTheDocument();
    expect(screen.getByText("源问题来源")).toBeInTheDocument();
    expect(screen.getByText("已批准评测集")).toBeInTheDocument();
    expect(screen.getByText("已批准模型驱动")).toBeInTheDocument();
    expect(screen.getByText("真实候选纳入")).toBeInTheDocument();
    expect(screen.getByText("0 条 / 0 问")).toBeInTheDocument();
    expect(screen.getByText("候选过滤")).toBeInTheDocument();
    expect(screen.getByText("非模型驱动 50 条 / 重复 38 条")).toBeInTheDocument();
    expect(screen.getByText("派生候选无效记录")).toBeInTheDocument();
    expect(screen.getByText("2 条 · 缺少来源分类字段: 1 · target_ir 不是对象: 1")).toBeInTheDocument();
    expect(screen.getByText("独立可用源池")).toBeInTheDocument();
    expect(screen.queryByText("standalone-ready 源池")).not.toBeInTheDocument();
    expect(screen.getByText(/0 条 \/ 缺口 40 条/)).toBeInTheDocument();
    expect(screen.getByText("真实源池采集计划")).toBeInTheDocument();
    expect(
      screen.getByText("目标 40 条，当前 0 条，剩余 40 条；探测最多新增 10 条，最好仍缺 30 条"),
    ).toBeInTheDocument();
    expect(screen.getByText("缺失会话导出")).toBeInTheDocument();
    expect(screen.queryByText("缺失 session exports")).not.toBeInTheDocument();
    expect(screen.getByText(/modeling\/exports\/sessions-local/)).toBeInTheDocument();
    expect(screen.getByText("采集计划")).toBeInTheDocument();
    expect(screen.getByText("继续处理队列候选")).toBeInTheDocument();
    expect(screen.getByText("新增会话缺口")).toBeInTheDocument();
    expect(screen.getByText("至少 0 个")).toBeInTheDocument();
    expect(screen.getByText("队列候选")).toBeInTheDocument();
    expect(screen.getByText("47 个")).toBeInTheDocument();
    expect(screen.getByText("模型驱动队列候选")).toBeInTheDocument();
    expect(screen.getByText("12 个")).toBeInTheDocument();
    expect(screen.getByText("模型驱动会话缺口")).toBeInTheDocument();
    expect(screen.getByText("至少 8 个")).toBeInTheDocument();
    expect(screen.getByText("规则队列候选")).toBeInTheDocument();
    expect(screen.getByText("35 个")).toBeInTheDocument();
    expect(screen.getByText("偏好标签缺口")).toBeInTheDocument();
    expect(screen.getByText("修订反馈缺口")).toBeInTheDocument();
    expect(screen.queryByText("preference 缺口")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 缺口")).not.toBeInTheDocument();
    expect(screen.getAllByText("4 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("9 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("反馈排程")).toBeInTheDocument();
    expect(screen.getByText("偏好标签排程")).toBeInTheDocument();
    expect(screen.getByText("修订反馈排程")).toBeInTheDocument();
    expect(screen.queryByText("preference 排程")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 排程")).not.toBeInTheDocument();
    expect(screen.getByText("44 条")).toBeInTheDocument();
    expect(screen.getAllByText(/运行反馈目标为 50 条/).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/runtime feedback 目标为 50 条/)).not.toBeInTheDocument();
    expect(screen.getByText("发布复核信号")).toBeInTheDocument();
    expect(screen.getByText("可信观测状态")).toBeInTheDocument();
    expect(screen.getAllByText("需复核").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("可信观测证据类型")).toBeInTheDocument();
    expect(screen.getByText("发布语义证据计数")).toBeInTheDocument();
    expect(screen.getByText("发布失败阶段")).toBeInTheDocument();
    expect(screen.queryByText("发布 trace stages")).not.toBeInTheDocument();
    expect(screen.getByText(/交付自定义复核信号: 2/)).toBeInTheDocument();
    expect(screen.getByText(/洞察引用漂移: 1/)).toBeInTheDocument();
    expect(screen.queryByText(/后端图表数据集引用漂移: 2/)).not.toBeInTheDocument();
    expect(screen.queryByText(/chart_dataset_ref_drift: 2/)).not.toBeInTheDocument();
    expect(screen.getByText(/服务端语义上下文: 4/)).toBeInTheDocument();
    expect(screen.getByText(/Trace 事件: 6/)).toBeInTheDocument();
    expect(screen.getByText("可信观测缺失")).toBeInTheDocument();
    expect(screen.getByText("2 条")).toBeInTheDocument();
    expect(screen.getByText("可信观测缺失证据")).toBeInTheDocument();
    expect(screen.getByText(/修复尝试: 2/)).toBeInTheDocument();
    expect(screen.getByText(/SQL 生成证据: 2/)).toBeInTheDocument();
    expect(screen.getByText("可信观测准入")).toBeInTheDocument();
    expect(screen.getByText("证据未补齐")).toBeInTheDocument();
    expect(screen.getByText(/命中指标: 8/)).toBeInTheDocument();
    expect(screen.getByText(/服务端 Schema 告警: 2/)).toBeInTheDocument();
    expect(screen.getByText("可信观测失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText("失败轨迹 1 条")).toBeInTheDocument();
    expect(screen.getByText(/trace-runtime \/ SQL 执行 \/ failed/)).toBeInTheDocument();
    expect(screen.queryByText(/trace-runtime \/ execution \/ failed/)).not.toBeInTheDocument();
    expect(screen.getByText("可信观测说明")).toBeInTheDocument();
    expect(screen.getByText("发布反馈可信观测缺失执行证据。")).toBeInTheDocument();
    expect(screen.getByText("训练包可信观测状态")).toBeInTheDocument();
    expect(screen.getByText("训练包可信准入")).toBeInTheDocument();
    expect(screen.getByText("训练包证据未补齐")).toBeInTheDocument();
    expect(screen.getByText("训练包证据类型")).toBeInTheDocument();
    expect(screen.getByText("训练包缺失证据")).toBeInTheDocument();
    expect(screen.getAllByText(/服务端安全决策: 2/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("训练包语义证据计数")).toBeInTheDocument();
    expect(screen.getByText(/命中指标: 20/)).toBeInTheDocument();
    expect(screen.getByText("训练包可信审查动作")).toBeInTheDocument();
    expect(screen.getByText(/服务端补齐安全决策: 2/)).toBeInTheDocument();
    expect(screen.getByText("训练包失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText("失败轨迹 2 条")).toBeInTheDocument();
    expect(screen.getByText(/trace-pref \/ 可视化 \/ failed/)).toBeInTheDocument();
    expect(screen.getByText(/trace-rev \/ SQL 执行 \/ blocked/)).toBeInTheDocument();
    expect(screen.getByText("训练包可信观测说明")).toBeInTheDocument();
    expect(screen.getByText("发布训练包可信观测缺失训练证据。")).toBeInTheDocument();
    expect(screen.getByText("隔离失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText("隔离样本 1 条")).toBeInTheDocument();
    expect(screen.getByText(/trace-skip \/ 洞察生成 \/ blocked/)).toBeInTheDocument();
    expect(screen.getByText(/后端洞察生成: 2/)).toBeInTheDocument();
    expect(screen.getByText(/后端 SQL 执行: 1/)).toBeInTheDocument();
    expect(screen.queryByText(/sql_execution: 1/)).not.toBeInTheDocument();
    expect(screen.queryByText(/semantic_context/)).not.toBeInTheDocument();
    expect(screen.queryByText(/repair_attempts/)).not.toBeInTheDocument();
    expect(screen.getByText("交付就绪")).toBeInTheDocument();
    expect(screen.getAllByText("否").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("系统验证")).toBeInTheDocument();
    expect(screen.getByText("完整发布门禁")).toBeInTheDocument();
    expect(screen.getByText("最近全链验收")).toBeInTheDocument();
    expect(screen.queryByText("最近完整验证")).not.toBeInTheDocument();
    expect(screen.getByText("训练执行状态")).toBeInTheDocument();
    expect(screen.getByText("状态已记录")).toBeInTheDocument();
    expect(screen.getByText("训练执行证据")).toBeInTheDocument();
    expect(screen.getByText("证据未观察")).toBeInTheDocument();
    expect(screen.getByText("训练执行确认")).toBeInTheDocument();
    expect(screen.getByText("未确认")).toBeInTheDocument();
    expect(screen.queryByText("latest_training_execution_evidence_observed")).not.toBeInTheDocument();
    expect(screen.queryByText("latest_training_execution_state_observed")).not.toBeInTheDocument();
    expect(screen.queryByText("latest_training_execution_confirmed")).not.toBeInTheDocument();
    expect(screen.queryByText("证据已记录")).not.toBeInTheDocument();
    expect(screen.queryByText("证据未确认")).not.toBeInTheDocument();
    expect(screen.getAllByText("是").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("false")).not.toBeInTheDocument();
    expect(screen.queryByText("true")).not.toBeInTheDocument();
    expect(screen.getByText("反馈数据库刷新")).toBeInTheDocument();
    expect(screen.getAllByText("使用既有产物 · 数据库操作异常").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("fallback · OperationalError")).not.toBeInTheDocument();
  });
});
