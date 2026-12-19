import { AppstoreOutlined, CloseOutlined } from "@ant-design/icons";
import { Drawer } from "antd";
import { useState } from "react";

import type { WorkspaceDefinition, WorkspaceKey } from "../../app/workspaceRegistry";

interface WorkspaceMobileNavProps {
  activeKey: string;
  workspaces: WorkspaceDefinition[];
  onNavigate: (key: WorkspaceKey) => void;
}

export function WorkspaceMobileNav({ activeKey, workspaces, onNavigate }: WorkspaceMobileNavProps) {
  const [open, setOpen] = useState(false);
  const primary = workspaces.filter((workspace) => workspace.mobilePrimary).slice(0, 3);

  const navigate = (key: WorkspaceKey) => {
    setOpen(false);
    onNavigate(key);
  };

  return (
    <>
      <nav className="workspace-mobile-nav" aria-label="移动端工作区导航">
        {primary.map((workspace) => {
          const Icon = workspace.icon;
          const active = workspace.key === activeKey;
          return (
            <button
              type="button"
              key={workspace.key}
              className={active ? "is-active" : ""}
              aria-current={active ? "page" : undefined}
              onClick={() => navigate(workspace.key)}
            >
              <Icon />
              <span>{workspace.shortLabel}</span>
            </button>
          );
        })}
        <button
          type="button"
          className={primary.some((workspace) => workspace.key === activeKey) ? "" : "is-active"}
          aria-expanded={open}
          onClick={() => setOpen(true)}
        >
          <AppstoreOutlined />
          <span>更多</span>
        </button>
      </nav>

      <Drawer
        className="workspace-mobile-drawer"
        placement="bottom"
        height="auto"
        open={open}
        closeIcon={<CloseOutlined />}
        title="全部工作区"
        onClose={() => setOpen(false)}
      >
        <div className="workspace-mobile-grid">
          {workspaces.map((workspace) => {
            const Icon = workspace.icon;
            return (
              <button
                type="button"
                key={workspace.key}
                className={workspace.key === activeKey ? "is-active" : ""}
                onClick={() => navigate(workspace.key)}
              >
                <Icon />
                <span>
                  <strong>{workspace.label}</strong>
                  <small>{workspace.group}</small>
                </span>
              </button>
            );
          })}
        </div>
      </Drawer>
    </>
  );
}
