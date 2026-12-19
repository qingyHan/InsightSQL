import type { WorkspaceExportAction } from "../components/WorkspaceExportActions";
import { downloadBlobAsset } from "./downloads";

export interface ExportActionSpec {
  key: string;
  label: string;
  download: () => Promise<Blob>;
  filename: string;
  successLabel: string;
  primary?: boolean;
}

export function createExportActions(specs: ExportActionSpec[]): WorkspaceExportAction[] {
  return specs.map(({ key, label, download, filename, successLabel, primary }) => ({
    key,
    label,
    onClick: () =>
      void downloadBlobAsset(download, {
        filename,
        successMessage: `${successLabel}已导出`,
        failureMessage: `${successLabel}导出失败`,
      }),
    ...(primary ? { type: "primary" as const } : {}),
  }));
}
