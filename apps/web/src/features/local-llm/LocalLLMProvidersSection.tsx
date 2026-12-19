import { Card, List, Space, Tag, Typography } from "antd";
import { memo, useMemo } from "react";

import { PanelState } from "../../components/PanelState";
import type { LLMRuntimeConfig, LocalLLMStatus } from "../../types/api";
import {
  formatLocalLLMConfigured,
  formatLocalLLMModelState,
  formatLocalLLMProvider,
  formatLocalLLMReachable,
} from "./localLLMDisplayLabels";

interface ProviderItem {
  provider: string;
  configured: boolean;
  reachable?: boolean;
  selected_model?: string;
  message: string;
}

interface LocalLLMProvidersSectionProps {
  status: LocalLLMStatus;
  runtimeConfig: LLMRuntimeConfig | null;
}

const ProviderListItem = memo(function ProviderListItem({ item }: { item: ProviderItem }) {
  const providerColor = item.provider === "local" ? "green" : item.provider === "api" ? "blue" : "gold";

  return (
    <List.Item>
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Space wrap>
          <Tag color={providerColor}>{formatLocalLLMProvider(item.provider)}</Tag>
          <Tag color={item.configured ? "green" : "default"}>{formatLocalLLMConfigured(item.configured)}</Tag>
          {item.reachable === true ? <Tag color="green">{formatLocalLLMReachable(true)}</Tag> : null}
          {item.reachable === false ? <Tag color="red">{formatLocalLLMReachable(false)}</Tag> : null}
          {item.selected_model ? <Typography.Text code>{item.selected_model}</Typography.Text> : null}
        </Space>
        <Typography.Text type="secondary">{item.message}</Typography.Text>
      </Space>
    </List.Item>
  );
});

const ModelListItem = memo(function ModelListItem({
  modelId,
  configuredModel,
}: {
  modelId: string;
  configuredModel: string | null | undefined;
}) {
  return (
    <List.Item>
      <Space wrap>
        <Tag color={modelId === configuredModel ? "green" : "default"}>
          {formatLocalLLMModelState(modelId === configuredModel)}
        </Tag>
        <Typography.Text code>{modelId}</Typography.Text>
      </Space>
    </List.Item>
  );
});

export function LocalLLMProvidersSection({ status, runtimeConfig }: LocalLLMProvidersSectionProps) {
  const providerList = useMemo(() => (runtimeConfig?.provider_statuses ?? []) as ProviderItem[], [runtimeConfig]);

  return (
    <div className="ops-section-grid">
      <Card
        title="Provider 可用性概览"
        extra={<Tag color="blue">只读安全视图</Tag>}
        className="ops-section-card surface-list-card"
      >
        {!runtimeConfig ? (
          <PanelState
            compact
            embedded
            eyebrow="提供者状态"
            title="尚未获取配置"
            description="刷新后可查看当前 provider 配置状态。"
            tone="warning"
          />
        ) : (
          <List
            dataSource={providerList}
            renderItem={(item) => <ProviderListItem item={item} />}
          />
        )}
      </Card>

      <Card
        title="可见模型列表"
        extra={<Tag>{status.available_models.length} 个</Tag>}
        className="ops-section-card surface-list-card"
      >
        {status.available_models.length === 0 ? (
          <PanelState
            compact
            embedded
            eyebrow="模型目录"
            title="未发现模型"
            description="当前 /models 没有返回可用模型，通常意味着服务还没加载完成。"
            tone="warning"
          />
        ) : (
          <List
            dataSource={status.available_models}
            renderItem={(modelId) => <ModelListItem modelId={modelId} configuredModel={status.configured_model} />}
          />
        )}
      </Card>
    </div>
  );
}
