import { Card, Space, Typography } from "antd";
import { ExclamationCircleFilled, CheckCircleFilled } from "@ant-design/icons";

import { readString } from "../../utils/recordHelpers";
import type { AccessControlBlockersCardProps } from "./types";

/**
 * 主阻塞卡片（~40 行）
 * 展示当前权限治理的主要阻塞和缺口
 */
export function AccessControlBlockersCard({ blockers }: AccessControlBlockersCardProps) {
  return (
    <Card title="当前主阻塞" className="training-ops-section-card">
      {blockers.length > 0 ? (
        <Space direction="vertical" size={14} style={{ width: "100%", marginTop: "8px" }}>
          {blockers.map((item, index) => {
            const isHigh = readString(item.level as string) === "high";
            return (
              <div key={`${String(item.key ?? "blocker")}-${index}`} style={{ display: "flex", gap: "10px", alignItems: "flex-start" }}>
                <ExclamationCircleFilled style={{ color: isHigh ? "var(--app-warning)" : "var(--app-info)", marginTop: "4px" }} />
                <div>
                  <Typography.Text strong style={{ display: "block" }}>
                    {readString(item.title as string, "治理阻塞")}
                  </Typography.Text>
                  <Typography.Text type="secondary">
                    {readString(item.description as string, "")}
                  </Typography.Text>
                </div>
              </div>
            );
          })}
        </Space>
      ) : (
        <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "12px 0", color: "var(--app-text-secondary)" }}>
          <CheckCircleFilled style={{ color: "var(--app-success)" }} />
          <Typography.Text type="secondary">当前没有明显的权限治理阻塞。</Typography.Text>
        </div>
      )}
    </Card>
  );
}
