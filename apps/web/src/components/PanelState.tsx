import { CheckCircleOutlined, InboxOutlined, InfoCircleOutlined, WarningOutlined } from "@ant-design/icons";
import { Card, Skeleton, Space, Typography, type CardProps } from "antd";
import type { ReactNode } from "react";

interface PanelStateProps {
  title?: string;
  eyebrow?: string;
  description: ReactNode;
  loading?: boolean;
  action?: ReactNode;
  compact?: boolean;
  className?: string;
  embedded?: boolean;
  tips?: string[];
  tone?: "neutral" | "info" | "warning" | "success";
}

export function PanelState({
  title,
  eyebrow,
  description,
  loading = false,
  action,
  compact = false,
  className,
  embedded = false,
  tips,
  tone = "neutral",
}: PanelStateProps) {
  const cardSize: CardProps["size"] = compact ? "small" : "default";
  const StateIcon =
    tone === "warning"
      ? WarningOutlined
      : tone === "success"
        ? CheckCircleOutlined
        : tone === "info"
          ? InfoCircleOutlined
          : InboxOutlined;
  const content = loading ? (
    <Skeleton active paragraph={{ rows: compact ? 4 : 6 }} />
  ) : (
    <Space direction="vertical" size={12} style={{ width: "100%", textAlign: "center" }} className="panel-state-content">
      {eyebrow ? <Typography.Text className="panel-state-eyebrow">{eyebrow}</Typography.Text> : null}
      <span className="panel-state-icon" aria-hidden="true"><StateIcon /></span>
      <Typography.Title level={3} className="panel-state-title">{title ?? "暂无内容"}</Typography.Title>
      <Typography.Text type="secondary" className="panel-state-description">
        {description}
      </Typography.Text>
      {Array.isArray(tips) && tips.length > 0 ? (
        <div className="panel-state-tips">
          {tips.map((item) => (
            <Typography.Text key={item}>{item}</Typography.Text>
          ))}
        </div>
      ) : null}
      {action ? <div className="panel-state-actions">{action}</div> : null}
    </Space>
  );

  // 状态消息使用 aria-live 让屏幕阅读器在加载/恢复时告知用户
  const ariaProps = loading
    ? { role: "status", "aria-busy": true, "aria-live": "polite" as const }
    : { role: "status", "aria-live": "polite" as const };

  if (embedded) {
    return (
      <div
        className={className ? `panel-state-embedded panel-state-${tone} ${className}` : `panel-state-embedded panel-state-${tone}`}
        {...ariaProps}
      >
        {content}
      </div>
    );
  }

  return (
    <Card
      size={cardSize}
      className={className ? `panel-state-card panel-state-${tone} ${className}` : `panel-state-card panel-state-${tone}`}
      {...ariaProps}
    >
      {content}
    </Card>
  );
}
