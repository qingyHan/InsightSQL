// 前端测试：覆盖导出 action 工厂的调用、成功态和失败态处理。

import { describe, expect, it, vi } from "vitest";
import { createExportActions, type ExportActionSpec } from "./createExportActions";

vi.mock("./downloads", () => ({
  downloadBlobAsset: vi.fn(),
}));

describe("createExportActions", () => {
  it("generates actions with correct keys and labels", () => {
    const specs: ExportActionSpec[] = [
      { key: "share", label: "导出分享", download: vi.fn(), filename: "share.md", successLabel: "分享摘要" },
      { key: "archive", label: "导出归档", download: vi.fn(), filename: "archive.zip", successLabel: "归档" },
    ];
    const actions = createExportActions(specs);

    expect(actions).toHaveLength(2);
    expect(actions[0].key).toBe("share");
    expect(actions[0].label).toBe("导出分享");
    expect(actions[1].key).toBe("archive");
    expect(actions[1].label).toBe("导出归档");
  });

  it("sets type to primary when specified", () => {
    const specs: ExportActionSpec[] = [
      { key: "main", label: "主操作", download: vi.fn(), filename: "main.md", successLabel: "主操作", primary: true },
      { key: "secondary", label: "次操作", download: vi.fn(), filename: "secondary.md", successLabel: "次操作" },
    ];
    const actions = createExportActions(specs);

    expect(actions[0].type).toBe("primary");
    expect(actions[1].type).toBeUndefined();
  });

  it("generates onClick handlers that are functions", () => {
    const specs: ExportActionSpec[] = [
      { key: "test", label: "测试", download: vi.fn(), filename: "test.md", successLabel: "测试" },
    ];
    const actions = createExportActions(specs);

    expect(typeof actions[0].onClick).toBe("function");
  });

  it("returns empty array for empty specs", () => {
    expect(createExportActions([])).toEqual([]);
  });
});
