// 前端测试：覆盖模型运行时面板的本地兼容与统一远程路由展示契约。

import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { LLMRuntimeConfig, LocalLLMStatus } from "../../types/api";
import { LocalLLMConnectivitySection } from "./LocalLLMConnectivitySection";
import { LocalLLMOverviewSection } from "./LocalLLMOverviewSection";
import { LocalLLMProvidersSection } from "./LocalLLMProvidersSection";
import { LocalLLMStatusHeader } from "./LocalLLMStatusHeader";

function buildStatus(overrides: Partial<LocalLLMStatus> = {}): LocalLLMStatus {
  return {
    configured: true,
    reachable: true,
    backend_mode: "local_api",
    base_url: "http://localhost:1234/v1",
    configured_model: "demo-model",
    available_models: ["demo-model", "backup-model"],
    selected_model_available: true,
    suggested_model: null,
    detected_api_style: "lmstudio_rest_provider",
    project_ready: false,
    supports_chat_completions: false,
    latency_ms: 42,
    message: "本地模型服务可连接",
    ...overrides,
  };
}

function buildRuntimeConfig(overrides: Partial<LLMRuntimeConfig> = {}): LLMRuntimeConfig {
  return {
    backend_mode: "local_api",
    allowed_backends: ["local", "local_api", "api"],
    provider_statuses: [
      {
        provider: "local",
        configured: true,
        reachable: true,
        selected_model: "demo-model",
        message: "本地 provider 可用",
      },
      {
        provider: "api",
        configured: false,
        reachable: false,
        selected_model: null,
        message: "远程 provider 未配置",
      },
    ],
    message: "运行时配置已加载",
    ...overrides,
  };
}

describe("LocalLLM display labels", () => {
  it("renders localized overview action labels and backend mode", () => {
    render(
      <LocalLLMOverviewSection
        status={buildStatus()}
        runtimeConfig={buildRuntimeConfig()}
      />,
    );

    expect(screen.getByText("本地模型提供方")).toBeInTheDocument();
    expect(screen.queryByText("当前建议动作")).not.toBeInTheDocument();
    expect(screen.queryByText("高级配置参考")).not.toBeInTheDocument();
    expect(screen.getByText("本地兼容 API")).toBeInTheDocument();
    expect(screen.getByText("统一远程 API")).toBeInTheDocument();
    expect(screen.getByText("未选择模型")).toBeInTheDocument();
    expect(screen.getByText("最近一次验证可连接")).toBeInTheDocument();
    expect(screen.getByText("尚未配置连接信息")).toBeInTheDocument();
    expect(screen.queryByText("本地 provider 可用")).not.toBeInTheDocument();
    expect(screen.queryByText("local path")).not.toBeInTheDocument();
    expect(screen.queryByText("fallback route")).not.toBeInTheDocument();
    expect(screen.queryByText("runtime visibility")).not.toBeInTheDocument();
  });

  it("renders localized connectivity status tags and API style", () => {
    render(
      <LocalLLMConnectivitySection
        status={buildStatus()}
        runtimeConfig={buildRuntimeConfig()}
        loading={false}
        savingMode={false}
        actorRole="admin"
        onRuntimeModeChange={vi.fn()}
      />,
    );

    expect(screen.getByText("已发现")).toBeInTheDocument();
    expect(screen.getByText("未就绪")).toBeInTheDocument();
    expect(screen.getByText("未确认")).toBeInTheDocument();
    expect(screen.getByText("LM Studio REST 接口")).toBeInTheDocument();
    expect(screen.queryByText("yes")).not.toBeInTheDocument();
    expect(screen.queryByText("no")).not.toBeInTheDocument();
    expect(screen.queryByText("unknown")).not.toBeInTheDocument();
    expect(screen.queryByText("LM Studio REST provider protocol")).not.toBeInTheDocument();
  });

  it("renders localized provider and availability tags", () => {
    render(<LocalLLMProvidersSection status={buildStatus()} runtimeConfig={buildRuntimeConfig()} />);

    expect(screen.getByText("本地模型")).toBeInTheDocument();
    expect(screen.getByText("统一远程 API")).toBeInTheDocument();
    expect(screen.getAllByText("已配置").length).toBeGreaterThan(0);
    expect(screen.getByText("未配置")).toBeInTheDocument();
    expect(screen.getByText("可连接")).toBeInTheDocument();
    expect(screen.getByText("不可连接")).toBeInTheDocument();
    expect(screen.getByText("可用")).toBeInTheDocument();
    expect(screen.queryByText("configured")).not.toBeInTheDocument();
    expect(screen.queryByText("not configured")).not.toBeInTheDocument();
    expect(screen.queryByText("reachable")).not.toBeInTheDocument();
    expect(screen.queryByText("unreachable")).not.toBeInTheDocument();
    expect(screen.queryByText("available")).not.toBeInTheDocument();
  });

  it("renders localized status header mode and API style warning", () => {
    render(
      <LocalLLMStatusHeader
        status={buildStatus()}
        runtimeConfig={buildRuntimeConfig()}
        loading={false}
        onLoadStatus={vi.fn()}
      />,
    );

    expect(screen.getByText("本地兼容 API")).toBeInTheDocument();
    expect(screen.getByText("接口模式不兼容：LM Studio REST 接口")).toBeInTheDocument();
    expect(screen.queryByText("当前检测到的是 LM Studio REST provider protocol")).not.toBeInTheDocument();
  });

  it("uses only remote providers for the primary judgment in API mode", () => {
    render(
      <LocalLLMStatusHeader
        status={buildStatus({ reachable: false })}
        runtimeConfig={buildRuntimeConfig({
          backend_mode: "api",
          provider_statuses: [
            {
              provider: "local",
              configured: true,
              reachable: false,
              selected_model: "local-model",
              message: "本地服务不可达",
            },
            {
              provider: "api",
              configured: true,
              reachable: true,
              selected_model: "remote-model",
              message: "远程服务可用",
            },
          ],
        })}
        loading={false}
        onLoadStatus={vi.fn()}
      />,
    );

    expect(screen.getByText("远程模型已配置")).toBeInTheDocument();
    expect(screen.getByText("remote-model")).toBeInTheDocument();
    expect(screen.getByText("当前查询已路由到统一远程 API，连接参数和目标模型由服务端统一管理。")).toBeInTheDocument();
    expect(screen.queryByText("local-model")).not.toBeInTheDocument();
  });
});
