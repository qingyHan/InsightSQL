// 前端测试：覆盖运行反馈总览页对结果质量复核信号的展示与优先动作。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { RuntimeFeedbackDashboard, RuntimeFeedbackTrainingPack } from "../../types/api";
import { RuntimeFeedbackOverview } from "./RuntimeFeedbackOverview";

function buildDashboard(): RuntimeFeedbackDashboard {
  return {
    summary: {
      record_count: 12,
      visualization_override_record_count: 2,
      result_quality_feedback_record_count: 4,
      result_quality_needs_review_record_count: 3,
      result_quality_review_action_record_count: 2,
    },
    distributions: {
      feedback_type_distribution: { result_quality: 4, workflow: 2 },
      provider_distribution: { compatible_api: 5, local: 3 },
    },
    collection_workbook_summary: {
      candidate_count: 47,
      pending_count: 47,
      planned_feedback_record_count: 44,
      planned_preference_label_count: 4,
      planned_revision_label_count: 9,
      collection_plan: {
        requires_new_sessions: false,
        queued_session_candidate_count: 47,
        model_backed_queued_session_candidate_count: 12,
        non_model_backed_queued_session_candidate_count: 35,
        remaining_record_count: 44,
        remaining_preference_count: 4,
        remaining_revision_count: 9,
      },
    },
    recent_comments: [
      {
        session_id: "s1",
        feedback_type: "result_quality",
        helpful: false,
        rating: 2,
        comment: "洞察建议还需要复核",
        runtime_backend: "compatible_api",
        provider: "compatible_api",
        created_at: "2026-06-19T00:00:00Z",
      },
    ],
  };
}

function buildTrainingPack(): RuntimeFeedbackTrainingPack {
  return {
    summary: {
      ready_for_preference_tuning: false,
      preference_record_count: 4,
      revision_record_count: 2,
    },
    assets: {},
  };
}

describe("RuntimeFeedbackOverview", () => {
  it("prioritizes visible result quality review signals before preference tuning", () => {
    render(
      <RuntimeFeedbackOverview
        dashboard={buildDashboard()}
        trainingPack={buildTrainingPack()}
        actorRole="admin"
        onNavigate={vi.fn()}
        refreshing={false}
        onRefresh={vi.fn()}
        setActiveSection={vi.fn()}
      />,
    );

    expect(screen.getByText("结果质量反馈")).toBeInTheDocument();
    expect(screen.getByText("主要反馈类型")).toBeInTheDocument();
    expect(screen.getByText("结果质量")).toBeInTheDocument();
    expect(screen.queryByText("result_quality")).not.toBeInTheDocument();
    expect(screen.getByText("主要路由")).toBeInTheDocument();
    expect(screen.getByText("兼容 API")).toBeInTheDocument();
    expect(screen.queryByText("compatible_api")).not.toBeInTheDocument();
    expect(screen.getAllByText("4 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("待复核结果").closest("article")).toHaveTextContent("3");
    expect(screen.getByText("采集队列")).toBeInTheDocument();
    expect(screen.getByText("47 个")).toBeInTheDocument();
    expect(screen.getByText("模型驱动排队")).toBeInTheDocument();
    expect(screen.getByText("12 个")).toBeInTheDocument();
    expect(screen.getByText("非模型驱动排队")).toBeInTheDocument();
    expect(screen.getByText("35 个")).toBeInTheDocument();
    expect(screen.getByText("反馈排程")).toBeInTheDocument();
    expect(screen.getByText("44 条")).toBeInTheDocument();
    expect(screen.getByText("偏好标签排程")).toBeInTheDocument();
    expect(screen.getByText("修订反馈排程")).toBeInTheDocument();
    expect(screen.queryByText("preference 排程")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 排程")).not.toBeInTheDocument();
    expect(screen.getByText("9 条")).toBeInTheDocument();
    expect(screen.getByText("先处理结果质量复核信号")).toBeInTheDocument();
    expect(
      screen.getByText("结果质量告警已经进入反馈飞轮，应先查看告警分布和复核行动，再推进偏好学习。"),
    ).toBeInTheDocument();
  });

  it("uses localized revision wording when more training samples are needed", () => {
    const dashboard = buildDashboard();
    dashboard.summary = {
      ...dashboard.summary,
      result_quality_needs_review_record_count: 0,
    };

    render(
      <RuntimeFeedbackOverview
        dashboard={dashboard}
        trainingPack={buildTrainingPack()}
        actorRole="admin"
        onNavigate={vi.fn()}
        refreshing={false}
        onRefresh={vi.fn()}
        setActiveSection={vi.fn()}
      />,
    );

    expect(screen.getByText("继续积累偏好样本与修订样本")).toBeInTheDocument();
    expect(screen.queryByText("继续积累偏好样本与 revision 样本")).not.toBeInTheDocument();
  });

  it("prioritizes model backed feedback collection gaps before generic training sample gaps", () => {
    const dashboard = buildDashboard();
    dashboard.summary = {
      ...dashboard.summary,
      result_quality_needs_review_record_count: 0,
      trusted_observability_observed_record_count: 12,
      trusted_observability_missing_record_count: 0,
      trusted_observability_coverage_clear: true,
    };
    dashboard.collection_workbook_summary = {
      ...dashboard.collection_workbook_summary,
      model_backed_new_session_task_count: 8,
      collection_plan: {
        ...dashboard.collection_workbook_summary?.collection_plan,
        requires_model_backed_sessions: true,
        minimum_new_model_backed_session_count: 8,
        target_model_backed_record_count: 10,
        current_model_backed_record_count: 2,
        remaining_model_backed_record_count: 8,
      },
    };

    render(
      <RuntimeFeedbackOverview
        dashboard={dashboard}
        trainingPack={buildTrainingPack()}
        actorRole="admin"
        onNavigate={vi.fn()}
        refreshing={false}
        onRefresh={vi.fn()}
        setActiveSection={vi.fn()}
      />,
    );

    expect(screen.getByText("模型反馈缺口")).toBeInTheDocument();
    expect(screen.getAllByText("8 条").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("新增模型会话")).toBeInTheDocument();
    expect(screen.getAllByText("8 个").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("模型任务排程")).toBeInTheDocument();
    expect(screen.getByText("先采集模型驱动查询反馈")).toBeInTheDocument();
    expect(
      screen.getByText(
        "当前仍缺 8 条模型驱动反馈，且至少要新增 8 个模型驱动会话；规则引擎队列不能替代这部分证据。",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText("继续积累偏好样本与修订样本")).not.toBeInTheDocument();
  });

  it("prioritizes trusted observability gaps before training promotion", () => {
    const dashboard = buildDashboard();
    dashboard.summary = {
      ...dashboard.summary,
      result_quality_needs_review_record_count: 0,
      trusted_observability_observed_record_count: 9,
      trusted_observability_missing_record_count: 5,
      trusted_observability_coverage_clear: false,
      trusted_observability_observed_rate: 0.75,
      trusted_observability_semantic_evidence_record_count: 7,
    };

    render(
      <RuntimeFeedbackOverview
        dashboard={dashboard}
        trainingPack={{
          summary: {
            ready_for_preference_tuning: true,
            preference_record_count: 8,
            revision_record_count: 4,
          },
          assets: {},
        }}
        actorRole="admin"
        onNavigate={vi.fn()}
        refreshing={false}
        onRefresh={vi.fn()}
        setActiveSection={vi.fn()}
      />,
    );

    expect(screen.getByText("可信证据覆盖")).toBeInTheDocument();
    expect(screen.getByText("9/12")).toBeInTheDocument();
    expect(screen.getByText("可信观测缺口")).toBeInTheDocument();
    expect(screen.getByText("5 条")).toBeInTheDocument();
    expect(screen.getByText("先补齐运行反馈可信观测证据")).toBeInTheDocument();
    expect(
      screen.getByText("仍有 5 条反馈缺少轨迹事件、语义或安全证据，进入训练前需要先查看缺口分布并补齐。"),
    ).toBeInTheDocument();
  });

  it("prioritizes trusted observability failed trace samples before training promotion", () => {
    const dashboard = buildDashboard();
    dashboard.summary = {
      ...dashboard.summary,
      result_quality_needs_review_record_count: 0,
      trusted_observability_observed_record_count: 12,
      trusted_observability_missing_record_count: 0,
      trusted_observability_coverage_clear: true,
      trusted_observability_trace_failure_record_count: 2,
    };
    dashboard.trusted_observability_trace_failure_samples = [
      "trace-visualization / visualization / failed / 图表推荐失败",
      "trace-insight / insight / blocked / 洞察证据不足",
    ];

    render(
      <RuntimeFeedbackOverview
        dashboard={dashboard}
        trainingPack={{
          summary: {
            ready_for_preference_tuning: true,
            preference_record_count: 8,
            revision_record_count: 4,
          },
          assets: {},
        }}
        actorRole="admin"
        onNavigate={vi.fn()}
        refreshing={false}
        onRefresh={vi.fn()}
        setActiveSection={vi.fn()}
      />,
    );

    const traceFailureCard = screen.getByText("失败轨迹样本").closest(".panel-quick-card");
    expect(traceFailureCard).toHaveTextContent("2 条");
    expect(screen.getByText("先复核可信观测失败轨迹")).toBeInTheDocument();
    expect(
      screen.getByText("当前有 2 条运行反馈带有失败或阻断轨迹样本，进入训练前需要先复核失败阶段和原因。"),
    ).toBeInTheDocument();
  });
});
