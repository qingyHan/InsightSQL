import { ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Collapse, Segmented, Space, Tooltip } from "antd";
import { useEffect, useState } from "react";

import { usePersistentState } from "../../hooks/usePersistentState";
import {
  downloadAccessControlArchiveZip,
  downloadAccessControlShareMarkdown,
  getAccessControlSummary,
} from "../../services/api";
import type {
  AccessControlSummary,
  Datasource,
  UserRole,
} from "../../types/api";
import { createExportActions } from "../../utils/createExportActions";
import { formatErrorMessage, showError, showSuccess } from "../../utils/errorHandler";
import { AuditCenter } from "../audit/AuditCenter";
import { PanelState } from "../../components/PanelState";
import { AccessControlActorCard } from "./AccessControlActorCard";
import { AccessControlBlockersCard } from "./AccessControlBlockersCard";
import { AccessControlDatasourcePoliciesCard } from "./AccessControlDatasourcePoliciesCard";
import { AccessControlLLMPolicyCard } from "./AccessControlLLMPolicyCard";
import { AccessControlOverviewCard } from "./AccessControlOverviewCard";
import { AccessControlRoleMatrixCard } from "./AccessControlRoleMatrixCard";
import { AccessControlSecurityBaselineCard } from "./AccessControlSecurityBaselineCard";
import { isRecord } from "../../utils/recordHelpers";

interface AccessControlPanelProps {
  actorRole: UserRole;
  datasources: Datasource[];
  onNavigate?: (tabKey: string) => void;
}

type AccessControlSection = "overview" | "audit";

/**
 * AccessControlPanel 主协调器（~130 行）
 * 职责：
 * - 加载权限中心数据
 * - 管理加载状态
 * - 协调子组件的数据流
 */
export function AccessControlPanel({ actorRole, datasources }: AccessControlPanelProps) {
  const [payload, setPayload] = useState<AccessControlSummary | null>(null);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const canViewAudit = actorRole === "admin" || actorRole === "auditor";
  const [storedActiveSection, setStoredActiveSection] = usePersistentState<AccessControlSection>(
    "insightsql-access-control-section",
    "overview",
  );
  const activeSection: AccessControlSection = storedActiveSection === "audit" && canViewAudit ? "audit" : "overview";

  useEffect(() => {
    if (storedActiveSection !== activeSection) {
      setStoredActiveSection(activeSection);
    }
  }, [activeSection, setStoredActiveSection, storedActiveSection]);

  async function loadAccessControlData(options?: { announce?: boolean; allowStateUpdate?: () => boolean }) {
    const announce = options?.announce ?? false;
    const allowStateUpdate = options?.allowStateUpdate ?? (() => true);

    setLoading(true);
    try {
      const nextPayload = await getAccessControlSummary();
      if (!allowStateUpdate()) {
        return;
      }
      setPayload(nextPayload);
      setLoadError(null);
      if (announce) {
        showSuccess("权限中心已刷新");
      }
    } catch (error) {
      if (allowStateUpdate()) {
        setLoadError(formatErrorMessage(error));
        showError(error, "权限中心加载失败");
      }
    } finally {
      if (allowStateUpdate()) {
        setLoading(false);
      }
    }
  }

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      await loadAccessControlData({ allowStateUpdate: () => !cancelled });
    })();

    return () => {
      cancelled = true;
    };
  }, [actorRole]);

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await loadAccessControlData({ announce: true });
    } finally {
      setRefreshing(false);
    }
  }

  const showOverviewLoadingState = activeSection === "overview" && !payload && loading;
  const showOverviewEmptyState = activeSection === "overview" && !payload && !loading;

  // 提取数据并做类型安全的过滤
  const overview = payload?.overview ?? {};
  const currentActor = payload?.current_actor ?? {};
  const roleMatrix = Array.isArray(payload?.role_matrix)
    ? (payload.role_matrix as Record<string, unknown>[]).filter(isRecord)
    : [];
  const datasourcePolicies = Array.isArray(payload?.datasource_policies)
    ? (payload.datasource_policies as Record<string, unknown>[]).filter(isRecord)
    : [];
  const llmDataPolicy = isRecord(payload?.llm_data_policy) ? payload.llm_data_policy : {};
  const llmDataPolicySummary = isRecord(llmDataPolicy.summary) ? llmDataPolicy.summary : {};
  const llmPolicyStages = Array.isArray(llmDataPolicy.stage_profiles)
    ? (llmDataPolicy.stage_profiles as Record<string, unknown>[]).filter(isRecord)
    : [];
  const llmPrinciples = Array.isArray(llmDataPolicy.principles)
    ? (llmDataPolicy.principles as unknown[]).filter(
        (item): item is string => typeof item === "string" && item.trim().length > 0,
      )
    : [];
  const securityBaseline = isRecord(payload?.security_baseline) ? payload.security_baseline : {};
  const securityBaselineSummary = isRecord(securityBaseline.summary) ? securityBaseline.summary : {};
  const securityChecks = Array.isArray(securityBaseline.checks)
    ? (securityBaseline.checks as Record<string, unknown>[]).filter(isRecord)
    : [];
  const deploymentModes = Array.isArray(securityBaseline.deployment_modes)
    ? (securityBaseline.deployment_modes as Record<string, unknown>[]).filter(isRecord)
    : [];
  const blockers = Array.isArray(payload?.blockers)
    ? (payload.blockers as Record<string, unknown>[]).filter(isRecord)
    : [];

  // 导出操作定义
  const summaryExportActions = createExportActions([
    {
      key: "share",
      label: "导出分享摘要",
      download: downloadAccessControlShareMarkdown,
      filename: "access-control-share-latest.md",
      successLabel: "权限治理分享摘要",
      primary: true,
    },
    {
      key: "archive",
      label: "导出完整归档",
      download: downloadAccessControlArchiveZip,
      filename: "access-control-archive-latest.zip",
      successLabel: "权限治理归档",
    },
  ]);
  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }} className="access-workspace">
      <div className="ops-subnav-toolbar ops-subnav-toolbar-with-action">
        <Segmented
          block
          value={activeSection}
          onChange={(value) => setStoredActiveSection(value as AccessControlSection)}
          options={[
            { label: "权限总览", value: "overview" },
            ...(canViewAudit ? [{ label: "审计日志", value: "audit" as const }] : []),
          ]}
        />
        {activeSection === "overview" ? (
          <Tooltip title="刷新权限快照">
            <Button
              aria-label="刷新权限快照"
              icon={<ReloadOutlined />}
              loading={refreshing}
              onClick={() => void handleRefresh()}
            />
          </Tooltip>
        ) : null}
      </div>

      {loadError && payload ? (
        <Alert showIcon type="error" message="权限快照刷新失败" description={`${loadError} 当前仍显示最近一次成功加载的数据。`} />
      ) : null}

      {activeSection === "audit" ? (
        <AuditCenter datasources={datasources} />
      ) : (
        <>
          {showOverviewLoadingState ? (
            <PanelState
              compact
              loading
              eyebrow="权限管理"
              title="权限中心加载中"
              description="正在汇总角色矩阵、语义层权限策略、敏感字段和治理缺口。"
              tone="info"
            />
          ) : null}

          {showOverviewEmptyState ? (
            <PanelState
              compact
              eyebrow="权限管理"
              title={loadError ? "权限中心暂不可用" : "暂无权限治理摘要"}
              description={loadError ?? "当前还没有可展示的权限中心快照。"}
              tone="warning"
              action={
                <Button type="primary" onClick={() => void loadAccessControlData()} loading={loading}>
                  重新加载
                </Button>
              }
            />
          ) : null}

          {payload ? (
            <>
              <AccessControlOverviewCard
                overview={overview}
                blockers={blockers}
                summaryExportActions={summaryExportActions}
              />

              <div className="training-ops-section-grid animate-slideInUp">
                <AccessControlActorCard currentActor={currentActor} />

                <AccessControlBlockersCard blockers={blockers} />
              </div>

              <Collapse
                ghost
                size="small"
                items={[
                  {
                    key: "access-control-details",
                    label: "详细策略与矩阵",
                    children: (
                      <Space direction="vertical" size={16} style={{ width: "100%" }}>
                        <AccessControlLLMPolicyCard
                          llmDataPolicy={llmDataPolicy}
                          llmDataPolicySummary={llmDataPolicySummary}
                          llmPolicyStages={llmPolicyStages}
                          llmPrinciples={llmPrinciples}
                          actorRole={actorRole}
                          onOpenAudit={canViewAudit ? () => setStoredActiveSection("audit") : undefined}
                        />

                        <AccessControlSecurityBaselineCard
                          securityBaseline={securityBaseline}
                          securityBaselineSummary={securityBaselineSummary}
                          securityChecks={securityChecks}
                          deploymentModes={deploymentModes}
                        />

                        <AccessControlRoleMatrixCard roleMatrix={roleMatrix} />

                        <AccessControlDatasourcePoliciesCard datasourcePolicies={datasourcePolicies} />
                      </Space>
                    ),
                  },
                ]}
              />
            </>
          ) : null}
        </>
      )}
    </Space>
  );
}
