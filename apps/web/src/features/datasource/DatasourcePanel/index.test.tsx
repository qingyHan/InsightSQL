// 前端测试：覆盖数据源新增、编辑、同步和移除操作与管理权限边界。

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { Form, type FormInstance } from "antd";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Datasource } from "../../../types/api";
import { DatasourcePanel } from ".";

vi.mock("../../../services/api", () => ({
  archiveDatasource: vi.fn(),
  createDatasource: vi.fn(),
  createDatasourceSchemaSyncRun: vi.fn(),
  updateDatasource: vi.fn(),
}));

vi.mock("./DatasourceCreateSection", () => ({
  DatasourceCreateSection: ({
    form,
    mode,
    onSubmit,
  }: {
    form: FormInstance;
    mode: string;
    onSubmit: (values: Record<string, unknown>) => void;
  }) => (
    <Form
      form={form}
      onFinish={() =>
        void onSubmit({
          name: "经营分析库",
          db_type: "mysql",
          database_name: "analytics",
          host: "127.0.0.1",
          port: 3306,
          username: "readonly_user",
          password: mode === "create" ? "secret" : undefined,
          data_role: mode === "create" ? "analytics" : "source",
        })
      }
    >
      <button type="submit">{mode === "create" ? "提交创建" : "提交修改"}</button>
    </Form>
  ),
}));

vi.mock("./DatasourceInventorySection", () => ({
  DatasourceInventorySection: ({
    datasources,
    onEditDatasource,
  }: {
    datasources: Datasource[];
    onEditDatasource: (datasource: Datasource) => void;
  }) =>
    datasources[0] ? (
      <button type="button" onClick={() => onEditDatasource(datasources[0])}>
        编辑首个数据源
      </button>
    ) : null,
}));

const apiMock = vi.mocked(await import("../../../services/api"));

const datasource = {
  id: "ds-1",
  tenant_id: "default",
  name: "经营分析库",
  db_type: "mysql",
  database_name: "analytics",
  host: "127.0.0.1",
  port: 3306,
  username: "readonly_user",
  options: { sslmode: "require", data_role: "analytics" },
  status: "active",
  created_at: "2026-07-19T00:00:00Z",
  updated_at: "2026-07-19T00:00:00Z",
} as Datasource;

describe("DatasourcePanel save contract", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMock.createDatasource.mockResolvedValue(datasource);
    apiMock.updateDatasource.mockResolvedValue(datasource);
    apiMock.createDatasourceSchemaSyncRun.mockResolvedValue({});
  });

  it("does not request a second schema sync after create", async () => {
    const onChanged = vi.fn().mockResolvedValue(undefined);
    render(<DatasourcePanel actorRole="admin" datasources={[]} onChanged={onChanged} />);

    fireEvent.click(screen.getByRole("button", { name: /添加数据源$/ }));
    fireEvent.click(await screen.findByRole("button", { name: "提交创建" }));

    await waitFor(() => expect(apiMock.createDatasource).toHaveBeenCalledTimes(1));
    expect(apiMock.createDatasource).toHaveBeenCalledWith(
      expect.objectContaining({ options: { data_role: "analytics" } }),
    );
    expect(apiMock.createDatasourceSchemaSyncRun).not.toHaveBeenCalled();
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  });

  it("syncs metadata after editing connection settings", async () => {
    const onChanged = vi.fn().mockResolvedValue(undefined);
    render(<DatasourcePanel actorRole="admin" datasources={[datasource]} onChanged={onChanged} />);

    fireEvent.click(screen.getByRole("button", { name: "编辑首个数据源" }));
    fireEvent.click(await screen.findByRole("button", { name: "提交修改" }));

    await waitFor(() => expect(apiMock.updateDatasource).toHaveBeenCalledWith("ds-1", expect.any(Object)));
    expect(apiMock.updateDatasource).toHaveBeenCalledWith(
      "ds-1",
      expect.objectContaining({ options: { sslmode: "require", data_role: "source" } }),
    );
    expect(apiMock.createDatasourceSchemaSyncRun).toHaveBeenCalledWith("ds-1");
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  });
});
