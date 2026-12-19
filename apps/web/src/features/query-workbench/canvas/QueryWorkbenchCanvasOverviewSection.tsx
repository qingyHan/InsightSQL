import { Button, Dropdown, Space } from "antd";
import { CopyOutlined, DownloadOutlined, MessageOutlined, EyeOutlined } from "@ant-design/icons";
import type { MenuProps } from "antd";

import type { QuerySession } from "../../../types/api";
import type { CardSize, WorkspaceView } from "../shared";
import { useQueryWorkbenchExport } from "../QueryWorkbenchExportContext";

interface QueryWorkbenchCanvasOverviewSectionProps {
  cardSize: CardSize;
  activeSession: QuerySession;
  canRunQueries: boolean;
  submitting: boolean;
  hasSqlDraft: boolean;
  currentSqlText: string;
  currentInsightText: string;
  onFollowUp: () => void;
  onWorkspaceViewChange: (value: WorkspaceView) => void;
}

export function QueryWorkbenchCanvasOverviewSection({
  cardSize: _cardSize,
  activeSession,
  canRunQueries,
  submitting,
  hasSqlDraft,
  currentSqlText,
  currentInsightText,
  onFollowUp,
  onWorkspaceViewChange,
}: QueryWorkbenchCanvasOverviewSectionProps) {
  const {
    handleExportReport: onExportReport,
    handleExportPdfReport: onExportPdfReport,
    handleExportBriefingMarkdown: onExportBriefingMarkdown,
    handleExportHandoffMarkdown: onExportHandoffMarkdown,
    handleExportArchiveZip: onExportArchiveZip,
    handleExportShareMarkdown: onExportShareMarkdown,
    handleExportEvidencePack: onExportEvidencePack,
    copyText: onCopyText,
  } = useQueryWorkbenchExport();
  const exportMenuItems: MenuProps["items"] = [
    { key: "html", label: "HTML 报告", onClick: onExportReport },
    { key: "pdf", label: "PDF 报告", onClick: onExportPdfReport },
    { type: "divider" },
    { key: "share-md", label: "分享摘要 MD", onClick: onExportShareMarkdown },
    { key: "briefing-md", label: "会话简报 MD", onClick: onExportBriefingMarkdown },
    { key: "handoff-md", label: "交接单 MD", onClick: onExportHandoffMarkdown },
    { type: "divider" },
    { key: "archive-zip", label: "完整归档 ZIP", onClick: onExportArchiveZip },
    { key: "evidence-json", label: "证据包 JSON", onClick: onExportEvidencePack },
  ];

  return (
    <div className="canvas-action-bar">
      <Space wrap size={8}>
        {canRunQueries ? (
          <Button type="primary" icon={<MessageOutlined />} onClick={onFollowUp} loading={submitting}>
            追问
          </Button>
        ) : null}
        <Button icon={<EyeOutlined />} onClick={() => onWorkspaceViewChange("feedback")}>
          反馈区
        </Button>
        <Dropdown menu={{ items: exportMenuItems }} disabled={!activeSession}>
          <Button icon={<DownloadOutlined />} loading={submitting}>
            导出
          </Button>
        </Dropdown>
      </Space>
      <Space size={8}>
        <Button
          size="small"
          icon={<CopyOutlined />}
          disabled={!hasSqlDraft}
          onClick={() => onCopyText(currentSqlText, "SQL 草案")}
        >
          复制 SQL
        </Button>
        <Button
          size="small"
          icon={<CopyOutlined />}
          disabled={!currentInsightText}
          onClick={() => onCopyText(currentInsightText, "洞察摘要")}
        >
          复制洞察
        </Button>
      </Space>
    </div>
  );
}
