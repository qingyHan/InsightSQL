import {
  DeleteOutlined,
  DeploymentUnitOutlined,
  EditOutlined,
  PauseOutlined,
  PlayCircleOutlined,
  PlusOutlined,
} from "@ant-design/icons";
import {
  Button,
  Card,
  Collapse,
  Drawer,
  Form,
  Grid,
  Input,
  InputNumber,
  List,
  message,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { startTransition, useCallback, useEffect, useMemo, useState } from "react";

import { usePersistentState } from "../../hooks/usePersistentState";
import {
  createMonitorRule,
  createMonitorRuleRunTask,
  archiveMonitorRule,
  getSemanticConfig,
  listAlerts,
  listMonitorRules,
  updateMonitorRule,
  updateAlertStatus,
} from "../../services/api";
import type {
  AlertRecord,
  AlertStatus,
  Datasource,
  MonitorRule,
  SemanticConfig,
  UserRole,
} from "../../types/api";
import { waitForBackgroundTaskCompletion } from "../../utils/backgroundTasks";
import { showError, showSuccess } from "../../utils/errorHandler";
import { PanelState } from "../../components/PanelState";
import { PaginatedList } from "../../components/PaginatedList";
import { MONITOR_RULE_STATUS_COLORS, ALERT_SEVERITY_COLORS } from "../../constants/colors";
import { isSemanticDatasourceCandidate } from "../../utils/semanticDatasource";
import { alertSeverityLabels, alertStatusLabels, statusColorMap } from "./constants";

interface AlertCenterProps {
  actorRole: UserRole;
  datasources: Datasource[];
  onNavigate?: (tabKey: string) => void;
}

function formatAlertTime(value?: string | null) {
  if (!value) return "尚未触发";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN");
}

export function AlertCenter({ actorRole, datasources, onNavigate }: AlertCenterProps) {
  const [datasourceId, setDatasourceId] = usePersistentState<string | undefined>(
    "insightsql-alert-datasource",
    undefined,
  );
  const [statusFilter, setStatusFilter] = usePersistentState<AlertStatus | undefined>(
    "insightsql-alert-status",
    undefined,
  );
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [rules, setRules] = useState<MonitorRule[]>([]);
  const [semanticConfig, setSemanticConfig] = useState<SemanticConfig | null>(null);
  const [semanticLoading, setSemanticLoading] = useState(false);
  const [selectedAlertId, setSelectedAlertId] = usePersistentState<string | undefined>(
    "insightsql-alert-selected",
    undefined,
  );
  const [submitting, setSubmitting] = useState(false);
  const [actionNote, setActionNote] = useState("");
  const [ruleModalOpen, setRuleModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<MonitorRule | null>(null);
  const [detailOpen, setDetailOpen] = useState(false);
  const [form] = Form.useForm();
  const screens = Grid.useBreakpoint();

  const canCreateRule = actorRole === "admin";
  const canManageAlerts = actorRole === "admin" || actorRole === "analyst";
  const governedDatasources = useMemo(
    () => datasources.filter(isSemanticDatasourceCandidate),
    [datasources],
  );
  const activeDatasources = useMemo(
    () => governedDatasources.filter((item) => item.status === "active"),
    [governedDatasources],
  );
  const selectableDatasources = activeDatasources.length > 0 ? activeDatasources : governedDatasources;
  const semanticMetrics = semanticConfig?.metrics ?? [];
  const semanticDimensions = semanticConfig?.dimensions ?? [];
  const hasSemanticMetrics = semanticMetrics.length > 0;

  useEffect(() => {
    if (datasourceId && !selectableDatasources.some((item) => item.id === datasourceId)) {
      setDatasourceId(undefined);
    }
  }, [datasourceId, selectableDatasources, setDatasourceId]);

  useEffect(() => {
    if (datasourceId || selectableDatasources.length === 0) return;

    let cancelled = false;
    void (async () => {
      const candidates = await Promise.all(
        selectableDatasources.map(async (item) => {
          try {
            const payload = await getSemanticConfig(item.id);
            return { id: item.id, hasMetrics: payload.config.metrics.length > 0 };
          } catch {
            return { id: item.id, hasMetrics: false };
          }
        }),
      );
      if (!cancelled) {
        setDatasourceId(candidates.find((item) => item.hasMetrics)?.id ?? selectableDatasources[0].id);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [datasourceId, selectableDatasources, setDatasourceId]);

  useEffect(() => {
    if (!datasourceId) {
      setSemanticConfig(null);
      return;
    }

    let cancelled = false;
    setSemanticLoading(true);
    void getSemanticConfig(datasourceId)
      .then((payload) => {
        if (!cancelled) setSemanticConfig(payload.config);
      })
      .catch(() => {
        if (!cancelled) setSemanticConfig(null);
      })
      .finally(() => {
        if (!cancelled) setSemanticLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [datasourceId]);

  useEffect(() => {
    if (selectedAlertId && !alerts.some((item) => item.id === selectedAlertId)) {
      setSelectedAlertId(alerts[0]?.id);
    }
  }, [alerts, selectedAlertId, setSelectedAlertId]);

  const reload = useCallback(
    async (targetDatasourceId = datasourceId, targetStatus = statusFilter) => {
      if (!targetDatasourceId) {
        startTransition(() => {
          setRules([]);
          setAlerts([]);
        });
        return;
      }
      try {
        const [ruleList, alertList] = await Promise.all([
          listMonitorRules(targetDatasourceId),
          listAlerts(targetDatasourceId, targetStatus),
        ]);
        startTransition(() => {
          setRules(ruleList);
          setAlerts(alertList);
        });
      } catch (error) {
        showError(error, "加载巡检数据失败");
      }
    },
    [datasourceId, statusFilter],
  );

  useEffect(() => {
    void reload();
  }, [datasourceId, reload, statusFilter]);

  function openCreateRule() {
    if (!hasSemanticMetrics) return;
    setEditingRule(null);
    form.setFieldsValue({
      comparison_basis: "period_over_period",
      period_days: 30,
      threshold_ratio: 0.15,
      top_n: 5,
      schedule_minutes: 60,
      dedup_window_minutes: 180,
      min_consecutive_runs: 1,
      forecast_window_count: 3,
    });
    setRuleModalOpen(true);
  }

  function openEditRule(rule: MonitorRule) {
    setEditingRule(rule);
    form.setFieldsValue({
      name: rule.name,
      metric_name: rule.metric_name,
      dimension_name: rule.dimension_name,
      comparison_basis: rule.comparison_basis,
      period_days: rule.period_days,
      threshold_ratio: rule.threshold_ratio,
      top_n: rule.top_n,
      schedule_minutes: rule.schedule_minutes,
      dedup_window_minutes: rule.dedup_window_minutes,
      min_consecutive_runs: rule.min_consecutive_runs,
      forecast_window_count: rule.forecast_window_count,
    });
    setRuleModalOpen(true);
  }

  function closeRuleModal() {
    setRuleModalOpen(false);
    setEditingRule(null);
    form.resetFields();
  }

  async function handleSaveRule(values: Record<string, unknown>) {
    if (!datasourceId) {
      message.warning("请先选择数据源");
      return;
    }
    setSubmitting(true);
    try {
      if (editingRule) {
        await updateMonitorRule(editingRule.id, values);
        showSuccess("巡检规则已更新");
      } else {
        await createMonitorRule({
          datasource_id: datasourceId,
          status: "active",
          ...values,
        });
        showSuccess("巡检规则已创建");
      }
      closeRuleModal();
      await reload(datasourceId);
    } catch (error) {
      showError(error, editingRule ? "更新规则失败" : "创建规则失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggleRule(rule: MonitorRule) {
    setSubmitting(true);
    try {
      const nextStatus = rule.status === "active" ? "paused" : "active";
      await updateMonitorRule(rule.id, { status: nextStatus });
      showSuccess(nextStatus === "active" ? "巡检规则已启用" : "巡检规则已暂停");
      await reload(datasourceId);
    } catch (error) {
      showError(error, rule.status === "active" ? "暂停规则失败" : "启用规则失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleArchiveRule(rule: MonitorRule) {
    setSubmitting(true);
    try {
      await archiveMonitorRule(rule.id);
      showSuccess("巡检规则已归档");
      await reload(datasourceId);
    } catch (error) {
      showError(error, "归档规则失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRunRule(ruleId: string) {
    setSubmitting(true);
    try {
      const response = await createMonitorRuleRunTask(ruleId);
      message.loading({ content: "已提交后台巡检任务…", key: "monitor-run-task", duration: 0 });
      await waitForBackgroundTaskCompletion(response.task.id, {
        failureMessage: "后台巡检任务失败。",
        timeoutMessage: "后台巡检跟踪超时。",
      });
      await reload(datasourceId);
      showSuccess("巡检任务已完成");
      message.destroy("monitor-run-task");
    } catch (error) {
      message.destroy("monitor-run-task");
      showError(error, "巡检执行失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleAcknowledge() {
    if (!selectedAlert) return;
    setSubmitting(true);
    try {
      const updated = await updateAlertStatus(selectedAlert.id, "acknowledged", actionNote || undefined);
      showSuccess("告警已确认");
      await reload(datasourceId);
      setSelectedAlertId(updated.id);
      setActionNote("");
    } catch (error) {
      showError(error, "告警确认失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleClose() {
    if (!selectedAlert) return;
    setSubmitting(true);
    try {
      const updated = await updateAlertStatus(selectedAlert.id, "closed", actionNote || undefined);
      showSuccess("告警已关闭");
      await reload(datasourceId);
      setSelectedAlertId(updated.id);
      setActionNote("");
    } catch (error) {
      showError(error, "关闭告警失败");
    } finally {
      setSubmitting(false);
    }
  }

  function resetAlertFilters() {
    setStatusFilter(undefined);
    setSelectedAlertId(undefined);
  }

  function handleSelectDatasource(value: string) {
    setDatasourceId(value);
    setSelectedAlertId(undefined);
    setSemanticConfig(null);
  }

  const openAlertCount = alerts.filter((item) => item.status === "open").length;
  const criticalAlertCount = alerts.filter((item) => item.severity === "critical").length;
  const selectedAlert = useMemo(
    () => alerts.find((item) => item.id === selectedAlertId) ?? alerts[0],
    [alerts, selectedAlertId],
  );

  const alertDetail =
    selectedAlert && canManageAlerts ? (
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Typography.Paragraph className="alert-detail-summary">{selectedAlert.summary}</Typography.Paragraph>
        <Space wrap size={6}>
          <Tag color={statusColorMap[selectedAlert.status]}>{alertStatusLabels[selectedAlert.status]}</Tag>
          <Tag color={ALERT_SEVERITY_COLORS[selectedAlert.severity]}>
            {alertSeverityLabels[selectedAlert.severity]}
          </Tag>
        </Space>
        <Input.TextArea
          placeholder="补充处置备注（可选）"
          value={actionNote}
          onChange={(event) => setActionNote(event.target.value)}
          rows={3}
        />
        <Space wrap>
          {selectedAlert.status === "open" ? (
            <Button type="primary" onClick={handleAcknowledge} loading={submitting}>
              确认并接手
            </Button>
          ) : null}
          {selectedAlert.status !== "closed" ? (
            <Button danger onClick={handleClose} loading={submitting}>
              关闭告警
            </Button>
          ) : null}
        </Space>
      </Space>
    ) : null;

  if (selectableDatasources.length === 0) {
    return (
      <PanelState
        eyebrow="尚未连接数据"
        title="暂无可巡检数据源"
        description="连接并同步问数数据源后即可创建规则。原始输入源不参与主动巡检。"
        tone="warning"
        action={
          <Button type="primary" onClick={() => onNavigate?.("datasource")}>
            添加数据源
          </Button>
        }
      />
    );
  }

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }} className="alert-workspace">
      {/* ── 工具栏 ── */}
      <div className="alert-toolbar">
        <Select
          placeholder="选择数据源"
          options={selectableDatasources.map((item) => ({ label: item.name, value: item.id }))}
          value={datasourceId}
          onChange={handleSelectDatasource}
          style={{ width: 240 }}
        />
        <Select
          allowClear
          placeholder="告警状态"
          style={{ width: 140 }}
          value={statusFilter}
          onChange={setStatusFilter}
          options={[
            { label: "待处理", value: "open" },
            { label: "已确认", value: "acknowledged" },
            { label: "已关闭", value: "closed" },
          ]}
        />
        <Button onClick={resetAlertFilters}>重置</Button>
        <div className="semantic-toolbar-spacer" />
        {canCreateRule && hasSemanticMetrics ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreateRule} loading={semanticLoading}>
            新建规则
          </Button>
        ) : canCreateRule && !semanticLoading ? (
          <Button icon={<DeploymentUnitOutlined />} onClick={() => onNavigate?.("semantic")}>
            配置语义模型
          </Button>
        ) : null}
      </div>

      {/* ── KPI 区 ── */}
      {datasourceId && (
        <div className="alert-priority-strip">
          <div>
            <span>待处理</span>
            <strong>{String(openAlertCount)}</strong>
            <small>需要确认责任人或补充处置记录</small>
          </div>
          <div className={criticalAlertCount > 0 ? "is-critical" : ""}>
            <span>高风险</span>
            <strong>{String(criticalAlertCount)}</strong>
            <small>{criticalAlertCount > 0 ? "优先检查异常影响范围" : "当前没有高风险告警"}</small>
          </div>
          <span className="alert-priority-meta">
            {rules.length} 条规则 · {alerts.length} 条告警
          </span>
        </div>
      )}

      {/* ── 双栏主体 ── */}
      {datasourceId ? (
        <div className="alert-center-body">
          {/* 左栏：规则列表 */}
          <Card size="small" title="监控规则" extra={`${rules.length} 条`} className="ops-section-card">
            {rules.length === 0 ? (
              <Typography.Text type="secondary">
                {hasSemanticMetrics ? "暂无巡检规则。" : "当前数据源没有可用于巡检的语义指标。"}
              </Typography.Text>
            ) : (
              <PaginatedList
                dataSource={rules}
                renderItem={(rule) => (
                  <List.Item className="monitor-rule-item">
                    <List.Item.Meta
                      title={rule.name}
                      description={
                        <Space size={4}>
                          <Tag color={MONITOR_RULE_STATUS_COLORS[rule.status]} style={{ fontSize: 10 }}>
                            {rule.status === "active" ? "运行中" : "已暂停"}
                          </Tag>
                          <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                            {rule.metric_name}
                          </Typography.Text>
                        </Space>
                      }
                    />
                    {canCreateRule ? (
                      <Space size={2} className="monitor-rule-actions">
                        <Tooltip title="立即运行">
                          <Button
                            aria-label={`运行规则 ${rule.name}`}
                            type="text"
                            icon={<PlayCircleOutlined />}
                            disabled={rule.status !== "active"}
                            loading={submitting}
                            onClick={() => handleRunRule(rule.id)}
                          />
                        </Tooltip>
                        <Tooltip title="编辑规则">
                          <Button
                            aria-label={`编辑规则 ${rule.name}`}
                            type="text"
                            icon={<EditOutlined />}
                            onClick={() => openEditRule(rule)}
                          />
                        </Tooltip>
                        <Tooltip title={rule.status === "active" ? "暂停规则" : "启用规则"}>
                          <Button
                            aria-label={`${rule.status === "active" ? "暂停" : "启用"}规则 ${rule.name}`}
                            type="text"
                            icon={rule.status === "active" ? <PauseOutlined /> : <PlayCircleOutlined />}
                            loading={submitting}
                            onClick={() => handleToggleRule(rule)}
                          />
                        </Tooltip>
                        <Popconfirm
                          title="归档这条巡检规则？"
                          description="历史运行和告警仍会保留，规则归档后不再调度。"
                          okText="归档"
                          cancelText="取消"
                          onConfirm={() => handleArchiveRule(rule)}
                        >
                          <Tooltip title="归档规则">
                            <Button
                              aria-label={`归档规则 ${rule.name}`}
                              type="text"
                              danger
                              icon={<DeleteOutlined />}
                            />
                          </Tooltip>
                        </Popconfirm>
                      </Space>
                    ) : null}
                  </List.Item>
                )}
              />
            )}
          </Card>

          {/* 右栏：告警列表 + 详情 */}
          <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
            <Card size="small" title="告警列表" extra={`${alerts.length} 条`} className="ops-section-card">
              {alerts.length === 0 ? (
                <Typography.Text type="secondary">当前没有符合条件的告警。</Typography.Text>
              ) : (
                <PaginatedList
                  dataSource={alerts}
                  renderItem={(alert) => (
                    <List.Item
                      style={{
                        cursor: "pointer",
                        background: selectedAlert?.id === alert.id ? "var(--app-accent-dim)" : undefined,
                        borderLeft:
                          selectedAlert?.id === alert.id ? "3px solid var(--app-accent)" : "3px solid transparent",
                        borderRadius: 8,
                        transition: "background 0.15s, border-color 0.15s",
                      }}
                      onClick={() => {
                        setSelectedAlertId(alert.id);
                        if (!screens.lg) setDetailOpen(true);
                      }}
                    >
                      <List.Item.Meta
                        title={<Typography.Text style={{ fontSize: 13 }}>{alert.title}</Typography.Text>}
                        description={
                          <Space size={4}>
                            <Tag color={statusColorMap[alert.status]} style={{ fontSize: 10 }}>
                              {alertStatusLabels[alert.status]}
                            </Tag>
                            <Tag color={ALERT_SEVERITY_COLORS[alert.severity]} style={{ fontSize: 10 }}>
                              {alertSeverityLabels[alert.severity]}
                            </Tag>
                            <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                              {formatAlertTime(alert.last_triggered_at)}
                            </Typography.Text>
                          </Space>
                        }
                      />
                    </List.Item>
                  )}
                />
              )}
            </Card>

            {/* 选中告警详情 */}
            {alertDetail ? (
              <Card size="small" title={selectedAlert?.title} className="alert-desktop-detail">
                {alertDetail}
              </Card>
            ) : null}
          </div>
        </div>
      ) : (
        <Card>
          <Typography.Text type="secondary">请先在上方选择数据源。</Typography.Text>
        </Card>
      )}

      {/* ── 创建 / 编辑规则 Modal ── */}
      <Modal
        title={editingRule ? "编辑巡检规则" : "新建巡检规则"}
        open={ruleModalOpen}
        onCancel={closeRuleModal}
        footer={null}
        destroyOnHidden
      >
        <Form form={form} onFinish={handleSaveRule} layout="vertical" size="middle">
          <Form.Item label="规则名称" name="name" rules={[{ required: true, message: "请输入规则名称" }]}>
            <Input placeholder="例如：日活跃度异常下跌" />
          </Form.Item>
          <Form.Item label="监控指标" name="metric_name" rules={[{ required: true, message: "请选择监控指标" }]}>
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="选择语义模型中的指标"
              options={semanticMetrics.map((metric) => ({
                label: metric.display_name || metric.name,
                value: metric.name,
              }))}
            />
          </Form.Item>
          <Form.Item label="维度名称（可选）" name="dimension_name">
            <Select
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder="不分组，或选择分析维度"
              options={semanticDimensions.map((dimension) => ({
                label: dimension.display_name || dimension.name,
                value: dimension.name,
              }))}
            />
          </Form.Item>
          <Form.Item label="比较基准" name="comparison_basis" rules={[{ required: true, message: "请选择比较基准" }]}>
            <Select
              options={[
                { label: "环比上一周期", value: "period_over_period" },
                { label: "同比去年同期", value: "year_over_year" },
                { label: "趋势预测", value: "forecast" },
              ]}
            />
          </Form.Item>
          <div className="monitor-rule-form-grid">
            <Form.Item label="周期（天）" name="period_days" rules={[{ required: true, message: "必填" }]}>
              <InputNumber min={1} max={365} style={{ width: "100%" }} />
            </Form.Item>
            <Form.Item label="阈值比率" name="threshold_ratio" rules={[{ required: true, message: "必填" }]}>
              <InputNumber min={0} max={1} step={0.01} style={{ width: "100%" }} />
            </Form.Item>
          </div>
          <Collapse
            ghost
            size="small"
            items={[
              {
                key: "advanced",
                label: "调度与降噪设置",
                children: (
                  <div className="monitor-rule-form-grid">
                    <Form.Item label="调度间隔（分钟）" name="schedule_minutes">
                      <InputNumber min={1} style={{ width: "100%" }} />
                    </Form.Item>
                    <Form.Item label="去重窗口（分钟）" name="dedup_window_minutes">
                      <InputNumber min={1} style={{ width: "100%" }} />
                    </Form.Item>
                    <Form.Item label="连续触发次数" name="min_consecutive_runs">
                      <InputNumber min={1} style={{ width: "100%" }} />
                    </Form.Item>
                    <Form.Item label="维度 Top N" name="top_n">
                      <InputNumber min={1} max={100} style={{ width: "100%" }} />
                    </Form.Item>
                    <Form.Item label="预测窗口数" name="forecast_window_count">
                      <InputNumber min={2} max={24} style={{ width: "100%" }} />
                    </Form.Item>
                  </div>
                ),
              },
            ]}
          />
          <Button type="primary" htmlType="submit" loading={submitting} block>
            {editingRule ? "保存修改" : "创建规则"}
          </Button>
        </Form>
      </Modal>
      <Drawer
        title={selectedAlert?.title ?? "告警详情"}
        placement="bottom"
        height="72dvh"
        open={detailOpen && !screens.lg}
        onClose={() => setDetailOpen(false)}
      >
        {alertDetail}
      </Drawer>
    </Space>
  );
}
