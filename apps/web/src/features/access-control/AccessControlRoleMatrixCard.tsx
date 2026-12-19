import { Card, List, Space, Tag, Typography } from "antd";

import { PaginatedList } from "../../components/PaginatedList";
import { readNumber, readString } from "../../utils/recordHelpers";
import type { AccessControlRoleMatrixCardProps } from "./types";

/**
 * 角色矩阵卡片（~50 行）
 * 展示每个角色的工作区和能力覆盖
 */
export function AccessControlRoleMatrixCard({ roleMatrix }: AccessControlRoleMatrixCardProps) {
  return (
    <Card title="角色矩阵" className="ops-section-card">
      <PaginatedList
        dataSource={roleMatrix}
        renderItem={(item) => {
          const features = Array.isArray(item.features)
            ? (item.features as Record<string, unknown>[]).filter((feature) => typeof feature === "object" && feature !== null)
            : [];
          return (
            <List.Item>
              <List.Item.Meta
                title={
                  <Space wrap>
                    <Typography.Text strong>{readString(item.label as string)}</Typography.Text>
                    <Tag color="blue">{`${String(readNumber(item.workspace_count as unknown))} 个工作区`}</Tag>
                    <Tag>{`${String(readNumber(item.feature_count as unknown))} 项能力`}</Tag>
                  </Space>
                }
                description={
                  <Space direction="vertical" size={8} style={{ width: "100%" }}>
                    <Space wrap>
                      {features.slice(0, 6).map((feature, index) => (
                        <Tag key={`${String(feature.key ?? "feature")}-${index}`}>
                          {`${readString(feature.workspace_label as string)} · ${readString(feature.access_label as string)} · ${readString(feature.label as string)}`}
                        </Tag>
                      ))}
                    </Space>
                    <Typography.Text type="secondary">
                      {features.length > 6 ? `其余 ${features.length - 6} 项能力已省略，详细信息可通过导出交接单查看。` : "当前角色的主要产品入口已经在这里展开。"}
                    </Typography.Text>
                  </Space>
                }
              />
            </List.Item>
          );
        }}
      />
    </Card>
  );
}
