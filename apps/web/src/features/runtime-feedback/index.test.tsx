// 前端测试：覆盖运行反馈入口摘要对修订样本术语的展示契约。

import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { RuntimeFeedbackPanel } from "./index";

vi.mock("../../services/api", () => ({
  createRuntimeFeedbackRefreshRun: vi.fn(),
  downloadRuntimeFeedbackArchiveManifestJson: vi.fn(),
  downloadRuntimeFeedbackArchiveZip: vi.fn(),
  downloadRuntimeFeedbackBriefingMarkdown: vi.fn(),
  downloadRuntimeFeedbackHandoffJson: vi.fn(),
  downloadRuntimeFeedbackHandoffMarkdown: vi.fn(),
  downloadRuntimeFeedbackShareMarkdown: vi.fn(),
  getRuntimeFeedbackDashboard: vi.fn(),
  getRuntimeFeedbackTrainingPack: vi.fn(),
}));

const apiMock = vi.mocked(await import("../../services/api"));

describe("RuntimeFeedbackPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMock.getRuntimeFeedbackDashboard.mockResolvedValue({
      summary: {
        record_count: 12,
        visualization_override_record_count: 2,
      },
      distributions: {},
      recent_comments: [],
    });
    apiMock.getRuntimeFeedbackTrainingPack.mockResolvedValue({
      summary: {
        preference_record_count: 4,
        revision_record_count: 3,
        ready_for_preference_tuning: true,
      },
      assets: {},
    });
  });

  it("renders localized revision sample labels in the decision summary", async () => {
    render(<RuntimeFeedbackPanel actorRole="admin" onNavigate={vi.fn()} />);

    expect(await screen.findByText("反馈决策信号")).toBeInTheDocument();
    expect(screen.getByText("偏好 4 / 修订 3")).toBeInTheDocument();
    expect(screen.queryByText("Revision: 3")).not.toBeInTheDocument();
    expect(screen.queryByText("revision 样本")).not.toBeInTheDocument();
  });
});
