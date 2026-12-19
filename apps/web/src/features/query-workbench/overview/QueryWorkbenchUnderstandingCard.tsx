import { Alert, Breadcrumb, Card, Col, Descriptions, Row, Space, Tag, Typography } from "antd";

import type { QuerySession } from "../../../types/api";
import { formatQuerySessionStatusLabel, QueryWorkbenchTraceCard, type CardSize, type QueryWorkbenchTraceAlert } from "../shared";

interface QueryWorkbenchUnderstandingCardProps {
  cardSize: CardSize;
  activeSession: QuerySession;
  sessionChain: QuerySession[];
  onSelectSession: (sessionId: string) => void;
  understandingAlert?: QueryWorkbenchTraceAlert;
}

export function QueryWorkbenchUnderstandingCard({
  cardSize,
  activeSession,
  sessionChain,
  onSelectSession,
  understandingAlert,
}: QueryWorkbenchUnderstandingCardProps) {
  return (
    <Card
      size={cardSize}
      title="理解摘要"
      extra={
        <Space wrap direction="vertical" size={6} style={{ alignItems: "flex-end" }}>
          <Space wrap>
            {activeSession.parent_session_id ? <Tag color="purple">追问链</Tag> : <Tag color="cyan">根会话</Tag>}
            <Tag color="geekblue">{formatQuerySessionStatusLabel(activeSession.status)}</Tag>
          </Space>
          {sessionChain.length > 1 ? (
            <Breadcrumb
              items={sessionChain.map((session, index) => ({
                title: (
                  <a
                    onClick={(event) => {
                      event.preventDefault();
                      onSelectSession(session.id);
                    }}
                  >
                    {index === 0 ? "初始问题" : `追问 ${index}`}
                  </a>
                ),
              }))}
            />
          ) : null}
        </Space>
      }
    >
      <Typography.Paragraph>{activeSession.understanding_summary ?? "系统正在理解问题。"}</Typography.Paragraph>
      {activeSession.understanding_trace || activeSession.insight_trace ? (
        <Space direction="vertical" size={12} style={{ width: "100%", marginBottom: 16 }}>
          {understandingAlert ? (
            <Alert type={understandingAlert.type} showIcon message={understandingAlert.message} description={understandingAlert.description} />
          ) : null}
          <Row gutter={[12, 12]}>
            <Col xs={24} lg={12}>
              <QueryWorkbenchTraceCard cardSize={cardSize} title="理解阶段模型链路" trace={activeSession.understanding_trace} />
            </Col>
            <Col xs={24} lg={12}>
              <QueryWorkbenchTraceCard cardSize={cardSize} title="洞察阶段模型链路" trace={activeSession.insight_trace} />
            </Col>
          </Row>
        </Space>
      ) : null}
      <Descriptions bordered size="small" column={1}>
        <Descriptions.Item label="原始问题">{activeSession.raw_question}</Descriptions.Item>
        <Descriptions.Item label="结构化请求">
          <pre className="json-block">{JSON.stringify(activeSession.structured_request, null, 2)}</pre>
        </Descriptions.Item>
        {Object.keys(activeSession.follow_up_context ?? {}).length > 0 ? (
          <Descriptions.Item label="追问上下文">
            <pre className="json-block">{JSON.stringify(activeSession.follow_up_context, null, 2)}</pre>
          </Descriptions.Item>
        ) : null}
      </Descriptions>
    </Card>
  );
}
