import { Button, Card, Input, List, Segmented, Space, Tag, Typography } from "antd";
import { SearchOutlined } from "@ant-design/icons";

import { useQuerySessionState, useQueryChartHistoryState } from "../../hooks/useQueryWorkbenchState";
import { PaginatedList } from "../../components/PaginatedList";
import type { QuerySession } from "../../types/api";
import type {
  CardSize,
  HistoryAdvancedFilterSummaryItem,
  HistoryFocus,
  HistoryFocusSummary,
  SessionDiagnosticsSummary,
} from "./shared";

interface QueryWorkbenchHistoryCardProps {
  cardSize: CardSize;
  hidden?: boolean;
  filteredSessionCount: number;
  totalSessionCount: number;
  historyFocusSummary: HistoryFocusSummary;
  historyAdvancedFilterSummary: HistoryAdvancedFilterSummaryItem[];
  filteredSessions: QuerySession[];
  sessionDiagnostics: Record<string, SessionDiagnosticsSummary>;
  approvalAttentionTagColor: (level?: string) => string;
}

export function QueryWorkbenchHistoryCard({
  cardSize,
  hidden,
  filteredSessionCount,
  totalSessionCount,
  historyFocusSummary,
  historyAdvancedFilterSummary,
  filteredSessions,
  sessionDiagnostics,
  approvalAttentionTagColor,
}: QueryWorkbenchHistoryCardProps) {
  const { activeSessionId, setActiveSessionId } = useQuerySessionState();
  const { historyFocus, historyKeyword, setHistoryFocus, setHistoryKeyword, resetHistoryFilters } =
    useQueryChartHistoryState();

  return (
    <Card
      size={cardSize}
      title="会话列表"
      extra={<Tag color="blue">{`${filteredSessionCount} / ${totalSessionCount}`}</Tag>}
      className="workbench-history-card animate-fadeIn"
      style={hidden ? { display: "none" } : undefined}
    >
      <Space direction="vertical" style={{ width: "100%", marginBottom: 8 }} className="session-list-toolbar">
        <Segmented
          block
          size="small"
          value={historyFocus}
          onChange={(value) => setHistoryFocus(value as HistoryFocus)}
          options={[
            { label: `全部`, value: "all" },
            { label: `重点 ${historyFocusSummary.attention}`, value: "attention" },
            { label: `审批 ${historyFocusSummary.approvalReview}`, value: "approval_review" },
            { label: `慢 ${historyFocusSummary.slow}`, value: "slow" },
          ]}
        />
        <Input
          aria-label="搜索查询会话"
          allowClear
          prefix={<SearchOutlined aria-hidden="true" />}
          size="small"
          value={historyKeyword}
          onChange={(event) => setHistoryKeyword(event.target.value)}
          placeholder="搜索问题或摘要"
        />
        {historyAdvancedFilterSummary.length > 0 ? (
          <div className="session-filter-summary">
            {historyAdvancedFilterSummary.map((item) => (
              <Tag key={item.key} color="cyan" style={{ fontSize: 11 }}>
                {item.label}
              </Tag>
            ))}
            <Button type="link" size="small" onClick={resetHistoryFilters}>
              清除
            </Button>
          </div>
        ) : null}
      </Space>
      <div className="session-list-scroll">
        <PaginatedList
          dataSource={filteredSessions}
          rowKey={(item) => item.id}
          locale={{ emptyText: "没有匹配当前筛选条件的查询会话" }}
          renderItem={(item) => {
            const diagnostics = sessionDiagnostics[item.id];

            return (
              <List.Item
                onClick={() => setActiveSessionId(item.id)}
                style={{ cursor: "pointer" }}

                className={`session-list-item ${activeSessionId === item.id ? "is-active" : ""}`}
              >
                <List.Item.Meta
                  title={
                    <div className="session-list-title">
                      <Typography.Text strong className="session-list-question" style={{ fontSize: 13 }}>
                        {item.raw_question}
                      </Typography.Text>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, marginTop: 2 }}>
                        <span className={`status-dot is-${item.status}`} />
                        <Typography.Text type="secondary" style={{ fontSize: 11 }}>
                          {new Date(item.created_at).toLocaleString("zh-CN", {
                            hour12: false,
                            month: "numeric",
                            day: "numeric",
                            hour: "numeric",
                            minute: "numeric",
                          })}
                        </Typography.Text>
                        {diagnostics?.approvalReviewRequired ? (
                          <Tag
                            color={approvalAttentionTagColor(diagnostics.approvalAttentionLevel)}
                            style={{ fontSize: 10, margin: 0, lineHeight: "16px", padding: "0 4px" }}
                          >
                            待审批
                          </Tag>
                        ) : null}
                      </div>
                    </div>
                  }
                />
              </List.Item>
            );
          }}
        />
      </div>
    </Card>
  );
}
