import { Card, Space, Tag, Typography } from "antd";

import { isRecord, readString } from "../../utils/recordHelpers";
import type { AccessControlActorCardProps } from "./types";

/**
 * 当前角色卡片（~60 行）
 * 展示当前用户身份、可进入的工作区和后续推进行动
 */
export function AccessControlActorCard({
  currentActor,
}: AccessControlActorCardProps) {
  const actorWorkspaces = Array.isArray(currentActor.workspaces)
    ? (currentActor.workspaces as Record<string, unknown>[]).filter(isRecord)
    : [];
  const visibleWorkspaces = actorWorkspaces.slice(0, 4);
  const remainingWorkspaces = actorWorkspaces.slice(4);

  return (
    <Card title="当前角色范围" className="training-ops-section-card">
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Typography.Paragraph style={{ fontSize: "15px", lineHeight: 1.6 }}>
          <Typography.Text strong className="text-primary">{readString(currentActor.user_id as string, "unknown")}</Typography.Text>
          {" · "}
          <Typography.Text strong className="text-primary">{readString(currentActor.role_label as string, readString(currentActor.user_role as string))}</Typography.Text>
        </Typography.Paragraph>
        <Space wrap size={[6, 6]}>
          {visibleWorkspaces.length > 0 ? (
            visibleWorkspaces.map((item, index) => (
              <Tag key={`${String(item.key ?? "workspace")}-${index}`}>
                {`${readString(item.label as string)} · ${readString(item.access_label as string)}`}
              </Tag>
            ))
          ) : (
            <Tag>当前没有额外工作区</Tag>
          )}
        </Space>
        {remainingWorkspaces.length > 0 ? (
          <details className="access-scope-details">
            <summary>查看其余 {remainingWorkspaces.length} 个权限范围</summary>
            <Space wrap size={[6, 6]}>
              {remainingWorkspaces.map((item, index) => (
                <Tag key={`${String(item.key ?? "workspace")}-more-${index}`}>
                  {`${readString(item.label as string)} · ${readString(item.access_label as string)}`}
                </Tag>
              ))}
            </Space>
          </details>
        ) : null}
      </Space>
    </Card>
  );
}
