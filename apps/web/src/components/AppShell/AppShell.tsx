import type { ReactNode } from "react";

import type { WorkspaceDefinition, WorkspaceKey } from "../../app/workspaceRegistry";
import { WorkspaceMobileNav } from "./WorkspaceMobileNav";
import { WorkspaceNavigation } from "./WorkspaceNavigation";

interface AppShellProps {
  activeKey: string;
  collapsed: boolean;
  workspaces: WorkspaceDefinition[];
  header: ReactNode;
  children: ReactNode;
  onCollapse: () => void;
  onNavigate: (key: WorkspaceKey) => void;
}

export function AppShell({
  activeKey,
  collapsed,
  workspaces,
  header,
  children,
  onCollapse,
  onNavigate,
}: AppShellProps) {
  return (
    <div className={`app-frame ${collapsed ? "is-nav-collapsed" : ""}`}>
      <WorkspaceNavigation
        activeKey={activeKey}
        collapsed={collapsed}
        workspaces={workspaces}
        onCollapse={onCollapse}
        onNavigate={onNavigate}
      />
      <div className="app-frame-main">
        {header}
        <main className="app-frame-content">{children}</main>
      </div>
      <WorkspaceMobileNav activeKey={activeKey} workspaces={workspaces} onNavigate={onNavigate} />
    </div>
  );
}
