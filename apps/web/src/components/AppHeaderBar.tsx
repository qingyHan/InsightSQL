import { BulbOutlined, DatabaseOutlined, DownOutlined, MoonOutlined, RightOutlined } from "@ant-design/icons";
import { Dropdown, Layout, Select, Tooltip, type MenuProps } from "antd";
import { useEffect, useState } from "react";

import type { AuthMode, UserRole } from "../types/api";

const { Header } = Layout;

export type ThemeMode = "light" | "dark";

export interface AppHeaderStatusShortcut {
  key: string;
  label: string;
  value: string;
  actionLabel?: string;
  accent?: "neutral" | "active" | "info" | "warning";
  disabled?: boolean;
  onSelect: () => void;
}

interface AppHeaderBarProps {
  actorId: string;
  actorRole: UserRole;
  actorAuthenticated: boolean;
  actorEditable: boolean;
  actorMode: AuthMode;
  isCompact: boolean;
  themeMode: ThemeMode;
  statusShortcuts: AppHeaderStatusShortcut[];
  workspaceLabel?: string;
  onActorIdChange: (actorId: string) => void;
  onActorRoleChange: (role: UserRole) => void;
  onThemeModeChange: (mode: ThemeMode) => void;
}

const ROLE_LABELS: Record<UserRole, string> = {
  admin: "管理员",
  analyst: "分析师",
  auditor: "审计员",
  business_user: "业务用户",
};

const PRIMARY_SHORTCUT_ORDER = ["tasks", "alerts", "runtime", "datasources", "sessions"];

export function getActorModeLabel(actorAuthenticated: boolean, actorMode: AuthMode): string {
  if (!actorAuthenticated) return "当前身份尚未通过验证";
  switch (actorMode) {
    case "trusted_proxy_headers":
      return "受信代理注入身份头";
    case "trusted_headers":
      return "客户端直传身份头";
    case "default_actor_fallback":
      return "默认演示回退";
    case "demo_session":
    case "unauthenticated":
    default:
      return "服务端签名会话";
  }
}

export function AppHeaderBar({
  actorId,
  actorRole,
  actorAuthenticated,
  actorEditable,
  actorMode,
  isCompact,
  themeMode,
  statusShortcuts,
  workspaceLabel,
  onActorIdChange,
  onActorRoleChange,
  onThemeModeChange,
}: AppHeaderBarProps) {
  const [draftActorId, setDraftActorId] = useState(actorId);
  const prioritized = PRIMARY_SHORTCUT_ORDER.map((key) =>
    statusShortcuts.find((shortcut) => shortcut.key === key),
  ).filter((shortcut): shortcut is AppHeaderStatusShortcut => Boolean(shortcut));
  const visibleShortcuts = isCompact ? [] : prioritized.slice(0, 2);
  const hiddenShortcuts = statusShortcuts.filter(
    (shortcut) => !visibleShortcuts.some((visible) => visible.key === shortcut.key),
  );

  useEffect(() => setDraftActorId(actorId), [actorId]);

  const actorMenuItems: MenuProps["items"] = actorEditable
    ? [
        {
          key: "user",
          label: (
            <div className="app-actor-menu-section">
              <label className="app-actor-menu-label" htmlFor="demo-actor-id">
                演示用户
              </label>
              <input
                id="demo-actor-id"
                className="app-actor-input"
                value={draftActorId}
                onChange={(event) => setDraftActorId(event.target.value)}
                onBlur={() => onActorIdChange(draftActorId.trim() || "demo-admin")}
                onKeyDown={(event) => {
                  if (event.key === "Enter") onActorIdChange(draftActorId.trim() || "demo-admin");
                }}
              />
            </div>
          ),
        },
        { type: "divider" },
        {
          key: "role",
          label: (
            <div className="app-actor-menu-section">
              <span className="app-actor-menu-label">演示角色</span>
              <Select<UserRole>
                value={actorRole}
                style={{ width: "100%" }}
                onChange={onActorRoleChange}
                options={Object.entries(ROLE_LABELS).map(([value, label]) => ({ value, label }))}
              />
            </div>
          ),
        },
      ]
    : [
        {
          key: "auth-mode",
          label: (
            <div className="app-actor-menu-section">
              <span className="app-actor-menu-label">身份来源</span>
              <span className="app-actor-menu-description">{getActorModeLabel(actorAuthenticated, actorMode)}</span>
            </div>
          ),
        },
      ];

  const actorDisplayId = actorAuthenticated ? actorId || "demo-admin" : "未认证";
  const actorDisplayRole = actorAuthenticated ? (ROLE_LABELS[actorRole] ?? actorRole) : "等待身份";

  return (
    <Header className="app-header" role="banner" aria-label="InsightSQL 顶部应用栏">
      <div className="app-mobile-brand">
        <DatabaseOutlined aria-hidden="true" />
        <strong>InsightSQL</strong>
      </div>

      {workspaceLabel ? (
        <div className="app-context-crumb" aria-label={`当前位置：${workspaceLabel}`}>
          <span>InsightSQL</span>
          <RightOutlined aria-hidden="true" />
          <strong>{workspaceLabel}</strong>
        </div>
      ) : null}

      <div className="app-header-spacer" />
      <div className="app-toolbar" role="toolbar" aria-label="工作台快捷操作">
        <div className="app-status-strip" role="group" aria-label="关键状态指标">
          {visibleShortcuts.map((item) => (
            <button
              type="button"
              key={item.key}
              className={`app-status-indicator is-${item.accent ?? "neutral"}`}
              onClick={item.onSelect}
              disabled={item.disabled}
              aria-label={`${item.label}：${item.value}`}
            >
              <span>{item.label}</span>
              <strong>{item.value}</strong>
            </button>
          ))}
          {hiddenShortcuts.length > 0 ? (
            <Dropdown
              menu={{
                items: hiddenShortcuts.map((item) => ({
                  key: item.key,
                  label: `${item.label}：${item.value}`,
                  disabled: item.disabled,
                  onClick: item.onSelect,
                })),
              }}
              placement="bottomRight"
            >
              <button type="button" className="app-status-more" aria-label="查看系统状态">
                系统状态 <DownOutlined />
              </button>
            </Dropdown>
          ) : null}
        </div>

        <Tooltip title={themeMode === "dark" ? "切换到浅色主题" : "切换到深色主题"}>
          <button
            type="button"
            className="app-header-icon-button"
            onClick={() => onThemeModeChange(themeMode === "dark" ? "light" : "dark")}
            aria-label={themeMode === "dark" ? "切换到浅色主题" : "切换到深色主题"}
          >
            {themeMode === "dark" ? <BulbOutlined /> : <MoonOutlined />}
          </button>
        </Tooltip>

        <Dropdown menu={{ items: actorMenuItems }} trigger={["click"]} placement="bottomRight">
          <button
            type="button"
            className="app-actor-badge"
            aria-label={`当前身份：${actorDisplayId}，角色：${actorDisplayRole}`}
          >
            <span className="app-actor-avatar" aria-hidden="true">
              {actorDisplayId.charAt(0).toUpperCase()}
            </span>
            {!isCompact ? (
              <span className="app-actor-info">
                <strong>{actorDisplayId}</strong>
                <small>{actorDisplayRole}</small>
              </span>
            ) : null}
            <DownOutlined className="app-actor-chevron" />
          </button>
        </Dropdown>
      </div>
    </Header>
  );
}
