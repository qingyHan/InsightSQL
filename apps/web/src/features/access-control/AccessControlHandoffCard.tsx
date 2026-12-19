import { Button, Card, Space, Typography, Timeline } from "antd";
import { CopyOutlined, CheckCircleFilled } from "@ant-design/icons";

import { WorkspaceExportActions } from "../../components/WorkspaceExportActions";
import { readString } from "../../utils/recordHelpers";
import type { AccessControlHandoffCardProps } from "./types";

/**
 * 交接与导出卡片（~60 行）
 * 展示交接高亮和导出操作入口
 */
export function AccessControlHandoffCard({
  highlights,
  handoffExportActions,
  onNavigate,
}: AccessControlHandoffCardProps) {
  const primaryHighlight = highlights[0];
  const secondaryHighlights = highlights.slice(1);

  return (
    <Card title="交接与导出" className="ops-section-card">
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        {primaryHighlight ? (
          <Space direction="vertical" size={16} style={{ width: "100%" }}>
            <div style={{ display: "flex", gap: "10px", alignItems: "flex-start" }}>
              <CopyOutlined style={{ color: "var(--app-info)", marginTop: "4px" }} />
              <div style={{ flex: 1 }}>
                <Typography.Text strong style={{ display: "block", marginBottom: 4 }}>
                  {readString(primaryHighlight.title as string, "治理高亮")}
                </Typography.Text>
                <Typography.Text type="secondary" style={{ display: "block" }}>
                  {readString(primaryHighlight.detail as string, "")}
                </Typography.Text>
              </div>
              <Button
                size="small"
                onClick={() => onNavigate?.(readString(primaryHighlight.target as string, "workbench"))}
              >
                前往处理
              </Button>
            </div>

            {secondaryHighlights.length > 0 && (
              <Timeline style={{ marginTop: 16, marginBottom: 0 }} items={secondaryHighlights.map((item) => ({
                color: "blue",
                children: (
                  <>
                    <Typography.Text strong style={{ display: "block" }}>{readString(item.title as string, "治理高亮")}</Typography.Text>
                    <Typography.Text type="secondary" style={{ fontSize: "13px" }}>{readString(item.detail as string, "")}</Typography.Text>
                  </>
                )
              }))} />
            )}

          </Space>
        ) : (
          <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 0", color: "var(--app-text-secondary)" }}>
            <CheckCircleFilled style={{ color: "var(--app-success)" }} />
            <Typography.Text type="secondary">当前没有额外交接高亮。</Typography.Text>
          </div>
        )}

        <WorkspaceExportActions actions={handoffExportActions} />
      </Space>
    </Card>
  );
}
