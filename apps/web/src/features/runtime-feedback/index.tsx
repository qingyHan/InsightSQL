import { Alert, Button, Collapse, Space } from "antd";
import { useEffect, useState } from "react";

import {
  createRuntimeFeedbackRefreshRun,
  getRuntimeFeedbackDashboard,
  getRuntimeFeedbackTrainingPack,
} from "../../services/api";
import type {
  RuntimeFeedbackDashboard,
  RuntimeFeedbackTrainingPack,
  UserRole,
} from "../../types/api";
import { showError, showSuccess } from "../../utils/errorHandler";
import { PanelState } from "../../components/PanelState";
import { RuntimeFeedbackOverview } from "./RuntimeFeedbackOverview";
import { RuntimeFeedbackTrainingPack as RuntimeFeedbackTrainingPackComponent } from "./RuntimeFeedbackTrainingPack";
import { RuntimeFeedbackDistributions } from "./RuntimeFeedbackDistributions";

interface RuntimeFeedbackPanelProps {
  actorRole: UserRole;
  onNavigate?: (tabKey: string) => void;
}

export function RuntimeFeedbackPanel({ actorRole, onNavigate }: RuntimeFeedbackPanelProps) {
  const [dashboard, setDashboard] = useState<RuntimeFeedbackDashboard | null>(null);
  const [trainingPack, setTrainingPack] = useState<RuntimeFeedbackTrainingPack | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [embeddedSection, setEmbeddedSection] = useState<"training" | "distributions" | undefined>(undefined);

  async function load() {
    setLoading(true);
    try {
      const [dashboardPayload, trainingPackPayload] = await Promise.all([
        getRuntimeFeedbackDashboard(),
        getRuntimeFeedbackTrainingPack(),
      ]);
      setDashboard(dashboardPayload);
      setTrainingPack(trainingPackPayload);
      setLoadError(null);
    } catch (error) {
      const isNetworkError =
        error instanceof TypeError ||
        (error instanceof Error && (error.message === "Failed to fetch" || error.message.includes("NetworkError")));
      const nextError = isNetworkError
        ? "无法连接运行期反馈接口，请确认后端服务和离线资产是否已准备。"
        : (error instanceof Error ? error.message : "运行期反馈加载失败，请稍后重试");
      setLoadError(nextError);
      if (!isNetworkError) {
        showError(error, "运行期反馈加载失败");
      }
    } finally {
      setLoading(false);
    }
  }

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await createRuntimeFeedbackRefreshRun();
      await load();
      showSuccess("运行期反馈资产已刷新");
    } catch (error) {
      showError(error, "运行期反馈资产刷新失败");
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    void load();
  }, [actorRole]);

  if (actorRole === "business_user") {
    return (
      <PanelState
        compact
        title="当前角色不可查看"
        description="运行期反馈属于治理与训练准备信息，仅对管理员、分析师和审计员开放。"
      />
    );
  }

  if (!dashboard && loading) {
    return (
      <PanelState
        compact
        loading
        eyebrow="运行反馈"
        title="运行期反馈概览加载中"
        description="正在汇总运行反馈、偏好样本、修订样本和训练候选状态。"
        tone="info"
      />
    );
  }

  if (!dashboard || !trainingPack) {
    return (
      <PanelState
        compact
        eyebrow="运行反馈"
        title={loadError ? "运行期反馈暂不可用" : "尚未获取运行期反馈概览"}
        description={loadError ?? "点击下方按钮重新加载当前反馈摘要。"}
        tone="warning"
        action={
          <Space wrap style={{ justifyContent: "center" }}>
            <Button type="primary" onClick={() => void handleRefresh()} loading={refreshing}>
              刷新反馈资产
            </Button>
          </Space>
        }
      />
    );
  }

  return (
    <Space direction="vertical" size={20} style={{ width: "100%" }}>
      {loadError ? <Alert showIcon type="error" message="反馈闭环加载异常" description={loadError} /> : null}
      <RuntimeFeedbackOverview
        dashboard={dashboard}
        trainingPack={trainingPack}
        actorRole={actorRole}
        onNavigate={onNavigate}
        refreshing={refreshing}
        onRefresh={handleRefresh}
        setActiveSection={(section) => {
          if (section === "training" || section === "distributions") {
            setEmbeddedSection(section);
          }
        }}
      />

      <Collapse
        ghost
        size="small"
        activeKey={embeddedSection ? [embeddedSection] : []}
        onChange={(keys) => {
          const nextKey = Array.isArray(keys) ? keys[0] : keys;
          setEmbeddedSection(nextKey === "training" || nextKey === "distributions" ? nextKey : undefined);
        }}
        items={[
          {
            key: "training",
            label: "反馈训练包",
            children: <RuntimeFeedbackTrainingPackComponent trainingPack={trainingPack} />,
          },
          {
            key: "distributions",
            label: "反馈分布",
            children: <RuntimeFeedbackDistributions dashboard={dashboard} />,
          },
        ]}
      />
    </Space>
  );
}
