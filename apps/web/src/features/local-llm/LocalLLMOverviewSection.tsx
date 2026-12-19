import { ApiOutlined, DesktopOutlined } from "@ant-design/icons";
import { Tag } from "antd";

import type { LLMRuntimeConfig, LocalLLMStatus } from "../../types/api";
import {
  formatLocalLLMBackendMode,
  formatLocalLLMProvider,
  formatLocalLLMProviderStatus,
} from "./localLLMDisplayLabels";

interface LocalLLMOverviewSectionProps {
  status: LocalLLMStatus;
  runtimeConfig: LLMRuntimeConfig | null;
}

export function LocalLLMOverviewSection({ status, runtimeConfig }: LocalLLMOverviewSectionProps) {
  const remoteFirst = runtimeConfig?.backend_mode === "api" || runtimeConfig?.backend_mode === "compatible_api";
  const providers = runtimeConfig?.provider_statuses ?? [];

  return (
    <div className="runtime-overview-grid">
      <section className="runtime-provider-list">
        <div className="runtime-section-heading">
          <div>
            <span>{remoteFirst ? <ApiOutlined /> : <DesktopOutlined />}</span>
            <h3>{remoteFirst ? "远程模型提供方" : "本地模型提供方"}</h3>
          </div>
          <Tag>{formatLocalLLMBackendMode(runtimeConfig?.backend_mode ?? status.backend_mode)}</Tag>
        </div>
        {providers.length ? (
          providers.map((provider) => (
            <article key={provider.provider}>
              <div>
                <strong>{formatLocalLLMProvider(provider.provider)}</strong>
                <small>{formatLocalLLMProviderStatus(provider.configured, provider.reachable)}</small>
              </div>
              <span>{provider.selected_model ?? "未选择模型"}</span>
              <Tag color={provider.reachable === true ? "green" : provider.reachable === false ? "error" : "default"}>
                {provider.reachable === true ? "已验证" : provider.reachable === false ? "不可达" : provider.configured ? "已配置" : "未配置"}
              </Tag>
            </article>
          ))
        ) : (
          <p className="runtime-empty-copy">当前运行配置没有返回 Provider 信息。</p>
        )}
      </section>

    </div>
  );
}
