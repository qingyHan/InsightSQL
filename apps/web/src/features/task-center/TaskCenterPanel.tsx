import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Grid,
  List,
  Segmented,
  Select,
  Space,
  Tag,
  Table,
  Tooltip,
  Typography,
} from "antd";
import { ExclamationCircleFilled, EyeOutlined, ReloadOutlined } from "@ant-design/icons";
import { useCallback, useEffect, useState } from "react";

import { getTaskCenterSummary, listBackgroundTasks } from "../../services/api";
import { formatErrorMessage, showError, showSuccess } from "../../utils/errorHandler";
import type {
  BackgroundTask,
  TaskCenterSummary,
  UserRole,
} from "../../types/api";
import { readNumber, readString, isRecord } from "../../utils/recordHelpers";
import { PanelState } from "../../components/PanelState";
import { canViewWorkspaceTarget, navigateToWorkspaceTarget } from "../../utils/workspaceNavigation";

interface TaskCenterPanelProps {
  actorRole: UserRole;
  onNavigate?: (tabKey: string) => void;
}

function taskStatusColor(status: string) {
  if (status === "failed") {
    return "red";
  }
  if (status === "running") {
    return "blue";
  }
  if (status === "pending") {
    return "orange";
  }
  return "green";
}

const TASK_STATUS_LABELS: Record<string, string> = {
  pending: "排队中",
  running: "执行中",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

const TASK_TYPE_LABELS: Record<string, string> = {
  query_execution: "查询执行",
  monitor_rule_run: "巡检任务",
  datasource_schema_sync: "元数据同步",
};

const TASK_ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  analyst: "分析师",
  auditor: "审计员",
  business_user: "业务用户",
};

const TASK_ENTITY_LABELS: Record<string, string> = {
  query_session: "查询会话",
  monitor_rule: "巡检规则",
  datasource: "数据源",
};

function formatTaskTime(value: string | null | undefined) {
  if (!value) {
    return "-";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatShortId(value: string) {
  return value.length > 12 ? `#${value.slice(0, 8)}` : value;
}

export function TaskCenterPanel({ actorRole, onNavigate }: TaskCenterPanelProps) {
  const [summary, setSummary] = useState<TaskCenterSummary | null>(null);
  const [tasks, setTasks] = useState<BackgroundTask[]>([]);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"all" | "pending" | "running" | "succeeded" | "failed">("all");
  const [selectedTask, setSelectedTask] = useState<BackgroundTask | null>(null);
  const screens = Grid.useBreakpoint();

  const loadTaskCenterData = useCallback(
    async (options?: { announce?: boolean; allowStateUpdate?: () => boolean }) => {
      const announce = options?.announce ?? false;
      const allowStateUpdate = options?.allowStateUpdate ?? (() => true);

      setLoading(true);
      try {
        const [nextSummary, nextTasks] = await Promise.all([
          getTaskCenterSummary(),
          listBackgroundTasks({ status: statusFilter === "all" ? undefined : statusFilter, limit: 50 }),
        ]);
        if (!allowStateUpdate()) {
          return;
        }
        setSummary(nextSummary);
        setTasks(nextTasks);
        setLoadError(null);
        if (announce) {
          showSuccess("任务中心已刷新");
        }
      } catch (error) {
        if (allowStateUpdate()) {
          setLoadError(formatErrorMessage(error));
          showError(error, "任务中心加载失败");
        }
      } finally {
        if (allowStateUpdate()) {
          setLoading(false);
        }
      }
    },
    [statusFilter],
  );

  useEffect(() => {
    let cancelled = false;

    void (async () => {
      await loadTaskCenterData({ allowStateUpdate: () => !cancelled });
    })();

    return () => {
      cancelled = true;
    };
  }, [loadTaskCenterData]);

  async function handleRefresh() {
    setRefreshing(true);
    try {
      await loadTaskCenterData({ announce: true });
    } finally {
      setRefreshing(false);
    }
  }

  function navigateTo(target: string) {
    if (!canViewWorkspaceTarget(target, actorRole)) {
      navigateToWorkspaceTarget(onNavigate, "workbench");
      return;
    }
    navigateToWorkspaceTarget(onNavigate, target);
  }

  if (!summary && loading) {
    return (
      <PanelState
        compact
        loading
        eyebrow="任务中心"
        title="任务中心加载中"
        description="正在汇总后台查询执行、巡检执行和任务队列状态。"
        tone="info"
      />
    );
  }

  if (!summary) {
    return (
      <PanelState
        compact
        eyebrow="任务中心"
        title={loadError ? "任务中心暂不可用" : "暂无后台任务摘要"}
        description={loadError ?? "当前还没有可展示的任务中心数据。"}
        tone="warning"
        action={
          <Button type="primary" onClick={() => void loadTaskCenterData()} loading={loading}>
            重新加载
          </Button>
        }
      />
    );
  }

  const overview = summary.overview ?? {};
  const blockers = Array.isArray(summary.blockers) ? summary.blockers.filter(isRecord) : [];
  const nextActions = Array.isArray(summary.next_actions) ? summary.next_actions.filter(isRecord) : [];
  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }} className="task-workspace">
      {loadError ? (
        <Alert showIcon type="error" message="任务数据刷新失败" description={`${loadError} 当前仍显示最近一次成功加载的数据。`} />
      ) : null}
      <Card
        title="运行概览"
        className="task-summary-panel"
        extra={
          <Tooltip title="刷新任务队列">
            <Button
              aria-label="刷新任务队列"
              icon={<ReloadOutlined />}
              onClick={() => void handleRefresh()}
              loading={refreshing}
            />
          </Tooltip>
        }
      >
        <div className="task-status-strip">
          <div>
            <span>排队中</span>
            <strong>{String(readNumber(overview.pending_count))}</strong>
          </div>
          <div>
            <span>执行中</span>
            <strong>{String(readNumber(overview.running_count))}</strong>
          </div>
          <div>
            <span>已完成</span>
            <strong>{String(readNumber(overview.succeeded_count))}</strong>
          </div>
          <div className={readNumber(overview.failed_count) > 0 ? "is-error" : ""}>
            <span>失败</span>
            <strong>{String(readNumber(overview.failed_count))}</strong>
          </div>
        </div>
      </Card>

      <Card title="任务队列" className="task-queue-panel" extra={`${tasks.length} 条`}>
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          {screens.md ? (
            <Segmented
              block
              value={statusFilter}
              onChange={(value) => setStatusFilter(value as typeof statusFilter)}
              options={[
                { label: "全部", value: "all" },
                { label: "排队", value: "pending" },
                { label: "执行中", value: "running" },
                { label: "完成", value: "succeeded" },
                { label: "失败", value: "failed" },
              ]}
            />
          ) : (
            <Select
              aria-label="筛选任务状态"
              value={statusFilter}
              onChange={(value) => setStatusFilter(value)}
              options={[
                { label: "全部任务", value: "all" },
                { label: "排队中", value: "pending" },
                { label: "执行中", value: "running" },
                { label: "已完成", value: "succeeded" },
                { label: "失败", value: "failed" },
              ]}
              style={{ width: "100%" }}
            />
          )}
          {screens.md ? (
            <Table
              className="task-queue-table"
              rowKey="id"
              dataSource={tasks}
              pagination={false}
              tableLayout="fixed"
              scroll={{ x: 760 }}
              locale={{ emptyText: "当前没有后台任务" }}
              onRow={(task) => ({ onClick: () => setSelectedTask(task) })}
              columns={[
                {
                  title: "任务",
                  dataIndex: "task_type",
                  width: 120,
                  render: (value: string) => TASK_TYPE_LABELS[value] ?? value,
                },
                {
                  title: "业务对象",
                  width: 200,
                  ellipsis: true,
                  render: (_, task) => (
                    <Space direction="vertical" size={0} className="task-entity-cell">
                      <Typography.Text>{TASK_ENTITY_LABELS[task.entity_type] ?? task.entity_type}</Typography.Text>
                      <Typography.Text type="secondary" title={task.entity_id}>
                        {formatShortId(task.entity_id)}
                      </Typography.Text>
                    </Space>
                  ),
                },
                {
                  title: "状态",
                  dataIndex: "status",
                  width: 90,
                  render: (value: string) => (
                    <Tag color={taskStatusColor(value)}>{TASK_STATUS_LABELS[value] ?? value}</Tag>
                  ),
                },
                {
                  title: "提交人",
                  width: 140,
                  ellipsis: true,
                  render: (_, task) => (
                    <Space direction="vertical" size={0}>
                      <Typography.Text ellipsis={{ tooltip: task.submitted_by_user_id }}>
                        {task.submitted_by_user_id}
                      </Typography.Text>
                      <Typography.Text type="secondary">
                        {TASK_ROLE_LABELS[task.submitted_by_role] ?? task.submitted_by_role}
                      </Typography.Text>
                    </Space>
                  ),
                },
                {
                  title: "创建时间",
                  dataIndex: "created_at",
                  width: 150,
                  render: (value: string) => formatTaskTime(value),
                },
                {
                  title: "",
                  width: 48,
                  render: (_, task) => (
                    <Button
                      type="text"
                      size="small"
                      icon={<EyeOutlined />}
                      aria-label={`查看${TASK_TYPE_LABELS[task.task_type] ?? "任务"}详情`}
                      title="查看任务详情"
                      onClick={(event) => {
                        event.stopPropagation();
                        setSelectedTask(task);
                      }}
                    />
                  ),
                },
              ]}
            />
          ) : (
            <List
              dataSource={tasks}
              renderItem={(task) => (
                <List.Item className="task-list-item" onClick={() => setSelectedTask(task)}>
                  <List.Item.Meta
                    title={
                      <Space wrap>
                        <Typography.Text strong>{TASK_TYPE_LABELS[task.task_type] ?? task.task_type}</Typography.Text>
                        <Tag color={taskStatusColor(task.status)}>{TASK_STATUS_LABELS[task.status] ?? task.status}</Tag>
                      </Space>
                    }
                    description={`${TASK_ENTITY_LABELS[task.entity_type] ?? task.entity_type} · ${formatTaskTime(task.created_at)}`}
                  />
                </List.Item>
              )}
              locale={{ emptyText: "当前没有后台任务" }}
            />
          )}
        </Space>
      </Card>

      {blockers.length > 0 ? (
        <Card title="需要处理" className="task-attention-panel">
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          {blockers.map((item, index) => {
            const isHigh = readString(item.level) === "high";
            return (
              <div key={`${String(item.key ?? "blocker")}-${index}`} className="task-attention-row">
                <ExclamationCircleFilled className={isHigh ? "is-high" : ""} />
                <div>
                  <Typography.Text strong>{readString(item.title, "任务阻塞")}</Typography.Text>
                  <Typography.Text type="secondary">{readString(item.description, "")}</Typography.Text>
                </div>
              </div>
            );
          })}
          {nextActions.length > 0 ? (
            <Button type="primary" onClick={() => navigateTo(readString(nextActions[0]?.target, "workbench"))}>
              {readString(nextActions[0]?.label, "前往处理")}
            </Button>
          ) : null}
        </Space>
        </Card>
      ) : null}
      <Drawer
        title="任务详情"
        placement={screens.md ? "right" : "bottom"}
        width={screens.md ? 520 : undefined}
        height={screens.md ? undefined : "72dvh"}
        open={Boolean(selectedTask)}
        onClose={() => setSelectedTask(null)}
      >
        {selectedTask ? (
          <div className="task-detail-drawer">
            <div className="task-detail-heading">
              <span>{TASK_TYPE_LABELS[selectedTask.task_type] ?? selectedTask.task_type}</span>
              <strong>{formatShortId(selectedTask.id)}</strong>
              <Tag color={taskStatusColor(selectedTask.status)}>
                {TASK_STATUS_LABELS[selectedTask.status] ?? selectedTask.status}
              </Tag>
            </div>
            <Descriptions bordered size="small" column={1}>
              <Descriptions.Item label="业务对象">
                {TASK_ENTITY_LABELS[selectedTask.entity_type] ?? selectedTask.entity_type} · {selectedTask.entity_id}
              </Descriptions.Item>
              <Descriptions.Item label="提交人">
                {selectedTask.submitted_by_user_id} · {TASK_ROLE_LABELS[selectedTask.submitted_by_role] ?? selectedTask.submitted_by_role}
              </Descriptions.Item>
              <Descriptions.Item label="创建时间">{formatTaskTime(selectedTask.created_at)}</Descriptions.Item>
              <Descriptions.Item label="错误信息">{selectedTask.error_message || "无错误"}</Descriptions.Item>
            </Descriptions>
          </div>
        ) : null}
      </Drawer>
    </Space>
  );
}
