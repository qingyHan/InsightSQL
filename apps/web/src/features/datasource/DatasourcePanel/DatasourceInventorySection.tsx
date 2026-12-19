import { DatabaseOutlined, DeleteOutlined, EditOutlined, ReloadOutlined } from "@ant-design/icons";
import { Button, Empty, Grid, Popconfirm, Space, Table, Tag, Tooltip, Typography } from "antd";

import type { Datasource } from "../../../types/api";
import type { DatasourceInventorySectionProps } from "./types";
import { DATASOURCE_STATUS_COLORS } from "../../../constants/colors";

const STATUS_LABELS: Record<string, string> = {
  active: "可用",
  failed: "连接失败",
  pending: "同步中",
  inactive: "未启用",
};

function formatSyncTime(value?: string | null) {
  if (!value) {
    return "尚未同步";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function formatDatasourceRole(item: Datasource) {
  return item.options?.data_role === "source" ? "原始输入源" : "问数数据源";
}

function formatConnectionTarget(item: Datasource) {
  return item.db_type === "sqlite" || !item.host || !item.port
    ? item.database_name
    : `${item.host}:${item.port}/${item.database_name}`;
}

export function DatasourceInventorySection({
  datasources,
  canManage,
  syncingDatasourceId,
  archivingDatasourceId,
  onEditDatasource,
  onArchiveDatasource,
  onSyncDatasource,
}: DatasourceInventorySectionProps) {
  const screens = Grid.useBreakpoint();
  const renderStatus = (value: string) => {
    const colorMap: Record<string, string> = {
      active: DATASOURCE_STATUS_COLORS.active,
      failed: DATASOURCE_STATUS_COLORS.error,
      pending: "gold",
    };
    return <Tag color={colorMap[value] || DATASOURCE_STATUS_COLORS.inactive}>{STATUS_LABELS[value] ?? value}</Tag>;
  };

  const columns = [
    {
      title: "名称",
      dataIndex: "name",
      width: 200,
      ellipsis: true,
      render: (value: string) => <Typography.Text strong>{value}</Typography.Text>,
    },
    { title: "类型", dataIndex: "db_type", width: 70, render: (value: string) => value.toUpperCase() },
    {
      title: "用途",
      width: 100,
      render: (_: unknown, item: Datasource) => <Tag>{formatDatasourceRole(item)}</Tag>,
    },
    {
      title: "连接目标",
      width: 220,
      ellipsis: true,
      render: (_: unknown, item: Datasource) => {
        const target = formatConnectionTarget(item);
        return <Tooltip title={target}><Typography.Text>{target}</Typography.Text></Tooltip>;
      },
    },
    { title: "状态", dataIndex: "status", width: 70, render: renderStatus },
    {
      title: "最近同步",
      dataIndex: "last_sync_at",
      width: 155,
      render: (value?: string | null) => formatSyncTime(value),
    },
    ...(canManage
      ? [
          {
            title: "操作",
            width: 205,
            render: (_: unknown, item: Datasource) => (
              <Space size={4} className="datasource-row-actions">
                <Button size="small" type="text" icon={<EditOutlined />} onClick={() => onEditDatasource(item)}>
                  编辑
                </Button>
                <Button
                  size="small"
                  type="text"
                  icon={<ReloadOutlined />}
                  onClick={() => void onSyncDatasource(item.id)}
                  loading={syncingDatasourceId === item.id}
                >
                  同步
                </Button>
                <Popconfirm
                  title={`移除“${item.name}”？`}
                  description="连接会被归档并从清单中移除，历史审计记录仍会保留。"
                  okText="确认移除"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => onArchiveDatasource(item)}
                >
                  <Button
                    size="small"
                    type="text"
                    danger
                    icon={<DeleteOutlined />}
                    loading={archivingDatasourceId === item.id}
                  >
                    移除
                  </Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]
      : []),
  ];

  if (datasources.length === 0) {
    return (
      <section className="datasource-empty">
        <Empty image={<DatabaseOutlined />} description="还没有已连接的数据源" />
        <p>添加只读连接后，系统会同步可查询的表与字段。</p>
      </section>
    );
  }

  if (!screens.md) {
    return (
      <div className="datasource-mobile-list">
        {datasources.map((item) => (
          <article key={item.id}>
            <div className="datasource-mobile-heading">
              <span className="datasource-mobile-icon">
                <DatabaseOutlined />
              </span>
              <div>
                <strong>{item.name}</strong>
                <small>{item.db_type}</small>
              </div>
              {renderStatus(item.status)}
            </div>
            <dl>
              <div>
                <dt>用途</dt>
                <dd>{formatDatasourceRole(item)}</dd>
              </div>
              <div>
                <dt>连接目标</dt>
                <dd>{formatConnectionTarget(item)}</dd>
              </div>
              <div>
                <dt>最近同步</dt>
                <dd>{formatSyncTime(item.last_sync_at)}</dd>
              </div>
            </dl>
            {canManage ? (
              <Space.Compact block className="datasource-mobile-actions">
                <Button icon={<EditOutlined />} onClick={() => onEditDatasource(item)}>编辑</Button>
                <Button
                  icon={<ReloadOutlined />}
                  onClick={() => void onSyncDatasource(item.id)}
                  loading={syncingDatasourceId === item.id}
                >同步</Button>
                <Popconfirm
                  title={`移除“${item.name}”？`}
                  description="连接会被归档，历史审计记录仍会保留。"
                  okText="确认移除"
                  cancelText="取消"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => onArchiveDatasource(item)}
                >
                  <Button danger icon={<DeleteOutlined />} loading={archivingDatasourceId === item.id}>移除</Button>
                </Popconfirm>
              </Space.Compact>
            ) : null}
          </article>
        ))}
      </div>
    );
  }

  return (
    <section className="datasource-inventory">
      <div className="datasource-section-heading">
        <h2>连接清单</h2>
        <span>{datasources.length} 个连接</span>
      </div>
      <Table
        rowKey="id"
        dataSource={datasources}
        pagination={false}
        columns={columns}
        size="middle"
        scroll={{ x: 1000 }}
      />
    </section>
  );
}
