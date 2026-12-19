// 前端测试：覆盖训练运营治理页对运行反馈结果质量复核指标的展示契约。

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { TrainingOpsSummary } from "../../../types/api";
import { TrainingOpsGovernance } from "./TrainingOpsGovernance";

function expandGovernanceDetails() {
  fireEvent.click(screen.getByRole("button", { name: /完整治理证据/ }));
}

function buildPayload(): TrainingOpsSummary {
  return {
    summary: {
      runtime_feedback_record_count: 12,
      runtime_feedback_helpful_rate: 0.5,
      runtime_feedback_result_quality_feedback_record_count: 4,
      runtime_feedback_result_quality_needs_review_record_count: 3,
      runtime_feedback_result_quality_review_action_record_count: 2,
      runtime_feedback_trusted_observability_observed_record_count: 6,
      runtime_feedback_trusted_observability_missing_record_count: 2,
      runtime_feedback_trusted_observability_observed_rate: 0.5,
      runtime_feedback_trusted_observability_coverage_clear: false,
      runtime_feedback_trusted_observability_evidence_type_distribution: {
        semantic_context: 4,
        trace_events: 6,
      },
      runtime_feedback_trusted_observability_missing_evidence_distribution: {
        repair_attempts: 2,
        sql_generation_provenance: 2,
      },
      runtime_feedback_trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_metric_count: 3,
        semantic_schema_warning_count: 1,
      },
      runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: {
        repair_attempts: 1,
        semantic_context: 5,
      },
      runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: {
        repair_attempts: 2,
        safety_decisions: 1,
      },
      runtime_feedback_training_pack_trusted_observability_coverage_clear: false,
      runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_dimension_count: 2,
        semantic_matched_metric_count: 4,
      },
      runtime_feedback_training_pack_trusted_observability_review_action_distribution: {
        fill_repair_attempts: 2,
        fill_safety_decisions: 1,
      },
      runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: 2,
      runtime_feedback_training_pack_trusted_observability_trace_failure_samples: [
        "trace-pref / visualization / failed / 图表推荐失败 / CHART_SPEC_ERROR",
        "trace-rev / execution / blocked / 审批等待超时 / TASK_TIMEOUT",
      ],
      runtime_feedback_skipped_result_quality_needs_review_count: 3,
      runtime_feedback_skipped_result_quality_warning_code_distribution: {
        chart_dataset_ref_drift: 2,
        insight_evidence_ref_drift: 1,
      },
      runtime_feedback_skipped_result_quality_warning_label_distribution: {
        训练包自定义复核信号: 2,
        洞察引用漂移: 1,
      },
      runtime_feedback_skipped_result_quality_failed_trace_stage_distribution: {
        semantic_grounding: 1,
        sql_execution: 2,
      },
      runtime_feedback_skipped_result_quality_trace_failure_record_count: 1,
      runtime_feedback_skipped_result_quality_trace_failure_samples: [
        "trace-skip / insight / blocked / 洞察证据不足 / INSIGHT_EVIDENCE_MISSING",
      ],
      release_scorecard_trace_event_coverage_status: "review",
      release_scorecard_trace_event_coverage_observed: 0.5,
      release_scorecard_safety_decision_coverage_status: "pass",
      release_scorecard_safety_decision_coverage_observed: 1,
      release_scorecard_safety_block_explanation_coverage_status: "review",
      release_scorecard_safety_block_explanation_coverage_observed: 0.75,
      release_scorecard_repair_attempt_contract_coverage_status: "review",
      release_scorecard_repair_attempt_contract_coverage_observed: 0.6,
      release_scorecard_trusted_observability_review_count: 3,
      release_scorecard_runtime_feedback_trusted_observability_evidence_type_distribution: {
        repair_attempts: 1,
        safety_decisions: 2,
      },
      release_scorecard_runtime_feedback_trusted_observability_missing_evidence_distribution: {
        repair_attempts: 2,
        sql_generation_provenance: 2,
      },
      release_scorecard_runtime_feedback_trusted_observability_missing_record_count: 2,
      release_scorecard_runtime_feedback_trusted_observability_coverage_clear: false,
      release_scorecard_runtime_feedback_trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_metric_count: 8,
        semantic_schema_warning_count: 2,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_status: "review",
      release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_count: 3,
      release_scorecard_runtime_feedback_training_pack_trusted_observability_coverage_clear: false,
      release_scorecard_runtime_feedback_training_pack_trusted_observability_evidence_type_distribution: {
        semantic_context: 7,
        trace_events: 7,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_missing_evidence_distribution: {
        repair_attempts: 3,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_review_action_distribution: {
        fill_repair_attempts: 3,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_semantic_evidence_count_distribution: {
        semantic_matched_dimension_count: 7,
      },
      release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_record_count: 2,
      release_scorecard_runtime_feedback_training_pack_trusted_observability_trace_failure_samples: [
        "trace-release-pack / repair / failed / 修复失败 / REPAIR_FAILED",
      ],
      release_scorecard_runtime_feedback_training_pack_trusted_observability_message:
        "发布训练包可信观测缺失证据。",
      release_scorecard_runtime_feedback_result_quality_status: "review",
      release_scorecard_runtime_feedback_result_quality_message: "发布反馈质量仍需人工复核。",
      release_scorecard_runtime_feedback_result_quality_feedback_count: 5,
      release_scorecard_runtime_feedback_result_quality_needs_review_count: 0,
      release_scorecard_runtime_feedback_result_quality_review_action_count: 3,
      release_scorecard_runtime_feedback_result_quality_review_clear: true,
      release_scorecard_runtime_feedback_quarantined_needs_review_count: 3,
      release_scorecard_runtime_feedback_warning_code_distribution: {
        chart_dataset_ref_drift: 2,
        insight_evidence_ref_drift: 1,
      },
      release_scorecard_runtime_feedback_warning_label_distribution: {
        发布自定义复核信号: 2,
        洞察引用漂移: 1,
      },
      release_scorecard_runtime_feedback_failed_trace_stage_distribution: {
        insight: 2,
        sql_execution: 1,
      },
      release_scorecard_runtime_feedback_result_quality_quarantine_clear: false,
      release_scorecard_runtime_feedback_result_quality_review_count: 1,
      release_scorecard_runtime_feedback_collection_gap_blocker_count: 2,
      release_scorecard_runtime_feedback_collection_gap_blockers: [
        "runtime feedback 目标为 50 条，当前仅 1 条，仍缺 49 条。",
        "model-backed feedback 目标为 10 条，当前仅 2 条，仍缺 8 条。",
      ],
      release_scorecard_runtime_feedback_collection_gap_message:
        "运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。",
      release_scorecard_runtime_feedback_model_backed_preflight_ready: false,
      release_scorecard_runtime_feedback_model_backed_preflight_backend_mode: "api",
      release_scorecard_runtime_feedback_model_backed_preflight_message:
        "远程 API 对话补全预检失败：HTTP 403。",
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
      release_scorecard_training_runtime_preflight_status: "review",
      release_scorecard_training_runtime_preflight_ok: false,
      release_scorecard_training_runtime_preflight_reason: "missing_executable",
      release_scorecard_training_runtime_preflight_executable: "conda",
      release_scorecard_training_runtime_preflight_message:
        "训练 Python 命令的可执行文件 `conda` 不存在或不可执行。",
      release_scorecard_training_runtime_preflight_remediation_hint:
        "训练 Python 命令缺少可执行文件 `conda`；请安装 conda、或设置 DLCV_PYTHON 指向可用 Python 命令后重新刷新训练运营资产。",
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
      real_holdout_target_unique_question_count: 40,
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
      runtime_feedback_model_backed_record_count: 2,
      runtime_feedback_target_model_backed_record_count: 10,
      runtime_feedback_remaining_model_backed_record_count: 8,
      real_invalid_derived_candidate_count: 2,
      real_invalid_derived_candidate_reason_distribution: {
        缺少来源分类字段: 1,
        "target_ir 不是对象": 1,
      },
      real_holdout_standalone_ready_unique_question_count: 0,
      real_holdout_standalone_ready_source_gap: 40,
      missing_session_export_dir_count: 1,
      missing_session_export_dirs: ["modeling/exports/sessions-local"],
    },
    training_data_summary: {},
    training_readiness_summary: {
      runtime_feedback_preference_count: 5,
      runtime_feedback_revision_count: 6,
    },
    project_readiness_summary: {},
    runtime_feedback_summary: {
      visualization_override_record_count: 1,
      result_quality_feedback_record_count: 4,
      result_quality_needs_review_record_count: 3,
      result_quality_review_action_record_count: 2,
      skipped_result_quality_needs_review_count: 3,
    },
    runtime_feedback_collection_workbook_summary: {
      candidate_count: 47,
      pending_count: 47,
      completed_count: 0,
      planned_feedback_record_count: 44,
      planned_preference_label_count: 4,
      planned_revision_label_count: 9,
      model_backed_new_session_task_count: 8,
      collection_plan: {
        requires_new_sessions: false,
        queued_session_candidate_count: 47,
        model_backed_queued_session_candidate_count: 12,
        non_model_backed_queued_session_candidate_count: 35,
        minimum_new_session_count: 0,
        requires_model_backed_sessions: true,
        minimum_new_model_backed_session_count: 8,
        remaining_preference_count: 4,
        remaining_revision_count: 9,
      },
    },
    data_governance_summary: {},
    holdout_review_summary: {},
    holdout_gap_summary: {
      real_source_collection_plan: {
        target_model_backed_unique_question_count: 40,
        current_model_backed_unique_question_count: 5,
        remaining_model_backed_unique_question_count: 35,
        session_only_smoke_target_record_count: 10,
        session_only_smoke_unique_question_upper_bound: 10,
        remaining_after_session_only_smoke_best_case_gap: 25,
        requires_additional_question_collection_after_smoke: true,
        requires_model_backed_session_exports: true,
        candidate_refresh_can_clear_gap: false,
      },
    },
    insight_evidence_calibration_summary: {},
    model_route_calibration_summary: {},
    llm_data_policy_summary: {},
    reports: {},
    guidance: {},
    result_quality_warning_labels: {
      chart_dataset_ref_drift: "后端图表数据集引用漂移",
    },
    failure_attribution_stage_catalog: [
      { key: "semantic_grounding", label: "后端语义定位" },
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
  };
}

describe("TrainingOpsGovernance", () => {
  it("renders runtime feedback result quality review metrics", () => {
    render(<TrainingOpsGovernance payload={buildPayload()} />);
    expandGovernanceDetails();

    expect(screen.getByText("结果质量反馈")).toBeInTheDocument();
    expect(screen.getByText("有帮助比例")).toBeInTheDocument();
    expect(screen.getByText("修订样本")).toBeInTheDocument();
    expect(screen.getByText("指令样本")).toBeInTheDocument();
    expect(screen.getByText("多轮样本")).toBeInTheDocument();
    expect(screen.getByText("监督样本")).toBeInTheDocument();
    expect(screen.getByText("待复核结果")).toBeInTheDocument();
    expect(screen.getByText("结果复核行动")).toBeInTheDocument();
    expect(screen.getByText("可信观测反馈")).toBeInTheDocument();
    expect(screen.getByText("可信观测缺失")).toBeInTheDocument();
    expect(screen.getByText("可信观测准入")).toBeInTheDocument();
    expect(screen.getByText("可信观测证据类型")).toBeInTheDocument();
    expect(screen.getByText("可信观测缺失证据")).toBeInTheDocument();
    expect(screen.getByText("可信语义证据")).toBeInTheDocument();
    expect(screen.getByText("训练包可信证据类型")).toBeInTheDocument();
    expect(screen.getByText("训练包缺失证据")).toBeInTheDocument();
    expect(screen.getByText("训练包可信准入")).toBeInTheDocument();
    expect(screen.getByText("训练包语义证据")).toBeInTheDocument();
    expect(screen.getByText("训练包可信审查动作")).toBeInTheDocument();
    expect(screen.getByText("训练包失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText(/失败轨迹 2 条/)).toBeInTheDocument();
    expect(screen.getByText(/trace-pref \/ 可视化 \/ failed/)).toBeInTheDocument();
    expect(screen.getByText(/trace-rev \/ SQL 执行 \/ blocked/)).toBeInTheDocument();
    expect(screen.getByText("发布可信观测缺失")).toBeInTheDocument();
    expect(screen.getByText("发布可信观测准入")).toBeInTheDocument();
    expect(screen.getByText("训练隔离待复核样本")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByText("6 · 50.0%")).toBeInTheDocument();
    expect(screen.getAllByText("2 条").length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("证据未补齐").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText(/服务端语义上下文: 4/)).toBeInTheDocument();
    expect(screen.getByText(/Trace 事件: 6/)).toBeInTheDocument();
    expect(screen.getAllByText(/修复尝试: 2/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/SQL 生成证据: 2/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/命中指标: 3/)).toBeInTheDocument();
    expect(screen.getByText(/服务端 Schema 告警: 1/)).toBeInTheDocument();
    expect(screen.getByText(/修复尝试: 1 · 服务端语义上下文: 5/)).toBeInTheDocument();
    expect(screen.getByText(/修复尝试: 2 · 服务端安全决策: 1/)).toBeInTheDocument();
    expect(screen.getByText(/命中维度: 2/)).toBeInTheDocument();
    expect(screen.getByText(/命中指标: 4/)).toBeInTheDocument();
    expect(screen.getByText(/补齐修复尝试: 2/)).toBeInTheDocument();
    expect(screen.getByText(/服务端补齐安全决策: 1/)).toBeInTheDocument();
    expect(screen.getAllByText("3").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("隔离复核信号")).toBeInTheDocument();
    expect(screen.getByText("隔离失败阶段")).toBeInTheDocument();
    expect(screen.getByText("隔离失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText(/隔离样本 1 条/)).toBeInTheDocument();
    expect(screen.getByText(/trace-skip \/ 洞察生成 \/ blocked/)).toBeInTheDocument();
    expect(screen.queryByText(/trace-skip \/ insight \/ blocked/)).not.toBeInTheDocument();
    expect(screen.getByText(/trace-pref \/ 可视化 \/ failed/)).toBeInTheDocument();
    expect(screen.getByText(/trace-rev \/ SQL 执行 \/ blocked/)).toBeInTheDocument();
    expect(screen.getByText(/训练包自定义复核信号: 2/)).toBeInTheDocument();
    expect(screen.getAllByText(/洞察引用漂移: 1/).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/后端图表数据集引用漂移: 2/)).not.toBeInTheDocument();
    expect(screen.queryByText(/chart_dataset_ref_drift: 2/)).not.toBeInTheDocument();
    expect(screen.getByText(/后端语义定位: 1/)).toBeInTheDocument();
    expect(screen.getAllByText(/后端 SQL 执行: 2/).length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/semantic_grounding: 1/)).not.toBeInTheDocument();
    expect(screen.queryByText(/sql_execution: 2/)).not.toBeInTheDocument();
    expect(screen.queryByText("helpful rate")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 样本")).not.toBeInTheDocument();
    expect(screen.queryByText("instruction mix")).not.toBeInTheDocument();
    expect(screen.queryByText("chat mix")).not.toBeInTheDocument();
    expect(screen.queryByText("supervised mix")).not.toBeInTheDocument();
    expect(screen.queryByText("隔离 trace stages")).not.toBeInTheDocument();
  });

  it("renders release trusted observability gate metrics", () => {
    render(<TrainingOpsGovernance payload={buildPayload()} />);
    expandGovernanceDetails();

    expect(screen.getByText("发布可信观测")).toBeInTheDocument();
    expect(screen.getByText("轨迹事件覆盖")).toBeInTheDocument();
    expect(screen.getByText("安全决策覆盖")).toBeInTheDocument();
    expect(screen.getByText("安全解释覆盖")).toBeInTheDocument();
    expect(screen.getByText("修复契约覆盖")).toBeInTheDocument();
    expect(screen.getByText("待复核观测门禁")).toBeInTheDocument();
    expect(screen.getByText("发布反馈证据类型")).toBeInTheDocument();
    expect(screen.getByText("发布缺失证据类型")).toBeInTheDocument();
    expect(screen.getByText("发布语义证据计数")).toBeInTheDocument();
    expect(screen.getByText("发布训练包可信观测状态")).toBeInTheDocument();
    expect(screen.getByText("发布训练包缺失证据")).toBeInTheDocument();
    expect(screen.getByText("3 项")).toBeInTheDocument();
    expect(screen.getByText("发布训练包可信准入")).toBeInTheDocument();
    expect(screen.getByText("发布训练包证据类型")).toBeInTheDocument();
    expect(screen.getByText(/Trace 事件: 7/)).toBeInTheDocument();
    expect(screen.getByText(/服务端语义上下文: 7/)).toBeInTheDocument();
    expect(screen.getByText("发布训练包缺失证据类型")).toBeInTheDocument();
    expect(screen.getByText(/^修复尝试: 3$/)).toBeInTheDocument();
    expect(screen.getByText("发布训练包复核行动")).toBeInTheDocument();
    expect(screen.getByText(/补齐修复尝试: 3/)).toBeInTheDocument();
    expect(screen.getByText("发布训练包语义证据")).toBeInTheDocument();
    expect(screen.getByText(/命中维度: 7/)).toBeInTheDocument();
    expect(screen.getByText("发布训练包失败轨迹样本")).toBeInTheDocument();
    expect(screen.getByText(/发布训练包 2 条/)).toBeInTheDocument();
    expect(screen.getByText(/trace-release-pack \/ 自动修复 \/ failed/)).toBeInTheDocument();
    expect(screen.getByText("发布训练包可信观测说明")).toBeInTheDocument();
    expect(screen.getByText("发布训练包可信观测缺失证据。")).toBeInTheDocument();
    expect(screen.queryByText(/trace-release-pack \/ repair \/ failed/)).not.toBeInTheDocument();
    expect(screen.queryByText(/fill_repair_attempts/)).not.toBeInTheDocument();
    expect(screen.getByText("50.0% · 需复核")).toBeInTheDocument();
    expect(screen.getByText("100.0% · 通过")).toBeInTheDocument();
    expect(screen.getByText("75.0% · 需复核")).toBeInTheDocument();
    expect(screen.getByText("60.0% · 需复核")).toBeInTheDocument();
    expect(screen.queryByText("50.0% · review")).not.toBeInTheDocument();
    expect(screen.queryByText("100.0% · pass")).not.toBeInTheDocument();
    expect(screen.getByText(/命中指标: 8/)).toBeInTheDocument();
    expect(screen.getByText(/服务端 Schema 告警: 2/)).toBeInTheDocument();
    expect(screen.getByText("3 个")).toBeInTheDocument();
    expect(screen.getByText(/修复尝试: 1 · 服务端安全决策: 2/)).toBeInTheDocument();
    expect(screen.getAllByText(/修复尝试: 2/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(/SQL 生成证据: 2/).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByText(/repair_attempts/)).not.toBeInTheDocument();
    expect(screen.queryByText(/sql_generation_provenance/)).not.toBeInTheDocument();
  });

  it("renders release scorecard runtime feedback quality gate metrics", () => {
    render(<TrainingOpsGovernance payload={buildPayload()} />);
    expandGovernanceDetails();

    expect(screen.getByText("发布反馈质量门禁")).toBeInTheDocument();
    expect(screen.getByText("发布门禁状态")).toBeInTheDocument();
    expect(screen.getAllByText("需复核").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("review")).not.toBeInTheDocument();
    expect(screen.getByText("门禁反馈样本")).toBeInTheDocument();
    expect(screen.getByText("结果质量说明")).toBeInTheDocument();
    expect(screen.getAllByText("发布反馈质量仍需人工复核。").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("门禁复核行动")).toBeInTheDocument();
    expect(screen.getByText("门禁训练隔离")).toBeInTheDocument();
    expect(screen.getByText("门禁待复核项")).toBeInTheDocument();
    expect(screen.getByText("隔离未清除")).toBeInTheDocument();
    expect(screen.getByText("1 项")).toBeInTheDocument();
    expect(screen.getByText("采集缺口")).toBeInTheDocument();
    expect(screen.getByText("采集缺口明细")).toBeInTheDocument();
    expect(screen.getByText("2 项")).toBeInTheDocument();
    expect(screen.getByText(/运行反馈目标为 50 条/)).toBeInTheDocument();
    expect(screen.queryByText(/runtime feedback 目标为 50 条/)).not.toBeInTheDocument();
    expect(screen.getByText("采集缺口说明")).toBeInTheDocument();
    expect(screen.getByText("运行反馈采集规模或训练反馈闭环仍未达到目标，不能作为发布依据。")).toBeInTheDocument();
    expect(screen.getByText("采集计划")).toBeInTheDocument();
    expect(screen.getByText("继续处理队列候选")).toBeInTheDocument();
    expect(screen.getByText("新增会话缺口")).toBeInTheDocument();
    expect(screen.getAllByText("0 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("队列候选")).toBeInTheDocument();
    expect(screen.getByText("47 条")).toBeInTheDocument();
    expect(screen.getByText("模型驱动队列候选")).toBeInTheDocument();
    expect(screen.getByText("12 条")).toBeInTheDocument();
    expect(screen.getByText("模型驱动会话缺口")).toBeInTheDocument();
    expect(screen.getByText("至少 8 条")).toBeInTheDocument();
    expect(screen.getByText("规则队列候选")).toBeInTheDocument();
    expect(screen.getByText("35 条")).toBeInTheDocument();
    expect(screen.getByText("偏好标签缺口")).toBeInTheDocument();
    expect(screen.getByText("修订反馈缺口")).toBeInTheDocument();
    expect(screen.queryByText("preference 缺口")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 缺口")).not.toBeInTheDocument();
    expect(screen.getAllByText("4 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("9 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("工作簿反馈排程")).toBeInTheDocument();
    expect(screen.getByText("工作簿偏好标签排程")).toBeInTheDocument();
    expect(screen.getByText("工作簿修订反馈排程")).toBeInTheDocument();
    expect(screen.queryByText("workbook 反馈排程")).not.toBeInTheDocument();
    expect(screen.queryByText("workbook preference 排程")).not.toBeInTheDocument();
    expect(screen.queryByText("workbook revision 排程")).not.toBeInTheDocument();
    expect(screen.getByText("44 条")).toBeInTheDocument();
    expect(screen.getByText("发布复核信号")).toBeInTheDocument();
    expect(screen.getByText("发布失败阶段")).toBeInTheDocument();
    expect(screen.getByText(/发布自定义复核信号: 2/)).toBeInTheDocument();
    expect(screen.getByText(/后端洞察生成: 2/)).toBeInTheDocument();
    expect(screen.getByText(/后端 SQL 执行: 1/)).toBeInTheDocument();
    expect(screen.queryByText(/sql_execution: 1/)).not.toBeInTheDocument();
    expect(screen.queryByText("发布 trace stages")).not.toBeInTheDocument();
  });

  it("renders model-backed and holdout source readiness gaps", () => {
    render(<TrainingOpsGovernance payload={buildPayload()} />);
    expandGovernanceDetails();

    expect(screen.getByText("反馈数据库刷新")).toBeInTheDocument();
    expect(screen.getByText("使用既有产物 · 数据库操作异常")).toBeInTheDocument();
    expect(screen.getByText("反馈数据库刷新原因")).toBeInTheDocument();
    expect(screen.getByText("系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。")).toBeInTheDocument();
    expect(screen.queryByText("feedback DB 刷新")).not.toBeInTheDocument();
    expect(screen.queryByText("使用既有产物 · OperationalError")).not.toBeInTheDocument();
    expect(screen.queryByText("fallback · OperationalError")).not.toBeInTheDocument();
    expect(screen.queryByText(/System database unavailable/)).not.toBeInTheDocument();
    expect(screen.queryByText(/existing runtime feedback artifacts/)).not.toBeInTheDocument();
    expect(screen.getByText("反馈数据源")).toBeInTheDocument();
    expect(screen.queryByText("feedback 数据源")).not.toBeInTheDocument();
    expect(screen.getByText("postgresql+psycopg://insightsql:***@127.0.0.1:5432/insightsql")).toBeInTheDocument();
    expect(screen.getByText("反馈导出计数")).toBeInTheDocument();
    expect(screen.getByText("反馈 1 / 偏好 1 / 修订 1")).toBeInTheDocument();
    expect(screen.queryByText("feedback 导出计数")).not.toBeInTheDocument();
    expect(screen.queryByText("feedback 1 / preference 1 / revision 1")).not.toBeInTheDocument();
    expect(screen.getByText("模型后端预检")).toBeInTheDocument();
    expect(screen.getByText("模型驱动反馈缺口")).toBeInTheDocument();
    expect(screen.getByText("2 / 10，剩余 8 条")).toBeInTheDocument();
    expect(screen.getByText("模型工作簿任务")).toBeInTheDocument();
    expect(screen.getAllByText("8 个").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/模型驱动反馈目标为 10 条，当前仅 2 条，仍缺 8 条/)).toBeInTheDocument();
    expect(screen.getByText("模型预检修复提示")).toBeInTheDocument();
    expect(screen.getByText(/远程 API 账户余额或额度不足/)).toBeInTheDocument();
    expect(screen.getByText("未通过 · 统一远程 API")).toBeInTheDocument();
    expect(screen.queryByText("未通过 · api")).not.toBeInTheDocument();
    expect(screen.getByText(/远程 API 对话补全预检失败：HTTP 403/)).toBeInTheDocument();
    expect(screen.getByText("兼容模型标识")).toBeInTheDocument();
    expect(screen.getByText("xiyan_sql_qwencoder_7b")).toBeInTheDocument();
    expect(screen.getByText("兼容模型可用性")).toBeInTheDocument();
    expect(screen.getByText("模型未加载")).toBeInTheDocument();
    expect(screen.getByText("本地项目状态")).toBeInTheDocument();
    expect(screen.getByText("项目就绪")).toBeInTheDocument();
    expect(screen.getByText("本地对话补全")).toBeInTheDocument();
    expect(screen.getByText("不支持")).toBeInTheDocument();
    expect(screen.getByText("远程 API 配置")).toBeInTheDocument();
    expect(screen.getByText("已配置")).toBeInTheDocument();
    expect(screen.getByText("远程 API 连通性")).toBeInTheDocument();
    expect(screen.getByText("不可达")).toBeInTheDocument();
    expect(screen.getByText("远程 API 状态码")).toBeInTheDocument();
    expect(screen.getByText("HTTP 403")).toBeInTheDocument();
    expect(screen.getByText("远程 API 错误码")).toBeInTheDocument();
    expect(screen.getByText("30001")).toBeInTheDocument();
    expect(screen.queryByText(/api\.example\.test/)).not.toBeInTheDocument();
    expect(screen.queryByText(/provider\/model-a/)).not.toBeInTheDocument();
    expect(screen.queryByText("远程 API 错误正文")).not.toBeInTheDocument();
    expect(screen.queryByText(/code 30001/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Sorry, your account balance is insufficient/)).not.toBeInTheDocument();
    expect(screen.getByText("训练环境预检")).toBeInTheDocument();
    expect(screen.getByText("未通过 · conda")).toBeInTheDocument();
    expect(screen.getByText(/训练 Python 命令的可执行文件 `conda` 不存在或不可执行/)).toBeInTheDocument();
    expect(screen.getByText(/请安装 conda、或设置 DLCV_PYTHON/)).toBeInTheDocument();
    expect(screen.queryByText("missing_executable")).not.toBeInTheDocument();
    expect(screen.getByText("真实源池状态")).toBeInTheDocument();
    expect(screen.getByText("源池不足")).toBeInTheDocument();
    expect(screen.getByText("真实源池目标")).toBeInTheDocument();
    expect(screen.getAllByText("40 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("真实源池缺口")).toBeInTheDocument();
    expect(screen.getAllByText("40 条").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("模型驱动源问题")).toBeInTheDocument();
    expect(screen.getByText("源问题来源")).toBeInTheDocument();
    expect(screen.getByText("已批准评测集")).toBeInTheDocument();
    expect(screen.getByText("已批准模型驱动")).toBeInTheDocument();
    expect(screen.getByText("真实候选纳入")).toBeInTheDocument();
    expect(screen.getByText("0 条 / 0 问")).toBeInTheDocument();
    expect(screen.getByText("候选过滤")).toBeInTheDocument();
    expect(screen.getByText(/非模型驱动 50 条 \/ 重复 38 条/)).toBeInTheDocument();
    expect(screen.getByText("派生候选无效记录")).toBeInTheDocument();
    expect(screen.getByText("2 条 · target_ir 不是对象: 1 · 缺少来源分类字段: 1")).toBeInTheDocument();
    expect(screen.getByText("独立可用源池")).toBeInTheDocument();
    expect(screen.queryByText("standalone-ready")).not.toBeInTheDocument();
    expect(screen.getByText(/缺口 40 条/)).toBeInTheDocument();
    expect(screen.getByText("缺失会话导出")).toBeInTheDocument();
    expect(screen.queryByText("缺失 session exports")).not.toBeInTheDocument();
    expect(screen.getByText(/modeling\/exports\/sessions-local/)).toBeInTheDocument();
    expect(screen.getByText("真实源池补采计划")).toBeInTheDocument();
    expect(screen.getByText("目标 40 / 当前 5 / 剩余 35")).toBeInTheDocument();
    expect(screen.getByText("会话探测上限")).toBeInTheDocument();
    expect(screen.getByText("10 条，探测后仍缺 25 条")).toBeInTheDocument();
    expect(screen.getByText("仍需补录真实派生问题")).toBeInTheDocument();
    expect(screen.getByText("候选刷新不能单独清缺口")).toBeInTheDocument();
    expect(screen.getByText("数据治理与留出集审核")).toBeInTheDocument();
    expect(screen.getByText("契约数量")).toBeInTheDocument();
    expect(screen.getByText("合并训练资产")).toBeInTheDocument();
    expect(screen.getByText("真实留出集待审")).toBeInTheDocument();
    expect(screen.getByText("Demo 留出集待审")).toBeInTheDocument();
    expect(screen.getByText("真实异常已批准")).toBeInTheDocument();
    expect(screen.getByText("Demo 异常已批准")).toBeInTheDocument();
    expect(screen.getByText("原始映射覆盖率")).toBeInTheDocument();
    expect(screen.getByText("分析层映射覆盖率")).toBeInTheDocument();
    expect(screen.queryByText("contracts")).not.toBeInTheDocument();
    expect(screen.queryByText("数据治理与 Holdout 审核")).not.toBeInTheDocument();
    expect(screen.queryByText("combined 训练资产")).not.toBeInTheDocument();
    expect(screen.queryByText("Real Holdout 待审")).not.toBeInTheDocument();
    expect(screen.queryByText("Demo Holdout 待审")).not.toBeInTheDocument();
    expect(screen.queryByText("Real 异常已批准")).not.toBeInTheDocument();
    expect(screen.queryByText("real holdout pending")).not.toBeInTheDocument();
    expect(screen.queryByText("demo holdout pending")).not.toBeInTheDocument();
    expect(screen.queryByText("real invalid approved")).not.toBeInTheDocument();
    expect(screen.queryByText("demo invalid approved")).not.toBeInTheDocument();
    expect(screen.queryByText("raw mapping coverage")).not.toBeInTheDocument();
    expect(screen.queryByText("analytics mapping coverage")).not.toBeInTheDocument();
  });

  it("renders real source collection plan from summary fallback fields", () => {
    const payload = buildPayload();
    payload.holdout_gap_summary = {};
    payload.summary.real_holdout_collection_plan_target_model_backed_unique_question_count = 40;
    payload.summary.real_holdout_collection_plan_current_model_backed_unique_question_count = 6;
    payload.summary.real_holdout_collection_plan_remaining_model_backed_unique_question_count = 34;
    payload.summary.real_holdout_collection_plan_session_only_smoke_unique_question_upper_bound = 10;
    payload.summary.real_holdout_collection_plan_remaining_after_session_only_smoke_best_case_gap = 24;
    payload.summary.real_holdout_collection_plan_requires_additional_question_collection_after_smoke = true;
    payload.summary.real_holdout_collection_plan_candidate_refresh_can_clear_gap = false;

    render(<TrainingOpsGovernance payload={payload} />);
    expandGovernanceDetails();

    expect(screen.getByText("真实源池补采计划")).toBeInTheDocument();
    expect(screen.getByText("目标 40 / 当前 6 / 剩余 34")).toBeInTheDocument();
    expect(screen.getByText("会话探测上限")).toBeInTheDocument();
    expect(screen.getByText("10 条，探测后仍缺 24 条")).toBeInTheDocument();
    expect(screen.getByText("仍需补录真实派生问题")).toBeInTheDocument();
    expect(screen.getByText("候选刷新不能单独清缺口")).toBeInTheDocument();
  });
});
