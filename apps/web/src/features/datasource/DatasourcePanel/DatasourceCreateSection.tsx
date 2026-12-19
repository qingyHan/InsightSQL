import { Alert, Button, Form, Input, InputNumber, Select, Space } from "antd";

import type { DatasourceCreateSectionProps } from "./types";

export function DatasourceCreateSection({
  mode,
  datasourceType,
  canManage,
  submitting,
  dbType,
  defaultPort,
  form,
  onDbTypeChange,
  onSubmit,
  onResetForm,
}: DatasourceCreateSectionProps) {
  const isEditing = mode === "edit";
  const requiresNetworkConnection = !isEditing || datasourceType !== "sqlite";

  return (
    <section className="datasource-create-section">
      <div className="datasource-create-intro">
        <div>
          <strong>{isEditing ? "修改连接" : "连接信息"}</strong>
          <p>
            {isEditing
              ? "修改后会立即验证连接并重新同步元数据；密码留空时保留原凭据。"
              : "建议使用专用只读账号。保存后系统会立即验证连接并同步元数据。"}
          </p>
        </div>
      </div>
      {!canManage ? (
        <Alert
          type="info"
          showIcon
          message="当前角色为只读数据源视图"
          description="只有管理员可以新增或同步企业数据源。"
        />
      ) : (
        <Form
          layout="vertical"
          form={form}
          onFinish={onSubmit}
          initialValues={{ db_type: dbType, port: defaultPort, host: "127.0.0.1", data_role: "analytics" }}
          aria-label="数据源配置表单"
        >
          <div className="datasource-form-grid">
            <Form.Item label="名称" name="name" rules={[{ required: true }]}>
              <Input placeholder="零售经营库" />
            </Form.Item>
            {isEditing ? (
              <Form.Item label="类型">
                <Input value={datasourceType?.toUpperCase()} disabled />
              </Form.Item>
            ) : (
              <Form.Item label="类型" name="db_type" rules={[{ required: true }]}>
                <Select
                  onChange={(value: "mysql" | "postgresql") => {
                    onDbTypeChange(value);
                    form.setFieldValue("port", value === "mysql" ? 3306 : 5432);
                  }}
                  options={[
                    { label: "MySQL", value: "mysql" },
                    { label: "PostgreSQL", value: "postgresql" },
                  ]}
                />
              </Form.Item>
            )}
            <Form.Item label="数据库名" name="database_name" rules={[{ required: true }]}>
              <Input placeholder={dbType === "mysql" ? "retail_demo" : "erp_analytics"} />
            </Form.Item>
            <Form.Item label="数据用途" name="data_role" rules={[{ required: true }]}>
              <Select
                options={[
                  { label: "问数数据源", value: "analytics" },
                  { label: "原始输入源", value: "source" },
                ]}
              />
            </Form.Item>
            <Form.Item label="主机" name="host" rules={[{ required: requiresNetworkConnection }]}>
              <Input placeholder="127.0.0.1" />
            </Form.Item>
            <Form.Item label="端口" name="port" rules={[{ required: requiresNetworkConnection }]}>
              <InputNumber placeholder={String(defaultPort)} style={{ width: "100%" }} />
            </Form.Item>
            <Form.Item label="账号" name="username" rules={[{ required: requiresNetworkConnection }]}>
              <Input placeholder="readonly_user" />
            </Form.Item>
            <Form.Item label="密码" name="password" rules={[{ required: !isEditing }]}>
              <Input.Password placeholder={isEditing ? "留空则保留当前密码" : "只读密码"} />
            </Form.Item>
            <Form.Item label=" " className="datasource-form-actions">
              <Space wrap role="group" aria-label="表单操作">
                <Button type="primary" htmlType="submit" loading={submitting} aria-label="保存数据源并同步元数据">
                  {isEditing ? "保存修改并同步" : "保存并同步"}
                </Button>
                <Button onClick={onResetForm} aria-label="重置表单">
                  重置
                </Button>
              </Space>
            </Form.Item>
          </div>
        </Form>
      )}
    </section>
  );
}
