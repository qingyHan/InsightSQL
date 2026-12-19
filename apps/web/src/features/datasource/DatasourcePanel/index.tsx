import { DatabaseOutlined, PlusOutlined } from "@ant-design/icons";
import { Button, Drawer, Form } from "antd";
import { useMemo, useState } from "react";

import { usePersistentState } from "../../../hooks/usePersistentState";
import {
  archiveDatasource,
  createDatasource,
  createDatasourceSchemaSyncRun,
  updateDatasource,
} from "../../../services/api";
import type { Datasource, DatasourceUpdate } from "../../../types/api";
import { showError, showSuccess } from "../../../utils/errorHandler";
import { DatasourceCreateSection } from "./DatasourceCreateSection";
import { DatasourceInventorySection } from "./DatasourceInventorySection";
import type { DatasourcePanelProps } from "./types";

/**
 * Main DatasourcePanel coordinator component
 * Orchestrates state and delegates rendering to section components
 *
 * Structure: 603 lines -> ~120 lines (index) + 3 sections (~120-150 each)
 */
export function DatasourcePanel({ actorRole, datasources, onChanged }: DatasourcePanelProps) {
  // State management
  const [submitting, setSubmitting] = useState(false);
  const [syncingDatasourceId, setSyncingDatasourceId] = useState<string>();
  const [archivingDatasourceId, setArchivingDatasourceId] = useState<string>();
  const [dbType, setDbType] = usePersistentState<"mysql" | "postgresql">("insightsql-datasource-dbtype", "mysql");
  const [form] = Form.useForm();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editingDatasource, setEditingDatasource] = useState<Datasource | null>(null);

  // Permission checks
  const canManage = actorRole === "admin";

  // Derived data
  const defaultPort = useMemo(() => (dbType === "mysql" ? 3306 : 5432), [dbType]);

  // Event handlers
  async function handleSubmit(values: Record<string, unknown>) {
    setSubmitting(true);
    try {
      const dataRole = values.data_role === "source" ? "source" : "analytics";
      if (editingDatasource) {
        const target = await updateDatasource(editingDatasource.id, {
            name: String(values.name ?? ""),
            database_name: String(values.database_name ?? ""),
            host: values.host ? String(values.host) : null,
            port: typeof values.port === "number" ? values.port : null,
            username: values.username ? String(values.username) : null,
            ...(values.password ? { password: String(values.password) } : {}),
            options: { ...editingDatasource.options, data_role: dataRole },
          } satisfies DatasourceUpdate);
        await createDatasourceSchemaSyncRun(target.id);
      } else {
        // The create endpoint already validates the connection and persists the first schema snapshot.
        const { data_role: _dataRole, ...connectionValues } = values;
        await createDatasource({ ...connectionValues, options: { data_role: dataRole } });
      }
      showSuccess(editingDatasource ? "数据源修改并同步成功" : "数据源创建并同步成功");
      setDrawerOpen(false);
      setEditingDatasource(null);
      form.resetFields();
      form.setFieldsValue({ db_type: dbType, port: defaultPort });
      await onChanged();
    } catch (error) {
      showError(error, editingDatasource ? "修改失败" : "创建失败");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleArchiveDatasource(datasource: Datasource) {
    setArchivingDatasourceId(datasource.id);
    try {
      await archiveDatasource(datasource.id);
      await onChanged();
      showSuccess(`已移除数据源“${datasource.name}”`);
    } catch (error) {
      showError(error, "移除失败");
    } finally {
      setArchivingDatasourceId(undefined);
    }
  }

  function openCreateDrawer() {
    setEditingDatasource(null);
    form.resetFields();
    form.setFieldsValue({ db_type: dbType, port: defaultPort, host: "127.0.0.1", data_role: "analytics" });
    setDrawerOpen(true);
  }

  function openEditDrawer(datasource: Datasource) {
    setEditingDatasource(datasource);
    form.resetFields();
    form.setFieldsValue({
      name: datasource.name,
      database_name: datasource.database_name,
      host: datasource.host ?? undefined,
      port: datasource.port ?? undefined,
      username: datasource.username ?? undefined,
      password: undefined,
      data_role: datasource.options?.data_role === "source" ? "source" : "analytics",
    });
    setDrawerOpen(true);
  }

  async function handleSyncDatasource(datasourceId: string) {
    setSyncingDatasourceId(datasourceId);
    try {
      await createDatasourceSchemaSyncRun(datasourceId);
      await onChanged();
      showSuccess("数据源同步完成");
    } catch (error) {
      showError(error, "同步失败");
    } finally {
      setSyncingDatasourceId(undefined);
    }
  }

  function handleResetForm() {
    form.resetFields();
    if (editingDatasource) {
      form.setFieldsValue({
        name: editingDatasource.name,
        database_name: editingDatasource.database_name,
        host: editingDatasource.host ?? undefined,
        port: editingDatasource.port ?? undefined,
        username: editingDatasource.username ?? undefined,
        data_role: editingDatasource.options?.data_role === "source" ? "source" : "analytics",
      });
      return;
    }
    form.setFieldsValue({ db_type: dbType, port: defaultPort, host: "127.0.0.1", data_role: "analytics" });
  }

  function closeDrawer() {
    setDrawerOpen(false);
    setEditingDatasource(null);
  }

  return (
    <div className="datasource-workspace">
      <section className="datasource-command-bar">
        <div>
          <span>
            <DatabaseOutlined /> 连接资产
          </span>
          <strong>{datasources.length} 个数据源</strong>
          <p>问数数据源受语义权限约束；原始输入源仅用于数据准备，所有连接均保留审计记录。</p>
        </div>
        {canManage ? (
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreateDrawer}>
            添加数据源
          </Button>
        ) : null}
      </section>

      <DatasourceInventorySection
        datasources={datasources}
        canManage={canManage}
        syncingDatasourceId={syncingDatasourceId}
        archivingDatasourceId={archivingDatasourceId}
        onEditDatasource={openEditDrawer}
        onArchiveDatasource={handleArchiveDatasource}
        onSyncDatasource={handleSyncDatasource}
      />

      <Drawer
        title={editingDatasource ? "编辑数据源" : "添加数据源"}
        width={560}
        open={drawerOpen}
        onClose={closeDrawer}
        destroyOnClose={false}
      >
        <DatasourceCreateSection
          mode={editingDatasource ? "edit" : "create"}
          datasourceType={editingDatasource?.db_type}
          canManage={canManage}
          submitting={submitting}
          dbType={dbType}
          defaultPort={defaultPort}
          form={form}
          onDbTypeChange={setDbType}
          onSubmit={handleSubmit}
          onResetForm={handleResetForm}
        />
      </Drawer>
    </div>
  );
}
