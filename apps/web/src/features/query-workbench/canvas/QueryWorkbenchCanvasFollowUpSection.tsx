import { Button, Card, Input, Space, Typography } from "antd";

import { useQuerySessionState } from "../../../hooks/useQueryWorkbenchState";

import type { CardSize, QuickFollowFocusItem } from "../shared";

const { TextArea } = Input;

interface QueryWorkbenchCanvasFollowUpSectionProps {
  cardSize: CardSize;
  canRunQueries: boolean;
  submitting: boolean;
  quickFollowFocus: QuickFollowFocusItem[];
  compactFollowUp: boolean;
  onFollowUp: (
    focusDimension?: string,
    focusValue?: string,
    targetDimension?: string,
    questionOverride?: string
  ) => void;
}

export function QueryWorkbenchCanvasFollowUpSection({
  cardSize,
  canRunQueries,
  submitting,
  quickFollowFocus,
  compactFollowUp,
  onFollowUp,
}: QueryWorkbenchCanvasFollowUpSectionProps) {
  const { followUpQuestion, setFollowUpQuestion } = useQuerySessionState();

  return (
    <Card size={cardSize} title="继续追问 / 下钻" extra="基于当前上下文延续分析链路">
      <div style={{ display: "flex", flexDirection: "column", gap: 18, width: "100%" }}>
        <Typography.Text type="secondary">
          这里是延续分析链的动作区。确认数据和图表后，可以直接自然语言追问，或把当前焦点维度转成下一轮问题。
        </Typography.Text>
        <TextArea
          rows={compactFollowUp ? 3 : 4}
          value={followUpQuestion}
          onChange={(event) => setFollowUpQuestion(event.target.value)}
          disabled={!canRunQueries}
        />
        <Space wrap>
          <Button type="primary" onClick={() => onFollowUp()} loading={submitting} disabled={!canRunQueries}>
            发起追问
          </Button>
          {quickFollowFocus.map((item) => (
            <Button
              key={`${item.dimension}-${item.value}`}
              onClick={() => onFollowUp(item.dimension, item.value)}
              loading={submitting}
              disabled={!canRunQueries}
            >
              聚焦 {item.dimension}={item.label}
            </Button>
          ))}
        </Space>
      </div>
    </Card>
  );
}
