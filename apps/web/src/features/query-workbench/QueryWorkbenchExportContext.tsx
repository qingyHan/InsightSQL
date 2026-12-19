import { createContext, useContext } from "react";

export interface QueryWorkbenchExportContextValue {
  handleExportReport: () => Promise<void>;
  handleExportPdfReport: () => Promise<void>;
  handleExportBriefingMarkdown: () => Promise<void>;
  handleExportHandoffMarkdown: () => Promise<void>;
  handleExportArchiveZip: () => Promise<void>;
  handleExportShareMarkdown: () => Promise<void>;
  handleExportEvidencePack: () => Promise<void>;
  copyText: (text: string, label: string) => Promise<void>;
}

export const QueryWorkbenchExportContext =
  createContext<QueryWorkbenchExportContextValue | null>(null);

export function useQueryWorkbenchExport(): QueryWorkbenchExportContextValue {
  const ctx = useContext(QueryWorkbenchExportContext);
  if (!ctx) {
    throw new Error(
      "useQueryWorkbenchExport must be used within QueryWorkbenchExportContext.Provider",
    );
  }
  return ctx;
}
