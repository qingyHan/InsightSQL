import { Alert, Button, Segmented, Space, message } from "antd";
import { useEffect, useState } from "react";

import { usePersistentState } from "../../hooks/usePersistentState";
import { getLLMRuntimeConfig, getLocalLLMStatus, updateLLMRuntimeConfig } from "../../services/api";
import type { LLMRuntimeConfig, LocalLLMStatus } from "../../types/api";
import { PanelState } from "../../components/PanelState";
import { LocalLLMStatusHeader } from "./LocalLLMStatusHeader";
import { LocalLLMOverviewSection } from "./LocalLLMOverviewSection";
import { LocalLLMConnectivitySection } from "./LocalLLMConnectivitySection";
import { normalizeLocalLLMSection, type LocalLLMSection, type PersistedLocalLLMSection } from "./localLLMSectionState";
import type { LocalLLMPanelProps } from "./types";
import { formatErrorMessage } from "../../utils/errorHandler";

export function LocalLLMPanel({ actorRole, onRuntimeChanged }: LocalLLMPanelProps) {
  const [status, setStatus] = useState<LocalLLMStatus | null>(null);
  const [runtimeConfig, setRuntimeConfig] = useState<LLMRuntimeConfig | null>(null);
  const [loading, setLoading] = useState(false);
  const [savingMode, setSavingMode] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [storedActiveSection, setStoredActiveSection] = usePersistentState<PersistedLocalLLMSection>(
    "insightsql-local-llm-section",
    "overview",
  );
  const activeSection: LocalLLMSection = normalizeLocalLLMSection(storedActiveSection);

  async function loadStatus() {
    setLoading(true);
    try {
      const [statusPayload, runtimePayload] = await Promise.all([getLocalLLMStatus(), getLLMRuntimeConfig()]);
      setStatus(statusPayload);
      setRuntimeConfig(runtimePayload);
      setLoadError(null);
    } catch (error) {
      setLoadError(formatErrorMessage(error));
      const text = error instanceof Error ? error.message : "模型运行时状态加载失败";
      message.error({ content: text, key: "local-llm-load" });
    } finally {
      setLoading(false);
    }
  }

  async function handleRuntimeModeChange(value: string) {
    setSavingMode(true);
    try {
      const payload = await updateLLMRuntimeConfig(value);
      setRuntimeConfig(payload);
      await loadStatus();
      if (onRuntimeChanged) {
        await onRuntimeChanged();
      }
    } catch (error) {
      const text = error instanceof Error ? error.message : "运行模式切换失败";
      message.error({ content: text, key: "local-llm-mode" });
    } finally {
      setSavingMode(false);
    }
  }

  useEffect(() => {
    void loadStatus();
  }, [actorRole]);

  useEffect(() => {
    if (storedActiveSection !== activeSection) {
      setStoredActiveSection(activeSection);
    }
  }, [activeSection, setStoredActiveSection, storedActiveSection]);

  if (actorRole === "business_user") {
    return (
      <PanelState
        compact
        eyebrow="模型运行时"
        title="当前角色不可查看"
        description="模型运行时属于治理与运维信息，仅对管理员、分析师和审计员开放。"
        tone="neutral"
      />
    );
  }

  if (!status && loading) {
    return (
      <PanelState
        compact
        loading
        eyebrow="模型运行时"
        title="模型运行状态加载中"
        description="正在检查当前路由模式、Provider 配置和模型可用状态。"
        tone="info"
      />
    );
  }

  if (!status) {
    return (
      <PanelState
        compact
        eyebrow="模型运行时"
        title={loadError ? "模型运行时暂不可用" : "尚未获取状态"}
        description={loadError ?? "点击下方按钮重新检查当前模型服务。"}
        tone="warning"
        action={
          <Button type="primary" onClick={() => void loadStatus()} loading={loading}>
            重新检查
          </Button>
        }
      />
    );
  }

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }} className="runtime-workspace">
      {loadError ? (
        <Alert showIcon type="error" message="模型状态刷新失败" description={`${loadError} 当前仍显示最近一次成功加载的数据。`} />
      ) : null}
      <LocalLLMStatusHeader
        status={status}
        runtimeConfig={runtimeConfig}
        loading={loading}
        onLoadStatus={loadStatus}
      />

      <div className="ops-subnav-toolbar">
        <Segmented
          block
          value={activeSection}
          onChange={(value) => setStoredActiveSection(value as LocalLLMSection)}
          options={[
            { label: "总览", value: "overview" },
            { label: "连接详情", value: "connectivity" },
          ]}
        />
      </div>

      {activeSection === "overview" ? (
        <LocalLLMOverviewSection status={status} runtimeConfig={runtimeConfig} />
      ) : null}

      {activeSection === "connectivity" ? (
        <LocalLLMConnectivitySection
          status={status}
          runtimeConfig={runtimeConfig}
          loading={loading}
          savingMode={savingMode}
          actorRole={actorRole}
          onRuntimeModeChange={handleRuntimeModeChange}
        />
      ) : null}

    </Space>
  );
}
