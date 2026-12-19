import type { WorkspaceDefinition } from "../../app/workspaceRegistry";

interface WorkspaceHeaderProps {
  workspace: WorkspaceDefinition;
}

export function WorkspaceHeader({ workspace }: WorkspaceHeaderProps) {
  return (
    <div className="workspace-context-header">
      <div className="workspace-context-title">
        <span>{workspace.group}</span>
        <h1>{workspace.label}</h1>
        <p>{workspace.description}</p>
      </div>
    </div>
  );
}
