import { Card, Descriptions, Select, Space, Tag } from "antd";
import { useCallback, useMemo } from "react";

import type { LLMRuntimeConfig, LocalLLMStatus, UserRole } from "../../types/api";
import {
  formatLocalLLMApiStyle,
  formatLocalLLMBackendMode,
  formatLocalLLMProviderStatus,
} from "./localLLMDisplayLabels";

interface LocalLLMConnectivitySectionProps {
  status: LocalLLMStatus;
  runtimeConfig: LLMRuntimeConfig | null;
  loading: boolean;
  savingMode: boolean;
  actorRole: UserRole;
  onRuntimeModeChange: (value: string) => Promise<void>;
}

export function LocalLLMConnectivitySection({
  status,
  runtimeConfig,
  loading,
  savingMode,
  actorRole,
  onRuntimeModeChange,
}: LocalLLMConnectivitySectionProps) {
  const modeOptions = useMemo(
    () => (runtimeConfig?.allowed_backends ?? []).map((item) => ({ label: formatLocalLLMBackendMode(item), value: item })),
    [runtimeConfig]
  );

  const handleModeChange = useCallback(
    (value: string) => {
      void onRuntimeModeChange(value);
    },
    [onRuntimeModeChange]
  );
  const detectedApiStyleLabel = formatLocalLLMApiStyle(status.detected_api_style);
  const remoteFirst = runtimeConfig?.backend_mode === "api" || runtimeConfig?.backend_mode === "compatible_api";
  const remoteProviders = (runtimeConfig?.provider_statuses ?? []).filter(
    (provider) => provider.provider !== "local" && !provider.provider.startsWith("local_"),
  );
  const remoteProvider =
    remoteProviders.find((provider) => provider.configured && provider.reachable === true) ??
    remoteProviders.find((provider) => provider.configured) ??
    remoteProviders[0];

  return (
    <div className="ops-section-grid">
      <Card title="运行时模式与连通性" className="ops-section-card">
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <div className="runtime-mode-control">
            <span>运行模式</span>
            <Select
              value={runtimeConfig?.backend_mode}
              options={modeOptions}
              onChange={handleModeChange}
              disabled={actorRole !== "admin"}
              loading={savingMode || loading}
            />
          </div>

          {remoteFirst ? (
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="当前运行模式">
                {formatLocalLLMBackendMode(runtimeConfig?.backend_mode)}
              </Descriptions.Item>
              <Descriptions.Item label="远程提供方">统一远程 API</Descriptions.Item>
              <Descriptions.Item label="目标模型">{remoteProvider?.selected_model ?? "未配置"}</Descriptions.Item>
              <Descriptions.Item label="配置状态">
                {remoteProvider?.configured ? <Tag color="green">已配置</Tag> : <Tag color="warning">未配置</Tag>}
              </Descriptions.Item>
              <Descriptions.Item label="最近验证" span={2}>
                {remoteProvider
                  ? formatLocalLLMProviderStatus(remoteProvider.configured, remoteProvider.reachable)
                  : "尚未配置远程提供方"}
              </Descriptions.Item>
            </Descriptions>
          ) : (
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="当前运行模式">
                {formatLocalLLMBackendMode(runtimeConfig?.backend_mode)}
              </Descriptions.Item>
              <Descriptions.Item label="后端模式">{formatLocalLLMBackendMode(status.backend_mode)}</Descriptions.Item>
              <Descriptions.Item label="当前地址">{status.base_url ?? "未配置"}</Descriptions.Item>
              <Descriptions.Item label="目标模型">{status.configured_model ?? "未配置"}</Descriptions.Item>
              <Descriptions.Item label="模型已发现">
                {status.selected_model_available ? <Tag color="green">已发现</Tag> : <Tag color="orange">未发现</Tag>}
              </Descriptions.Item>
              <Descriptions.Item label="建议模型">{status.suggested_model ?? "无"}</Descriptions.Item>
              <Descriptions.Item label="检测到的接口">{detectedApiStyleLabel}</Descriptions.Item>
              <Descriptions.Item label="项目接入就绪">
                {status.project_ready ? <Tag color="green">已就绪</Tag> : <Tag color="red">未就绪</Tag>}
              </Descriptions.Item>
              <Descriptions.Item label="支持聊天补全">
                {status.supports_chat_completions ? <Tag color="green">已支持</Tag> : <Tag>未确认</Tag>}
              </Descriptions.Item>
              <Descriptions.Item label="延迟">{status.latency_ms ? `${status.latency_ms} ms` : "未获取"}</Descriptions.Item>
            </Descriptions>
          )}
        </Space>
      </Card>

    </div>
  );
}
