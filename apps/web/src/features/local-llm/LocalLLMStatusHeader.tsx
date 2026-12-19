import { CheckCircleOutlined, ReloadOutlined, WarningOutlined } from "@ant-design/icons";
import { Button, Tag } from "antd";

import type { LLMRuntimeConfig, LocalLLMStatus } from "../../types/api";
import {
  formatLocalLLMApiStyle,
  formatLocalLLMBackendMode,
  formatLocalLLMProvider,
  formatLocalLLMProviderStatus,
} from "./localLLMDisplayLabels";

interface LocalLLMStatusHeaderProps {
  status: LocalLLMStatus;
  runtimeConfig: LLMRuntimeConfig | null;
  loading: boolean;
  onLoadStatus: () => Promise<void>;
}

export function LocalLLMStatusHeader({ status, runtimeConfig, loading, onLoadStatus }: LocalLLMStatusHeaderProps) {
  const backendMode = runtimeConfig?.backend_mode ?? status.backend_mode;
  const remoteFirst = backendMode === "api" || backendMode === "compatible_api";
  const providers = runtimeConfig?.provider_statuses ?? [];
  const relevantProviders = remoteFirst
    ? providers.filter((provider) => provider.provider !== "local" && !provider.provider.startsWith("local_"))
    : providers.filter((provider) => provider.provider === "local" || provider.provider.startsWith("local_"));
  const configuredProviders = relevantProviders.filter((provider) => provider.configured);
  const reachableProviders = configuredProviders.filter((provider) => provider.reachable === true);
  const primaryProvider = reachableProviders[0] ?? configuredProviders[0];
  const healthy = remoteFirst ? configuredProviders.length > 0 : status.reachable;
  const headline = remoteFirst
    ? healthy
      ? "远程模型已配置"
      : "远程模型尚未配置"
    : status.reachable
      ? "本地模型链路可用"
      : "本地模型链路不可用";

  const kpis = remoteFirst
    ? [
        { label: "路由模式", value: formatLocalLLMBackendMode(backendMode), hint: "当前主查询链路" },
        {
          label: "首选提供方",
          value: primaryProvider ? formatLocalLLMProvider(primaryProvider.provider) : "未配置",
          hint: primaryProvider
            ? formatLocalLLMProviderStatus(primaryProvider.configured, primaryProvider.reachable)
            : "尚未选择远程提供方",
        },
        { label: "选中模型", value: primaryProvider?.selected_model ?? "未配置", hint: "由服务端运行配置提供" },
        {
          label: "配置状态",
          value: configuredProviders.length > 0 ? "已配置" : "未配置",
          hint: "连接参数由服务端统一管理",
        },
      ]
    : [
        { label: "路由模式", value: formatLocalLLMBackendMode(backendMode), hint: "当前主查询链路" },
        { label: "本地模型", value: status.configured_model ?? "未配置", hint: "本地服务目标模型" },
        { label: "发现模型", value: String(status.available_models.length), hint: "服务当前返回的模型数" },
        {
          label: "检测延迟",
          value: status.latency_ms ? `${status.latency_ms} ms` : "未获取",
          hint: "最近一次本地健康检查",
        },
      ];

  return (
    <section className={`runtime-status-panel ${healthy ? "is-healthy" : "is-attention"}`}>
      <div className="runtime-status-heading">
        <span className="runtime-status-icon">{healthy ? <CheckCircleOutlined /> : <WarningOutlined />}</span>
        <div>
          <span>当前运行判断</span>
          <h2>{headline}</h2>
          <p>
            {remoteFirst
              ? "当前查询已路由到统一远程 API，连接参数和目标模型由服务端统一管理。"
              : "当前查询依赖本地 OpenAI-compatible 服务，请以本地连通性作为主运行判断。"}
          </p>
        </div>
        <Tag color={healthy ? "green" : "warning"}>{remoteFirst ? (healthy ? "已配置" : "未配置") : (healthy ? "可用" : "需检查")}</Tag>
        <Button icon={<ReloadOutlined />} onClick={() => void onLoadStatus()} loading={loading}>
          刷新
        </Button>
      </div>

      <div className="runtime-kpi-grid">
        {kpis.map((item) => (
          <article key={item.label}>
            <span>{item.label}</span>
            <strong>{item.value}</strong>
            <small>{item.hint}</small>
          </article>
        ))}
      </div>

      {!healthy ? (
        <div className="runtime-incident" role="status">
          <WarningOutlined />
          <span>{runtimeConfig?.message ?? status.message}</span>
        </div>
      ) : null}

      {!remoteFirst && status.detected_api_style === "lmstudio_rest_provider" ? (
        <div className="runtime-incident" role="status">
          <WarningOutlined />
          <span>{`接口模式不兼容：${formatLocalLLMApiStyle(status.detected_api_style)}`}</span>
        </div>
      ) : null}
    </section>
  );
}
