import { LeftOutlined, RightOutlined } from "@ant-design/icons";
import { Tooltip } from "antd";

import { WORKSPACE_GROUPS, type WorkspaceDefinition, type WorkspaceKey } from "../../app/workspaceRegistry";

interface WorkspaceNavigationProps {
  activeKey: string;
  collapsed: boolean;
  workspaces: WorkspaceDefinition[];
  onCollapse: () => void;
  onNavigate: (key: WorkspaceKey) => void;
}

export function WorkspaceNavigation({
  activeKey,
  collapsed,
  workspaces,
  onCollapse,
  onNavigate,
}: WorkspaceNavigationProps) {
  return (
    <aside className={`workspace-nav ${collapsed ? "is-collapsed" : ""}`} aria-label="主工作区导航">
      <div className="workspace-nav-brand">
        <img className="workspace-nav-mark" src="/favicon.svg" alt="" aria-hidden="true" />
        {!collapsed ? (
          <span className="workspace-nav-brand-copy">
            <strong>InsightSQL</strong>
            <small>INTELLIGENCE CONSOLE</small>
          </span>
        ) : null}
      </div>

      <nav className="workspace-nav-groups">
        {WORKSPACE_GROUPS.map((group) => {
          const groupItems = workspaces.filter((workspace) => workspace.group === group);
          if (groupItems.length === 0) return null;
          return (
            <div className="workspace-nav-group" key={group}>
              {!collapsed ? <div className="workspace-nav-group-label">{group}</div> : null}
              {groupItems.map((workspace) => {
                const Icon = workspace.icon;
                const active = workspace.key === activeKey;
                const button = (
                  <button
                    type="button"
                    className={`workspace-nav-item ${active ? "is-active" : ""}`}
                    aria-current={active ? "page" : undefined}
                    aria-label={workspace.label}
                    onClick={() => onNavigate(workspace.key)}
                  >
                    <Icon className="workspace-nav-icon" />
                    {!collapsed ? <span className="workspace-nav-label">{workspace.label}</span> : null}
                  </button>
                );
                return collapsed ? (
                  <Tooltip title={workspace.label} placement="right" key={workspace.key}>
                    {button}
                  </Tooltip>
                ) : (
                  <span key={workspace.key}>{button}</span>
                );
              })}
            </div>
          );
        })}
      </nav>

      <button
        type="button"
        className="workspace-nav-collapse"
        onClick={onCollapse}
        aria-label={collapsed ? "展开导航" : "收起导航"}
      >
        {collapsed ? <RightOutlined /> : <LeftOutlined />}
        {!collapsed ? <span>收起导航</span> : null}
      </button>
    </aside>
  );
}
