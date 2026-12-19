import type { FormInstance } from "antd";
import type { Datasource, DatasourceType, UserRole } from "../../../types/api";

export interface DatasourcePanelProps {
  actorRole: UserRole;
  datasources: Datasource[];
  onChanged: () => Promise<void>;
  onNavigate?: (tabKey: string) => void;
}

export interface DatasourceCreateSectionProps {
  mode: "create" | "edit";
  datasourceType?: DatasourceType;
  canManage: boolean;
  submitting: boolean;
  dbType: "mysql" | "postgresql";
  defaultPort: number;
  form: FormInstance;
  onDbTypeChange: (value: "mysql" | "postgresql") => void;
  onSubmit: (values: Record<string, unknown>) => Promise<void>;
  onResetForm: () => void;
}

export interface DatasourceInventorySectionProps {
  datasources: Datasource[];
  canManage: boolean;
  syncingDatasourceId?: string;
  archivingDatasourceId?: string;
  onEditDatasource: (datasource: Datasource) => void;
  onArchiveDatasource: (datasource: Datasource) => Promise<void>;
  onSyncDatasource: (datasourceId: string) => Promise<void>;
}
