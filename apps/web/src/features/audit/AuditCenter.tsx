import { EyeOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Card,
  Collapse,
  Descriptions,
  Grid,
  List,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import { startTransition, useEffect, useState } from "react";

import { listAuditLogs } from "../../services/api";
import type { AuditEntityType, AuditLog, Datasource, UserRole } from "../../types/api";
import { showError } from "../../utils/errorHandler";
import { PanelState } from "../../components/PanelState";
import {
  auditEntityLabels,
  auditRoleLabels,
  formatAuditAction,
  formatAuditTime,
  summarizeAuditDetail,
} from "./auditDisplay";

interface AuditCenterProps {
  datasources: Datasource[];
  onNavigate?: (tabKey: string) => void;
}

const entityOptions: Array<{ label: string; value: AuditEntityType }> = [
  { label: "数据源", value: "datasource" },
  { label: "语义层", value: "semantic_model" },
  { label: "查询会话", value: "query_session" },
  { label: "巡检规则", value: "monitor_rule" },
  { label: "巡检运行", value: "monitor_run" },
  { label: "告警", value: "alert" },
];

const roleOptions: Array<{ label: string; value: UserRole }> = [
  { label: "管理员", value: "admin" },
  { label: "分析师", value: "analyst" },
  { label: "审计员", value: "auditor" },
];

export function AuditCenter({ datasources }: AuditCenterProps) {
  const [datasourceId, setDatasourceId] = useState<string | undefined>(undefined);
  const [entityType, setEntityType] = useState<AuditEntityType | undefined>(undefined);
  const [actorRole, setActorRole] = useState<UserRole | undefined>(undefined);
  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [viewDetailTarget, setViewDetailTarget] = useState<AuditLog | null>(null);
  const screens = Grid.useBreakpoint();

  const querySessionCount = logs.filter((item) => item.entity_type === "query_session").length;
  const alertCount = logs.filter((item) => item.entity_type === "alert").length;
  const datasourceCount = logs.filter((item) => item.entity_type === "datasource").length;

  useEffect(() => {
    if (datasourceId && !datasources.some((item) => item.id === datasourceId)) {
      setDatasourceId(undefined);
    }
  }, [datasourceId, datasources]);

  useEffect(() => {
    async function reload() {
      setLoading(true);
      try {
        const result = await listAuditLogs({ datasourceId, entityType, actorRole, limit: 200 });
        setLoadError(null);
        startTransition(() => setLogs(result));
      } catch (error) {
        const isNetworkError =
          error instanceof TypeError ||
          (error instanceof Error && (error.message === "Failed to fetch" || error.message.includes("NetworkError")));
        const nextError = isNetworkError
          ? "无法连接审计接口，请确认后端服务和网络代理是否可用。"
          : (error instanceof Error ? error.message : "审计日志加载失败，请检查后端连接后重试");
        setLoadError(nextError);
        if (!isNetworkError) {
          showError(error, "审计日志加载失败");
        }
        startTransition(() => setLogs([]));
      } finally {
        setLoading(false);
      }
    }
    void reload();
  }, [datasourceId, entityType, actorRole]);

  function resetAuditFilters() {
    setDatasourceId(undefined);
    setEntityType(undefined);
    setActorRole(undefined);
  }

  return (
    <Space direction="vertical" size={20} style={{ width: "100%" }}>
      {loadError ? (
        <Alert
          showIcon
          type="error"
          message="审计中心暂不可用"
          description={loadError}
        />
      ) : null}
      <Card title="审计中心" className="audit-summary-card">
        <Space wrap className="ops-filter-bar">
          <Select
            allowClear
            placeholder="筛选数据源"
            style={{ width: 220 }}
            value={datasourceId}
            onChange={setDatasourceId}
            options={datasources.map((item) => ({ label: item.name, value: item.id }))}
          />
          <Select
            allowClear
            placeholder="筛选实体类型"
            style={{ width: 220 }}
            value={entityType}
            onChange={setEntityType}
            options={entityOptions}
          />
          <Select
            allowClear
            placeholder="筛选操作者角色"
            style={{ width: 220 }}
            value={actorRole}
            onChange={setActorRole}
            options={roleOptions}
          />
          <Button onClick={resetAuditFilters}>重置筛选</Button>
        </Space>
        <div className="ops-kpi-grid" style={{ marginTop: 16 }}>
          <div className="ops-kpi-tile">
            <span>日志总量</span>
            <strong>{String(logs.length)}</strong>
          </div>
          <div className="ops-kpi-tile">
            <span>查询会话</span>
            <strong>{String(querySessionCount)}</strong>
          </div>
          <div className="ops-kpi-tile">
            <span>告警</span>
            <strong>{String(alertCount)}</strong>
          </div>
          <div className="ops-kpi-tile">
            <span>数据源事件</span>
            <strong>{String(datasourceCount)}</strong>
          </div>
        </div>
      </Card>

      <Card className="ops-section-card surface-table-card audit-log-card">
        {screens.md ? (
          <Table
            rowKey="id"
            loading={loading}
            dataSource={logs}
            pagination={{ pageSize: 10 }}
            tableLayout="fixed"
            scroll={{ x: 920 }}
            locale={{
              emptyText: loadError ? (
                <PanelState
                  compact
                  embedded
                  eyebrow="审计日志"
                  title="审计服务不可用"
                  description={loadError}
                  tone="warning"
                />
              ) : (
                <PanelState
                  compact
                  embedded
                  eyebrow="审计日志"
                  title="暂无审计记录"
                  description="当前筛选条件下没有对应日志，建议放宽数据源、实体类型或角色过滤后再查看。"
                  tone="warning"
                />
              ),
            }}
            columns={[
              {
                title: "时间",
                dataIndex: "created_at",
                width: 150,
                render: (value: string) => <span className="audit-time">{formatAuditTime(value)}</span>,
              },
              {
                title: "动作",
                dataIndex: "action",
                width: 175,
                ellipsis: true,
                render: (value: string, item: AuditLog) => (
                  <Typography.Text>{formatAuditAction(value, item.entity_type)}</Typography.Text>
                ),
              },
              {
                title: "实体类型",
                dataIndex: "entity_type",
                width: 105,
                render: (value: string) => <Tag>{auditEntityLabels[value] ?? value}</Tag>,
              },
              {
                title: "操作者",
                width: 145,
                render: (_, item: AuditLog) => (
                  <Space direction="vertical" size={0} className="audit-actor">
                    <Typography.Text ellipsis={{ tooltip: item.actor_user_id }}>{item.actor_user_id}</Typography.Text>
                    <Typography.Text type="secondary">{auditRoleLabels[item.actor_role] ?? item.actor_role}</Typography.Text>
                  </Space>
                ),
              },
              {
                title: "详情",
                dataIndex: "detail",
                width: 285,
                render: (detail: Record<string, unknown>, item: AuditLog) => {
                  return (
                    <div className="audit-detail-preview">
                      <Typography.Text
                        className="text-secondary"
                        ellipsis={{ tooltip: summarizeAuditDetail(item.action, detail) }}
                      >
                        {summarizeAuditDetail(item.action, detail)}
                      </Typography.Text>
                      <Button
                        type="text"
                        size="small"
                        icon={<EyeOutlined />}
                        onClick={() => setViewDetailTarget(item)}
                        aria-label={`查看${formatAuditAction(item.action, item.entity_type)}详情`}
                        title="查看完整审计证据"
                      />
                    </div>
                  );
                },
              },
            ]}
          />
        ) : (
          <List
            className="audit-mobile-list"
            loading={loading}
            dataSource={logs}
            pagination={logs.length > 10 ? { pageSize: 10, size: "small" } : false}
            locale={{ emptyText: loadError ? "审计服务不可用" : "当前筛选条件下暂无审计记录" }}
            renderItem={(item) => (
              <List.Item
                className="audit-mobile-item"
                onClick={() => setViewDetailTarget(item)}
                actions={[
                  <Button
                    key="detail"
                    type="text"
                    icon={<EyeOutlined />}
                    aria-label={`查看${formatAuditAction(item.action, item.entity_type)}详情`}
                    title="查看审计详情"
                    onClick={(event) => {
                      event.stopPropagation();
                      setViewDetailTarget(item);
                    }}
                  />,
                ]}
              >
                <List.Item.Meta
                  title={
                    <Space wrap size={8}>
                      <Typography.Text strong>{formatAuditAction(item.action, item.entity_type)}</Typography.Text>
                      <Tag>{auditEntityLabels[item.entity_type] ?? item.entity_type}</Tag>
                    </Space>
                  }
                  description={
                    <div className="audit-mobile-copy">
                      <Typography.Text type="secondary">
                        {summarizeAuditDetail(item.action, item.detail)}
                      </Typography.Text>
                      <span>
                        {item.actor_user_id} · {auditRoleLabels[item.actor_role] ?? item.actor_role} · {formatAuditTime(item.created_at)}
                      </span>
                    </div>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </Card>
      <Modal
        title="审计日志详情"
        centered
        footer={null}
        width={screens.md ? 800 : "calc(100vw - 24px)"}
        onCancel={() => setViewDetailTarget(null)}
        open={viewDetailTarget !== null}
      >
        {viewDetailTarget ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            <Descriptions bordered size="small" column={1}>
              <Descriptions.Item label="动作">
                {formatAuditAction(viewDetailTarget.action, viewDetailTarget.entity_type)}
              </Descriptions.Item>
              <Descriptions.Item label="对象">
                {auditEntityLabels[viewDetailTarget.entity_type] ?? viewDetailTarget.entity_type} · {viewDetailTarget.entity_id}
              </Descriptions.Item>
              <Descriptions.Item label="操作者">
                {viewDetailTarget.actor_user_id} · {auditRoleLabels[viewDetailTarget.actor_role] ?? viewDetailTarget.actor_role}
              </Descriptions.Item>
              <Descriptions.Item label="时间">
                {formatAuditTime(viewDetailTarget.created_at)}
              </Descriptions.Item>
              <Descriptions.Item label="业务摘要">
                {summarizeAuditDetail(viewDetailTarget.action, viewDetailTarget.detail)}
              </Descriptions.Item>
            </Descriptions>
            <Collapse
              size="small"
              items={[
                {
                  key: "raw-evidence",
                  label: "原始审计证据",
                  children: <pre className="audit-raw-evidence">{JSON.stringify(viewDetailTarget.detail, null, 2)}</pre>,
                },
              ]}
            />
          </Space>
        ) : null}
      </Modal>
    </Space>
  );
}
