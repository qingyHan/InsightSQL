import type { UserRole } from "../../types/api";

export interface LocalLLMPanelProps {
  actorRole: UserRole;
  onRuntimeChanged?: () => Promise<void>;
}
