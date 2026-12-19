import { DownOutlined, DownloadOutlined } from "@ant-design/icons";
import { Button, Dropdown, Space } from "antd";
import type { MenuProps } from "antd";

export interface WorkspaceExportAction {
  danger?: boolean;
  disabled?: boolean;
  key: string;
  label: string;
  loading?: boolean;
  onClick: () => void;
  type?: "dashed" | "default" | "link" | "primary" | "text";
}

interface WorkspaceExportActionsProps {
  actions: WorkspaceExportAction[];
  size?: "large" | "middle" | "small";
}

export function WorkspaceExportActions({ actions, size = "middle" }: WorkspaceExportActionsProps) {
  if (actions.length === 0) {
    return null;
  }

  const primaryAction = actions.find((action) => action.type === "primary") ?? actions[0];
  const secondaryActions = actions.filter((action) => action.key !== primaryAction.key);
  const menuItems: MenuProps["items"] = secondaryActions.map((action) => ({
    key: action.key,
    label: action.label,
    danger: action.danger,
    disabled: action.disabled || action.loading,
    onClick: action.onClick,
  }));

  return (
    <Space.Compact>
      <Button
        danger={primaryAction.danger}
        disabled={primaryAction.disabled}
        icon={<DownloadOutlined />}
        loading={primaryAction.loading}
        onClick={primaryAction.onClick}
        size={size}
        type={primaryAction.type ?? "primary"}
      >
        {primaryAction.label}
      </Button>
      {secondaryActions.length ? (
        <Dropdown menu={{ items: menuItems }} placement="bottomRight" trigger={["click"]}>
          <Button icon={<DownOutlined />} size={size} aria-label="更多导出格式" />
        </Dropdown>
      ) : null}
    </Space.Compact>
  );
}
