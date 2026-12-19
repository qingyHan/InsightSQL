import { type ReactNode, useMemo, useState } from "react";

import { Alert, Button, Card, Descriptions, Input, Select, Space, Switch, Tabs, Tag, Timeline, Typography } from "antd";

import type { QueryEvent, QuerySession, QuerySessionBriefing, SafetyDecision, TraceEvent } from "../../../types/api";
import { PanelState } from "../../../components/PanelState";
import {
  extractArbitrationRejectionEvents,
  extractGroundingEvidenceSummary,
  extractPipelineStageEvents,
  extractResultQualitySummary,
  formatArbitrationRejectionReason,
  formatArbitrationSlotLabel,
  formatGroundingScopeLabel,
  formatGroundingStatusLabel,
  formatQuerySessionStatusLabel,
  formatPipelineStageLabel,
  formatPipelineStatusLabel,
  formatResultQualityStatus,
  formatResultQualityWarning,
  formatQueryWorkbenchDisplayText,
  formatTrustedMissingEvidenceDistribution,
  formatTrustedSemanticEvidenceCounts,
  formatTrustedEvidenceTypeDistribution,
  buildTrustedTraceFailureSamples,
  buildTrustedMissingEvidenceDistribution,
  buildTrustedSemanticEvidenceCounts,
  buildTrustedEvidenceTypeDistribution,
  groundingCountEntries,
  pipelineStageColor,
  resultQualityCountEntries,
  type ArbitrationRejectionEvent,
  type CardSize,
  type GroundingEvidenceSummary,
  type PipelineStagePayload,
  type ResultQualitySummary,
  type SessionDiagnosticMetrics,
  type SessionTimingMetrics,
} from "../shared";
import {
  buildEventTypeOptions,
  compactRecordEntries,
  filterAndSortLiveEvents,
  filterAndSortPipelineStageEvents,
  liveEventColor,
  pipelineStageGuardCodes,
  pipelineStageRepairStrategies,
  repairTaxonomyEntries,
} from "./operationsViewModel";

interface QueryWorkbenchOperationsSectionProps {
  cardSize: CardSize;
  activeSession: QuerySession;
  liveEvents: QueryEvent[];
  sessionDiagnosticMetrics: SessionDiagnosticMetrics;
  sessionTimingMetrics: SessionTimingMetrics;
  sessionBriefing: QuerySessionBriefing | null;
  repairHotspotSummary: string;
  latestRepairSummary: string;
  submitting: boolean;
  canRunQueries: boolean;
  onResume: () => void;
  renderLiveEventSummary: (event: QueryEvent, index: number) => string;
  formatRepairCategory: (category?: string) => string;
  formatElapsedMetric: (elapsedMs?: number) => string;
  formatTargetStatus: (withinTarget?: boolean) => string;
  targetTagColor: (withinTarget?: boolean) => string;
}

export function QueryWorkbenchOperationsSection({
  cardSize,
  activeSession,
  liveEvents,
  sessionDiagnosticMetrics,
  sessionTimingMetrics,
  sessionBriefing,
  repairHotspotSummary,
  latestRepairSummary,
  submitting,
  canRunQueries,
  onResume,
  renderLiveEventSummary,
  formatRepairCategory,
  formatElapsedMetric,
  formatTargetStatus,
  targetTagColor,
}: QueryWorkbenchOperationsSectionProps) {
  const [pipelineSearch, setPipelineSearch] = useState("");
  const [pipelineStatusFilter, setPipelineStatusFilter] = useState("all");
  const [pipelineRiskFirst, setPipelineRiskFirst] = useState(true);
  const [eventSearch, setEventSearch] = useState("");
  const [eventTypeFilter, setEventTypeFilter] = useState("all");
  const [eventRiskFirst, setEventRiskFirst] = useState(true);
  const pipelineStageEvents = extractPipelineStageEvents(liveEvents);
  const filteredPipelineStageEvents = useMemo(
    () =>
      filterAndSortPipelineStageEvents(pipelineStageEvents, pipelineSearch, pipelineStatusFilter, pipelineRiskFirst),
    [pipelineRiskFirst, pipelineSearch, pipelineStageEvents, pipelineStatusFilter],
  );
  const eventTypeOptions = useMemo(() => buildEventTypeOptions(liveEvents), [liveEvents]);
  const filteredLiveEvents = useMemo(
    () => filterAndSortLiveEvents(liveEvents, eventSearch, eventTypeFilter, eventRiskFirst, renderLiveEventSummary),
    [eventRiskFirst, eventSearch, eventTypeFilter, liveEvents, renderLiveEventSummary],
  );
  const arbitrationRejectionEvents = extractArbitrationRejectionEvents(activeSession.understanding_trace);
  const groundingEvidenceSummary = extractGroundingEvidenceSummary(activeSession.grounded_context);
  const resultQualitySummary = extractResultQualitySummary(activeSession.follow_up_context);
  const resultQualityReviewAction = sessionBriefing?.next_actions.find(
    (action) => action.key === "result_quality_review",
  );
  const sqlGenerationProvenance = extractSqlGenerationProvenanceSteps(activeSession);
  const executionResult = activeSession.execution_result;
  const repairAttempts = activeSession.repair_attempts ?? [];
  const stateHistory = activeSession.state_history ?? [];
  const auditLog = activeSession.audit_log ?? [];
  const trustedEvidenceAvailable = Boolean(
    (activeSession.trace_events?.length ?? 0) > 0 ||
    activeSession.semantic_context ||
    sqlGenerationProvenance.length > 0 ||
    (activeSession.safety_decisions?.length ?? 0) > 0 ||
    (executionResult?.safety_decisions?.length ?? 0) > 0 ||
    repairAttempts.length > 0,
  );

  return (
    <>
      {repairAttempts.length > 0 ? (
        <Card size={cardSize} title="自动修复轨迹" extra={`${repairAttempts.length} 次`}>
          <Timeline
            items={repairAttempts.map((attempt) => ({
              color: attempt.status === "succeeded" ? "green" : attempt.status === "failed" ? "red" : "gray",
              children: <RepairAttemptTimelineItem attempt={attempt} formatRepairCategory={formatRepairCategory} />,
            }))}
          />
        </Card>
      ) : null}

      {activeSession.status === "failed" ? (
        <Card
          size={cardSize}
          title="执行失败说明"
          extra={
            <Button onClick={onResume} loading={submitting} disabled={!canRunQueries}>
              恢复并重试
            </Button>
          }
        >
          <Alert
            type="error"
            showIcon
            message={executionResult?.message ?? "系统未能完成本次执行"}
            description={
              <Space direction="vertical" style={{ width: "100%" }}>
                <Typography.Text>错误类型：{formatExecutionErrorType(executionResult?.error_type)}</Typography.Text>
                <Typography.Text>
                  修复热点：{formatRepairCategory(sessionDiagnosticMetrics.topRepairCategory)}
                  {sessionDiagnosticMetrics.dominantLatencyLabel
                    ? `；主要耗时段：${sessionDiagnosticMetrics.dominantLatencyLabel}`
                    : ""}
                </Typography.Text>
                {executionResult?.failed_sql ? (
                  <pre className="sql-block">{executionResult.failed_sql}</pre>
                ) : null}
              </Space>
            }
          />
        </Card>
      ) : null}

      <div className="ops-kpi-grid ops-kpi-grid-compact">
        <div className="ops-kpi-tile">
          <span>实时事件</span>
          <strong>{String(liveEvents.length)}</strong>
        </div>
        <div className="ops-kpi-tile">
          <span>修复热点</span>
          <strong>{formatRepairCategory(sessionDiagnosticMetrics.topRepairCategory)}</strong>
        </div>
        <div className="ops-kpi-tile">
          <span>耗时瓶颈</span>
          <strong>{sessionDiagnosticMetrics.dominantLatencyLabel ?? "待记录"}</strong>
        </div>
        <div className="ops-kpi-tile">
          <span>失败信号</span>
          <strong>{sessionDiagnosticMetrics.failureErrorType ?? "稳定运行"}</strong>
        </div>
      </div>

      <Tabs
        size="small"
        className="operations-diagnostic-tabs"
        items={[
          {
            key: "pipeline",
            label: "链路",
            children: (
              <>
                {pipelineStageEvents.length > 0 ? (
                  <Card
                    size={cardSize}
                    title="Pipeline 阶段时间线"
                    extra={`${filteredPipelineStageEvents.length}/${pipelineStageEvents.length} 个阶段事件`}
                  >
                    <OperationsFilterBar>
                      <Input
                        allowClear
                        size="small"
                        placeholder="搜索阶段、模块、摘要"
                        value={pipelineSearch}
                        onChange={(event) => setPipelineSearch(event.target.value)}
                      />
                      <Select
                        size="small"
                        value={pipelineStatusFilter}
                        onChange={setPipelineStatusFilter}
                        options={[
                          { label: "全部状态", value: "all" },
                          { label: "失败", value: "failed" },
                          { label: "等待", value: "pending" },
                          { label: "成功", value: "succeeded" },
                        ]}
                      />
                      <Space size={6}>
                        <Typography.Text type="secondary">风险优先</Typography.Text>
                        <Switch size="small" checked={pipelineRiskFirst} onChange={setPipelineRiskFirst} />
                      </Space>
                    </OperationsFilterBar>
                    <Timeline
                      items={filteredPipelineStageEvents.map((event, index) => ({
                        color: pipelineStageColor(event.status),
                        children: <PipelineStageTimelineItem event={event} index={index} />,
                      }))}
                    />
                  </Card>
                ) : (
                  <PanelState
                    compact
                    embedded
                    eyebrow="Pipeline"
                    title="暂无阶段事件"
                    description="触发查询后，这里会显示结构化 pipeline 事件。"
                    tone="info"
                  />
                )}
              </>
            ),
          },
          {
            key: "quality",
            label: "质量",
            children: (
              <>
                {trustedEvidenceAvailable ? (
                  <TrustedEvidenceCard cardSize={cardSize} activeSession={activeSession} />
                ) : (
                  <PanelState
                    compact
                    embedded
                    eyebrow="可信证据"
                    title="可信证据尚未记录"
                    description="当前会话还没有轨迹事件、语义上下文、安全决策或修复尝试证据。"
                    tone="warning"
                  />
                )}

                {arbitrationRejectionEvents.length > 0 ? (
                  <Card size={cardSize} title="理解仲裁拒绝信号" extra={`${arbitrationRejectionEvents.length} 条`}>
                    <Alert
                      showIcon
                      type="warning"
                      message="LLM 输出已被规则证据仲裁拦截"
                      description="这些信号说明系统没有盲目采纳模型建议，而是按问题证据、语义配置和安全边界保留了更可靠的理解结果。"
                      style={{ marginBottom: 12 }}
                    />
                    <Timeline
                      items={arbitrationRejectionEvents.map((event) => ({
                        color: "gold",
                        children: <ArbitrationRejectionTimelineItem event={event} />,
                      }))}
                    />
                  </Card>
                ) : null}

                {groundingEvidenceSummary ? (
                  <GroundingEvidenceCard cardSize={cardSize} summary={groundingEvidenceSummary} />
                ) : null}

                {resultQualitySummary ? (
                  <ResultQualityCard
                    cardSize={cardSize}
                    summary={resultQualitySummary}
                    reviewAction={resultQualityReviewAction}
                  />
                ) : null}
              </>
            ),
          },
          {
            key: "diagnostics",
            label: "诊断",
            children: (
              <>
                <Card size={cardSize} title="诊断摘要">
                  <div className="panel-quick-grid">
                    <div className="panel-quick-card">
                      <span>修复压力</span>
                      <strong>
                        前置 {sessionDiagnosticMetrics.preflightRepairAttemptCount} / 运行{" "}
                        {sessionDiagnosticMetrics.runtimeRepairAttemptCount}
                      </strong>
                      <small>{repairHotspotSummary}</small>
                    </div>
                    <div className="panel-quick-card">
                      <span>主要耗时段</span>
                      <strong>{sessionDiagnosticMetrics.dominantLatencyLabel ?? "待记录"}</strong>
                      <small>
                        {sessionDiagnosticMetrics.dominantLatencyMs !== undefined
                          ? `当前最长耗时 ${formatElapsedMetric(sessionDiagnosticMetrics.dominantLatencyMs)}，应优先压缩这个阶段。`
                          : "当前还没有足够的耗时记录来判断主要瓶颈。"}
                      </small>
                    </div>
                    <div className="panel-quick-card">
                      <span>当前诊断信号</span>
                      <strong>
                        {sessionDiagnosticMetrics.failureErrorType ??
                          sessionDiagnosticMetrics.latestRepairStatus ??
                          "运行稳定"}
                      </strong>
                      <small>
                        {sessionDiagnosticMetrics.failureErrorType
                          ? (sessionDiagnosticMetrics.failureMessage ?? "建议先结合失败类型和修复轨迹复盘。")
                          : `最近一次修复类型：${latestRepairSummary}`}
                      </small>
                    </div>
                  </div>
                </Card>

                <Card size={cardSize} title="性能摘要 / SLA">
                  <Space direction="vertical" size={12} style={{ width: "100%" }}>
                    <Alert
                      showIcon
                      type={
                        sessionTimingMetrics.withinTargetCompletion === undefined
                          ? "info"
                          : sessionTimingMetrics.withinTargetCompletion
                            ? "success"
                            : "warning"
                      }
                      message={`完整完成耗时 ${formatElapsedMetric(sessionTimingMetrics.completionMs ?? sessionTimingMetrics.endToEndMs)}`}
                      description={
                        sessionTimingMetrics.withinTargetCompletion === undefined
                          ? "当前还没有完整完成 SLA 记录，可以结合状态轨迹查看当前卡在哪个阶段。"
                          : sessionTimingMetrics.withinTargetCompletion
                            ? "当前会话已达到完整报告 25s 目标，可以优先把注意力放到结果质量和反馈沉淀。"
                            : "当前会话尚未达到完整报告 25s 目标，建议结合审批等待、执行耗时和修复尝试继续定位瓶颈。"
                      }
                    />
                    <Descriptions size="small" column={1} bordered>
                      <Descriptions.Item label="端到端耗时">
                        {formatElapsedMetric(sessionTimingMetrics.endToEndMs ?? sessionTimingMetrics.completionMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="问题理解耗时">
                        {formatElapsedMetric(sessionTimingMetrics.understandingMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="SQL 草案耗时">
                        {formatElapsedMetric(sessionTimingMetrics.sqlDraftMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="首次结果耗时">
                        {formatElapsedMetric(sessionTimingMetrics.firstResultMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="完整完成耗时">
                        {formatElapsedMetric(sessionTimingMetrics.completionMs ?? sessionTimingMetrics.endToEndMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="真实执行耗时">
                        {formatElapsedMetric(sessionTimingMetrics.executionMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="审批等待耗时">
                        {formatElapsedMetric(sessionTimingMetrics.approvalWaitMs)}
                      </Descriptions.Item>
                      <Descriptions.Item label="SQL 草案 5s 目标">
                        <Tag color={targetTagColor(sessionTimingMetrics.withinTargetSqlDraft)}>
                          {formatTargetStatus(sessionTimingMetrics.withinTargetSqlDraft)}
                        </Tag>
                      </Descriptions.Item>
                      <Descriptions.Item label="首次结果 10s 目标">
                        <Tag color={targetTagColor(sessionTimingMetrics.withinTargetFirstResult)}>
                          {formatTargetStatus(sessionTimingMetrics.withinTargetFirstResult)}
                        </Tag>
                      </Descriptions.Item>
                      <Descriptions.Item label="完整完成 25s 目标">
                        <Tag color={targetTagColor(sessionTimingMetrics.withinTargetCompletion)}>
                          {formatTargetStatus(sessionTimingMetrics.withinTargetCompletion)}
                        </Tag>
                      </Descriptions.Item>
                      {sessionBriefing ? (
                        <Descriptions.Item label="后端阶段">{sessionBriefing.current_stage}</Descriptions.Item>
                      ) : null}
                    </Descriptions>
                  </Space>
                </Card>
              </>
            ),
          },
          {
            key: "events",
            label: "事件",
            children: (
              <>
                <Card size={cardSize} title="实时事件流" extra={`${filteredLiveEvents.length}/${liveEvents.length} 条`}>
                  {liveEvents.length === 0 ? (
                    <PanelState
                      compact
                      embedded
                      eyebrow="运行反馈"
                      title="暂无实时事件"
                      description="选择会话后，这里会显示实时状态事件。"
                      tone="info"
                    />
                  ) : (
                    <>
                      <OperationsFilterBar>
                        <Input
                          allowClear
                          size="small"
                          placeholder="搜索事件类型、摘要"
                          value={eventSearch}
                          onChange={(event) => setEventSearch(event.target.value)}
                        />
                        <Select
                          size="small"
                          value={eventTypeFilter}
                          onChange={setEventTypeFilter}
                          options={[{ label: "全部事件", value: "all" }, ...eventTypeOptions]}
                        />
                        <Space size={6}>
                          <Typography.Text type="secondary">风险优先</Typography.Text>
                          <Switch size="small" checked={eventRiskFirst} onChange={setEventRiskFirst} />
                        </Space>
                      </OperationsFilterBar>
                      {filteredLiveEvents.length === 0 ? (
                        <PanelState
                          compact
                          embedded
                          eyebrow="运行反馈"
                          title="没有匹配事件"
                          description="调整搜索词或筛选条件后再查看。"
                          tone="info"
                        />
                      ) : (
                        <Timeline
                          items={filteredLiveEvents.map((event, index) => ({
                            color: liveEventColor(event),
                            children: renderLiveEventSummary(event, index),
                          }))}
                        />
                      )}
                    </>
                  )}
                </Card>

                <Card size={cardSize} title="状态轨迹">
                  <Timeline
                    items={stateHistory.map((event) => ({
                      color: event.to_status === "failed" ? "red" : event.to_status === "completed" ? "green" : "blue",
                      children: `${event.timestamp} - ${event.module} -> ${formatQuerySessionStatusLabel(
                        event.to_status,
                      )} (${event.note})`,
                    }))}
                  />
                </Card>
              </>
            ),
          },
          {
            key: "audit",
            label: "审计",
            children: (
              <>
                <Card size={cardSize} title="审计轨迹">
                  <Timeline
                    items={auditLog.map((event) => ({
                      color: "blue",
                      children: `${event.timestamp} - ${event.action}`,
                    }))}
                  />
                </Card>
              </>
            ),
          },
        ]}
      />
    </>
  );
}

interface TrustedEvidenceCardProps {
  cardSize: CardSize;
  activeSession: QuerySession;
}

interface SqlGenerationProvenanceEvidence {
  stepId: string;
  source: string;
  owner: string;
  compilerMode: string;
  dialect: string;
  fallback: boolean;
  fallbackReason: string;
}

function TrustedEvidenceCard({ cardSize, activeSession }: TrustedEvidenceCardProps) {
  const semanticContext = activeSession.semantic_context;
  const traceEvents = activeSession.trace_events ?? [];
  const sqlGenerationProvenance = extractSqlGenerationProvenanceSteps(activeSession);
  const trustedEvidenceTypeDistribution = buildTrustedEvidenceTypeDistribution(activeSession);
  const trustedMissingEvidenceDistribution = buildTrustedMissingEvidenceDistribution(activeSession);
  const trustedSemanticEvidenceCounts = buildTrustedSemanticEvidenceCounts(activeSession);
  const trustedTraceFailureSamples = buildTrustedTraceFailureSamples(activeSession);
  const safetyDecisions = [
    ...(activeSession.safety_decisions ?? []),
    ...(activeSession.execution_result?.safety_decisions ?? []),
  ];
  const blockedDecisions = safetyDecisions.filter((decision) => decision.decision === "block");
  const metrics = semanticContext?.matched_metrics ?? [];
  const dimensions = semanticContext?.matched_dimensions ?? [];
  const timeRules = semanticContext?.time_rules ?? [];
  const metricDefinitionLines = metrics.map(formatSemanticMetricDefinition).filter(Boolean);
  const metricPermissionLines = metrics.map(formatSemanticMetricPermissions).filter(Boolean);
  const semanticGovernanceLine = semanticContext ? formatSemanticGovernanceContext(semanticContext) : "";

  return (
    <Card
      size={cardSize}
      title="可信证据摘要"
      extra={blockedDecisions.length > 0 ? `${blockedDecisions.length} 个拦截` : "证据已记录"}
    >
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Descriptions size="small" column={1} bordered>
          <Descriptions.Item label="可信证据类型">
            {formatTrustedEvidenceTypeDistribution(trustedEvidenceTypeDistribution)}
          </Descriptions.Item>
          <Descriptions.Item label="缺失证据类型">
            {formatTrustedMissingEvidenceDistribution(trustedMissingEvidenceDistribution)}
          </Descriptions.Item>
          {trustedTraceFailureSamples.length > 0 ? (
            <Descriptions.Item label="失败轨迹样本">
              <Space direction="vertical" size={2}>
                {trustedTraceFailureSamples.map((sample) => (
                  <Typography.Text key={sample}>{sample}</Typography.Text>
                ))}
              </Space>
            </Descriptions.Item>
          ) : null}
        </Descriptions>
        {semanticContext ? (
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="语义版本">{semanticContext.semantic_version}</Descriptions.Item>
            <Descriptions.Item label="语义治理">
              {semanticGovernanceLine || <Typography.Text type="secondary">暂无语义治理信号</Typography.Text>}
            </Descriptions.Item>
            <Descriptions.Item label="语义证据规模">
              {formatTrustedSemanticEvidenceCounts(trustedSemanticEvidenceCounts)}
            </Descriptions.Item>
            <Descriptions.Item label="命中指标">
              <RecordNameTags entries={metrics} fallback="暂无指标命中" />
            </Descriptions.Item>
            <Descriptions.Item label="指标口径">
              {metricDefinitionLines.length > 0 ? (
                <Space direction="vertical" size={2}>
                  {metricDefinitionLines.map((line) => (
                    <Typography.Text key={line}>{line}</Typography.Text>
                  ))}
                </Space>
              ) : (
                <Typography.Text type="secondary">暂无完整指标口径</Typography.Text>
              )}
            </Descriptions.Item>
            <Descriptions.Item label="指标权限">
              {metricPermissionLines.length > 0 ? (
                <Space direction="vertical" size={2}>
                  {metricPermissionLines.map((line) => (
                    <Typography.Text key={line}>{line}</Typography.Text>
                  ))}
                </Space>
              ) : (
                <Typography.Text type="secondary">暂无指标权限上下文</Typography.Text>
              )}
            </Descriptions.Item>
            <Descriptions.Item label="命中维度">
              <RecordNameTags entries={dimensions} fallback="暂无维度命中" />
            </Descriptions.Item>
            <Descriptions.Item label="时间规则">
              <RecordNameTags entries={timeRules} field="phrase" fallback="暂无时间规则" />
            </Descriptions.Item>
          </Descriptions>
        ) : null}
        {sqlGenerationProvenance.length > 0 ? (
          <Descriptions size="small" column={1} bordered title="SQL 生成证据">
            {sqlGenerationProvenance.map((entry) => (
              <Descriptions.Item key={entry.stepId} label={entry.stepId}>
                <Space wrap size={[4, 4]}>
                  <Tag>{entry.source}</Tag>
                  <Tag>{entry.owner}</Tag>
                  <Tag>{entry.compilerMode}</Tag>
                  {entry.dialect ? <Tag>{entry.dialect}</Tag> : null}
                  <Tag color={entry.fallback ? "gold" : "green"}>{formatFallbackRouteLabel(entry.fallback)}</Tag>
                  {entry.fallbackReason ? (
                    <Typography.Text type="secondary">{entry.fallbackReason}</Typography.Text>
                  ) : null}
                </Space>
              </Descriptions.Item>
            ))}
          </Descriptions>
        ) : null}
        {traceEvents.length > 0 ? <TraceEventsSummary events={traceEvents} /> : null}
        {blockedDecisions.length > 0 ? (
          <Space direction="vertical" size={8} style={{ width: "100%" }}>
            {blockedDecisions.map((decision, index) => (
              <Alert
                key={`${decision.policy}-${index}`}
                showIcon
                type="warning"
                message={formatSafetyDecisionTitle(decision)}
                description={<SafetyDecisionDescription decision={decision} />}
              />
            ))}
          </Space>
        ) : safetyDecisions.length > 0 ? (
          <Alert showIcon type="success" message="安全校验通过" description={safetyDecisions[0].reason} />
        ) : null}
        {(semanticContext?.schema_warnings?.length ?? 0) > 0 ? (
          <Space direction="vertical" size={4}>
            {(semanticContext?.schema_warnings ?? []).slice(0, 3).map((warning) => (
              <Typography.Text key={warning} type="warning">
                Schema：{warning}
              </Typography.Text>
            ))}
          </Space>
        ) : null}
      </Space>
    </Card>
  );
}

function extractSqlGenerationProvenanceSteps(session: QuerySession): SqlGenerationProvenanceEvidence[] {
  return (session.sql_draft?.steps ?? [])
    .map((step) => {
      const provenance = asRecord(step.derived_spec?.generation_provenance);
      if (!provenance) {
        return null;
      }
      const source = stringValue(provenance.source);
      const owner = stringValue(provenance.owner);
      const compilerMode = stringValue(provenance.compiler_mode);
      const dialect = stringValue(provenance.dialect);
      const fallbackReason = stringValue(provenance.fallback_reason);
      if (!source && !owner && !compilerMode && !dialect && !fallbackReason) {
        return null;
      }
      return {
        stepId: step.step_id,
        source: source || "来源未记录",
        owner: owner || "Owner 未记录",
        compilerMode: compilerMode || "编译模式未记录",
        dialect,
        fallback: provenance.fallback === true,
        fallbackReason,
      };
    })
    .filter((entry): entry is SqlGenerationProvenanceEvidence => Boolean(entry));
}

function TraceEventsSummary({ events }: { events: TraceEvent[] }) {
  const failedCount = events.filter((event) => event.status === "failed").length;
  const riskFlagCount = events.reduce((total, event) => total + (event.risk_flags?.length ?? 0), 0);

  return (
    <Space direction="vertical" size={8} style={{ width: "100%" }}>
      <Descriptions size="small" column={1} bordered title="Trace 事件摘要">
        <Descriptions.Item label="事件覆盖">
          {events.length} 条轨迹事件 / {failedCount} 个失败 / {riskFlagCount} 个风险标记
        </Descriptions.Item>
      </Descriptions>
      <Timeline
        items={events.slice(0, 8).map((event) => ({
          color: pipelineStageColor(event.status),
          children: <TraceEventTimelineItem event={event} />,
        }))}
      />
    </Space>
  );
}

function TraceEventTimelineItem({ event }: { event: TraceEvent }) {
  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Space wrap>
        <Tag color={pipelineStageColor(event.status)}>{formatPipelineStatusLabel(event.status)}</Tag>
        <Tag>{formatTraceStageLabel(event.stage)}</Tag>
        {event.module ? <Tag>{event.module}</Tag> : null}
        {event.duration_ms !== undefined && event.duration_ms !== null ? (
          <Typography.Text type="secondary">{Math.round(event.duration_ms)}ms</Typography.Text>
        ) : null}
      </Space>
      <Typography.Text>{event.user_summary ?? event.message ?? "Trace 事件已记录"}</Typography.Text>
      {(event.risk_flags?.length ?? 0) > 0 ? (
        <CompactRecordTags label="风险标记" entries={(event.risk_flags ?? []).slice(0, 4).map(formatRiskFlagEntry)} />
      ) : null}
      {(event.evidence_refs?.length ?? 0) > 0 ? (
        <Typography.Text type="secondary">证据引用：{event.evidence_refs?.length ?? 0} 条</Typography.Text>
      ) : null}
    </Space>
  );
}

function formatTraceStageLabel(stage: string) {
  if (stage === "understanding") {
    return "问题理解";
  }
  return formatPipelineStageLabel(stage);
}

function formatRiskFlagEntry(flag: Record<string, unknown>, index: number): [string, string] {
  const code = String(flag.code ?? `risk_${index + 1}`);
  const severity = String(flag.severity ?? "risk");
  return [code, severity];
}

function formatSemanticMetricDefinition(entry: Record<string, unknown>) {
  const name = String(entry.name ?? "").trim();
  const expression = String(entry.expression ?? "").trim();
  const sourceTable = String(entry.source_table ?? "").trim();
  const defaultTimeColumn = String(entry.default_time_column ?? "").trim();
  if (!name || !expression || !sourceTable || !defaultTimeColumn) {
    return "";
  }
  return `${name} = ${expression} · ${sourceTable} · ${defaultTimeColumn}`;
}

function formatSemanticGovernanceContext(context: {
  semantic_revision?: Record<string, unknown>;
  governance_signals?: Record<string, unknown>[];
}) {
  const revision = asRecord(context.semantic_revision);
  const revisionNumber = revision?.revision_number;
  const signals = context.governance_signals ?? [];
  const schemaWarningCount = signals.filter((signal) => signal.type === "schema_warning").length;
  const parts = [];
  if (revision?.is_versioned && revisionNumber !== undefined && revisionNumber !== null) {
    parts.push(`语义版本 ${String(revisionNumber)}`);
  }
  if (schemaWarningCount > 0) {
    parts.push(`Schema 告警 ${schemaWarningCount}`);
  }
  return parts.join("；");
}

function formatSemanticMetricPermissions(entry: Record<string, unknown>) {
  const name = String(entry.name ?? "").trim();
  const constraints = asRecord(entry.permission_constraints);
  if (!name || !constraints) {
    return "";
  }

  const rolePolicies = asRecordList(constraints.role_policies);
  const sensitiveFields = asRecordList(constraints.sensitive_fields);
  const roles = uniqueStrings(rolePolicies.map((policy) => String(policy.role ?? "").trim())).join("、");
  const sensitiveNames = sensitiveFields.map(formatSensitiveFieldConstraint).filter(Boolean).join("、");
  const parts = [];
  if (roles) {
    parts.push(`角色 ${roles}`);
  }
  if (sensitiveNames) {
    parts.push(`敏感字段 ${sensitiveNames}`);
  }
  return parts.length > 0 ? `${name}：${parts.join("；")}` : "";
}

function formatSensitiveFieldConstraint(field: Record<string, unknown>) {
  const name = String(field.field ?? "").trim();
  const access = String(field.access ?? "").trim();
  if (!name) {
    return "";
  }
  return access ? `${name}(${access})` : name;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function stringValue(value: unknown) {
  return String(value ?? "").trim();
}

function formatExecutionErrorType(value: unknown) {
  return stringValue(value) || "未记录";
}

function formatFallbackRouteLabel(usedFallback: boolean) {
  return usedFallback ? "已触发回退" : "未触发回退";
}

function formatRecordName(value: unknown) {
  return stringValue(value) || "未记录";
}

function formatSampleValue(value: unknown, fallback = "未记录") {
  return stringValue(value) || fallback;
}

function asRecordList(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value)
    ? value.map(asRecord).filter((item): item is Record<string, unknown> => Boolean(item))
    : [];
}

function uniqueStrings(values: string[]) {
  return Array.from(new Set(values.filter(Boolean)));
}

function RecordNameTags({
  entries,
  field = "name",
  fallback,
}: {
  entries: Record<string, unknown>[];
  field?: string;
  fallback: string;
}) {
  if (entries.length === 0) {
    return <Typography.Text type="secondary">{fallback}</Typography.Text>;
  }
  return (
    <Space wrap size={[4, 4]}>
      {entries.slice(0, 8).map((entry, index) => (
        <Tag key={`${formatRecordName(entry[field])}-${index}`}>{formatRecordName(entry[field])}</Tag>
      ))}
    </Space>
  );
}

function formatSafetyDecisionTitle(decision: SafetyDecision) {
  if (decision.policy === "sensitive_field") {
    return "敏感字段拦截";
  }
  if (decision.policy === "field_whitelist") {
    return "字段白名单拦截";
  }
  if (decision.policy === "readonly_query") {
    return "只读查询拦截";
  }
  return decision.decision === "block" ? "安全拦截" : "安全校验通过";
}

function SafetyDecisionDescription({ decision }: { decision: SafetyDecision }) {
  const blockedFieldLine = formatBlockedFields(decision.blocked_fields);
  const blockedStatement = formatBlockedStatement(decision.blocked_statement);
  return (
    <Space direction="vertical" size={4}>
      <Typography.Text>{decision.reason}</Typography.Text>
      {blockedFieldLine ? <Typography.Text type="secondary">拦截字段：{blockedFieldLine}</Typography.Text> : null}
      {blockedStatement ? <Typography.Text type="secondary">拦截语句：{blockedStatement}</Typography.Text> : null}
      {decision.remediation ? <Typography.Text type="secondary">{decision.remediation}</Typography.Text> : null}
    </Space>
  );
}

function formatBlockedStatement(statement: SafetyDecision["blocked_statement"]) {
  return String(statement ?? "").trim();
}

function formatBlockedFields(fields: SafetyDecision["blocked_fields"]) {
  if (!Array.isArray(fields) || fields.length === 0) {
    return "";
  }
  return fields
    .map((field) => {
      const table = String(field.table ?? "").trim();
      const name = String(field.field ?? "").trim();
      const access = String(field.access ?? "").trim();
      if (!name) {
        return "";
      }
      const qualifiedName = table ? `${table}.${name}` : name;
      return access ? `${qualifiedName}(${access})` : qualifiedName;
    })
    .filter(Boolean)
    .join("、");
}

interface OperationsFilterBarProps {
  children: ReactNode;
}

function OperationsFilterBar({ children }: OperationsFilterBarProps) {
  return (
    <div className="ops-filter-bar" style={{ marginBottom: 12 }}>
      {children}
    </div>
  );
}

interface ResultQualityCardProps {
  cardSize: CardSize;
  summary: ResultQualitySummary;
  reviewAction?: QuerySessionBriefing["next_actions"][number];
}

function ResultQualityCard({ cardSize, summary, reviewAction }: ResultQualityCardProps) {
  const visualization = summary.visualization;
  const insight = summary.insight;
  const chartTypeEntries = resultQualityCountEntries(visualization?.chartTypeCounts ?? {});
  const templateEntries = resultQualityCountEntries(visualization?.templateCounts ?? {});
  const insightSectionEntries = resultQualityCountEntries(insight?.sectionCounts ?? {});
  const warningCodes = Array.from(new Set(summary.warningCodes)).slice(0, 8);

  return (
    <Card size={cardSize} title="结果质量摘要" extra={summary.needsReview ? "需复核" : "稳定"}>
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Alert
          showIcon
          type={summary.needsReview ? "warning" : "success"}
          message={summary.needsReview ? "结果侧存在可复核信号" : "结果侧质量信号稳定"}
          description="这里汇总图表覆盖、可视化推荐、洞察证据和回退状态，用于判断结果展示是否值得信任。"
        />
        {reviewAction ? (
          <Alert
            showIcon
            type="warning"
            message={reviewAction.label}
            description={formatQueryWorkbenchDisplayText(reviewAction.reason)}
          />
        ) : null}
        <Descriptions size="small" column={1} bordered>
          {visualization ? (
            <>
              <Descriptions.Item label="图表覆盖">
                <Tag color={visualization.coverageStatus === "covered" ? "green" : "gold"}>
                  {formatResultQualityStatus(visualization.coverageStatus)}
                </Tag>
                {visualization.chartCount} 图 / {visualization.nonEmptyDatasetCount} 非空数据集
              </Descriptions.Item>
              <Descriptions.Item label="空数据集">{visualization.emptyDatasetCount}</Descriptions.Item>
              <Descriptions.Item label="推荐候选">{visualization.candidateChartCount}</Descriptions.Item>
              <Descriptions.Item label="交互 / 高亮">
                {visualization.interactiveChartCount} / {visualization.highlightedChartCount}
              </Descriptions.Item>
              <Descriptions.Item label="数据集引用漂移">{visualization.chartDatasetRefDriftCount}</Descriptions.Item>
              <Descriptions.Item label="字段绑定漂移">{visualization.bindingFieldDriftCount}</Descriptions.Item>
              <Descriptions.Item label="图表契约异常">{visualization.optionContractViolationCount}</Descriptions.Item>
              <Descriptions.Item label="偏好上下文">
                <Tag color={visualization.preferenceContextAvailable ? "green" : "default"}>
                  {visualization.preferenceContextAvailable ? "已使用" : "未使用"}
                </Tag>
              </Descriptions.Item>
            </>
          ) : null}
          {insight ? (
            <>
              <Descriptions.Item label="洞察证据">
                <Tag color={insight.coverageStatus === "supported" ? "green" : "gold"}>
                  {formatResultQualityStatus(insight.coverageStatus)}
                </Tag>
                {insight.statementCount} 句 / {insight.evidenceRefCount} 证据引用
              </Descriptions.Item>
              <Descriptions.Item label="可行动建议">
                {insight.actionableSuggestionCount} / {insight.suggestionCount}
              </Descriptions.Item>
              <Descriptions.Item label="不可行动建议">{insight.nonActionableSuggestionCount} 条</Descriptions.Item>
              <Descriptions.Item label="建议可行动率">
                {Math.round(insight.suggestionActionabilityCoverage * 100)}%
              </Descriptions.Item>
              <Descriptions.Item label="可执行洞察项">{insight.actionableCount}</Descriptions.Item>
              <Descriptions.Item label="洞察引用漂移">{insight.evidenceRefDriftCount}</Descriptions.Item>
              <Descriptions.Item label="字段引用漂移">{insight.evidenceFieldRefDriftCount}</Descriptions.Item>
              <Descriptions.Item label="平均置信度">{insight.averageConfidence.toFixed(2)}</Descriptions.Item>
              <Descriptions.Item label="洞察回退">
                <Tag color={insight.usedFallback ? "gold" : "green"}>{insight.usedFallback ? "已触发" : "未触发"}</Tag>
              </Descriptions.Item>
            </>
          ) : null}
        </Descriptions>
        {chartTypeEntries.length > 0 ? <CompactRecordTags label="图表类型" entries={chartTypeEntries} /> : null}
        {templateEntries.length > 0 ? <CompactRecordTags label="图表模板" entries={templateEntries} /> : null}
        {insightSectionEntries.length > 0 ? (
          <CompactRecordTags label="洞察分区" entries={insightSectionEntries} />
        ) : null}
        {visualization?.uncoveredDatasetIds.length ? (
          <Typography.Text type="warning">
            未覆盖数据集：{visualization.uncoveredDatasetIds.slice(0, 5).join(" / ")}
          </Typography.Text>
        ) : null}
        {visualization?.chartDatasetRefDriftSamples.length ? (
          <Typography.Text type="warning">
            数据集引用漂移：
            {visualization.chartDatasetRefDriftSamples
              .slice(0, 3)
              .map((sample) => `${formatSampleValue(sample.chart_title, "未命名图表")}:${formatSampleValue(sample.dataset_step_id)}`)
              .join(" / ")}
          </Typography.Text>
        ) : null}
        {visualization?.bindingFieldDriftSamples.length ? (
          <Typography.Text type="warning">
            字段漂移：
            {visualization.bindingFieldDriftSamples
              .slice(0, 3)
              .map(
                (sample) =>
                  `${formatSampleValue(sample.chart_title, "未命名图表")}:${formatSampleValue(sample.binding_key, "字段绑定")}=${formatSampleValue(sample.field)}`,
              )
              .join(" / ")}
          </Typography.Text>
        ) : null}
        {visualization?.optionContractViolationSamples.length ? (
          <Typography.Text type="warning">
            图表契约：
            {visualization.optionContractViolationSamples
              .slice(0, 3)
              .map((sample) => `${formatSampleValue(sample.chart_title, "未命名图表")}:${formatSampleValue(sample.reason)}`)
              .join(" / ")}
          </Typography.Text>
        ) : null}
        {insight?.evidenceRefDriftSamples.length ? (
          <Typography.Text type="warning">
            引用漂移：
            {insight.evidenceRefDriftSamples
              .slice(0, 3)
              .map((sample) => `${formatSampleValue(sample.section, "洞察")}:${formatSampleValue(sample.reference)}`)
              .join(" / ")}
          </Typography.Text>
        ) : null}
        {insight?.evidenceFieldRefDriftSamples.length ? (
          <Typography.Text type="warning">
            字段引用漂移：
            {insight.evidenceFieldRefDriftSamples
              .slice(0, 3)
              .map((sample) => `${formatSampleValue(sample.section, "洞察")}:${formatSampleValue(sample.reference)}`)
              .join(" / ")}
          </Typography.Text>
        ) : null}
        {warningCodes.length > 0 ? (
          <Space wrap size={[4, 4]}>
            <Typography.Text type="secondary">质量告警</Typography.Text>
            {warningCodes.map((code) => (
              <Tag key={`result-quality-${code}`} color="gold">
                {formatResultQualityWarning(code)}
              </Tag>
            ))}
          </Space>
        ) : null}
      </Space>
    </Card>
  );
}

interface GroundingEvidenceCardProps {
  cardSize: CardSize;
  summary: GroundingEvidenceSummary;
}

function GroundingEvidenceCard({ cardSize, summary }: GroundingEvidenceCardProps) {
  const scopeEntries = groundingCountEntries(summary.scopeCounts, formatGroundingScopeLabel);
  const statusEntries = groundingCountEntries(summary.statusCounts, formatGroundingStatusLabel);

  return (
    <Card size={cardSize} title="语义定位证据摘要" extra={`${summary.totalCount} 条证据`}>
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        <Alert
          showIcon
          type={summary.trimmed || !summary.requiredTablesPreserved ? "warning" : "success"}
          message={summary.trimmed ? "语义定位上下文发生裁剪" : "语义定位证据链已记录"}
          description={
            summary.requiredTablesPreserved
              ? "语义对象、角色范围、敏感字段和关联路径已汇总为统一证据摘要。"
              : "部分必选表未能完整保留，后续规划或 SQL 生成可能存在上下文缺口。"
          }
        />
        <Descriptions size="small" column={1} bordered>
          <Descriptions.Item label="证据总数">{summary.totalCount}</Descriptions.Item>
          <Descriptions.Item label="敏感字段命中">{summary.sensitiveFieldCount}</Descriptions.Item>
          <Descriptions.Item label="角色范围过滤">
            已应用 {summary.roleScopeAppliedFilterCount} / 跳过 {summary.roleScopeSkippedFilterCount}
          </Descriptions.Item>
          <Descriptions.Item label="关联路径候选">{summary.joinPathCount}</Descriptions.Item>
          <Descriptions.Item label="必选表保留">
            <Tag color={summary.requiredTablesPreserved ? "green" : "red"}>
              {summary.requiredTablesPreserved ? "完整" : "存在缺口"}
            </Tag>
          </Descriptions.Item>
        </Descriptions>
        {scopeEntries.length > 0 ? <CompactRecordTags label="证据范围" entries={scopeEntries} /> : null}
        {statusEntries.length > 0 ? <CompactRecordTags label="证据状态" entries={statusEntries} /> : null}
      </Space>
    </Card>
  );
}

interface RepairAttemptTimelineItemProps {
  attempt: NonNullable<QuerySession["repair_attempts"]>[number];
  formatRepairCategory: (category?: string) => string;
}

function RepairAttemptTimelineItem({ attempt, formatRepairCategory }: RepairAttemptTimelineItemProps) {
  const taxonomyEntries = repairTaxonomyEntries(attempt.repair_taxonomy);

  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Space wrap>
        <Tag color={attempt.status === "succeeded" ? "green" : attempt.status === "failed" ? "red" : "default"}>
          {formatPipelineStatusLabel(attempt.status)}
        </Tag>
        {attempt.trigger ? <Tag>{attempt.trigger === "preflight" ? "审批前" : "执行期"}</Tag> : null}
        {(attempt.categories ?? []).map((category) => (
          <Tag key={`${attempt.timestamp}-${category}`}>{formatRepairCategory(category)}</Tag>
        ))}
      </Space>
      <Typography.Text>{attempt.strategy ?? attempt.reason ?? attempt.message ?? "自动修复"}</Typography.Text>
      {taxonomyEntries.length > 0 ? <CompactRecordTags label="修复分类" entries={taxonomyEntries} /> : null}
      <Typography.Text type="secondary">{attempt.timestamp}</Typography.Text>
    </Space>
  );
}

interface ArbitrationRejectionTimelineItemProps {
  event: ArbitrationRejectionEvent;
}

function ArbitrationRejectionTimelineItem({ event }: ArbitrationRejectionTimelineItemProps) {
  return (
    <Space direction="vertical" size={6} style={{ width: "100%" }}>
      <Space wrap>
        <Tag color="gold">{formatArbitrationSlotLabel(event.slot)}</Tag>
        <Tag>{formatArbitrationRejectionReason(event.reason)}</Tag>
        {event.action ? <Tag>{event.action}</Tag> : null}
        {event.decisionSource ? <Tag>{event.decisionSource}</Tag> : null}
        {event.resolutionCode ? <Tag>{event.resolutionCode}</Tag> : null}
      </Space>
      {event.message ? <Typography.Text>{event.message}</Typography.Text> : null}
    </Space>
  );
}

interface PipelineStageTimelineItemProps {
  event: PipelineStagePayload;
  index: number;
}

function PipelineStageTimelineItem({ event, index }: PipelineStageTimelineItemProps) {
  const summaryEntries = compactRecordEntries(event.summary);
  const metricEntries = compactRecordEntries(event.metrics);
  const guardCodes = pipelineStageGuardCodes(event);
  const repairStrategies = pipelineStageRepairStrategies(event);

  return (
    <Space direction="vertical" size={6} style={{ width: "100%" }}>
      <Space wrap>
        <Tag color={pipelineStageColor(event.status)}>{formatPipelineStatusLabel(event.status)}</Tag>
        <Tag>{formatPipelineStageLabel(event.stage)}</Tag>
        {event.module ? <Tag>{event.module}</Tag> : null}
        <Typography.Text type="secondary">{event.timestamp ?? `#${index + 1}`}</Typography.Text>
      </Space>
      {event.message ? <Typography.Text>{event.message}</Typography.Text> : null}
      {summaryEntries.length > 0 ? <CompactRecordTags label="摘要" entries={summaryEntries} /> : null}
      {metricEntries.length > 0 ? <CompactRecordTags label="指标" entries={metricEntries} /> : null}
      {event.warnings.length > 0 ? (
        <Typography.Text type="warning">警告：{event.warnings.slice(0, 3).join("；")}</Typography.Text>
      ) : null}
      {guardCodes.length > 0 ? (
        <Typography.Text type="secondary">防护：{guardCodes.slice(0, 4).join(" / ")}</Typography.Text>
      ) : null}
      {repairStrategies.length > 0 ? (
        <Typography.Text type="secondary">修复：{repairStrategies.slice(0, 3).join(" / ")}</Typography.Text>
      ) : null}
    </Space>
  );
}

interface CompactRecordTagsProps {
  label: string;
  entries: Array<[string, string]>;
}

function CompactRecordTags({ label, entries }: CompactRecordTagsProps) {
  return (
    <Space wrap size={[4, 4]}>
      <Typography.Text type="secondary">{label}</Typography.Text>
      {entries.map(([key, value]) => (
        <Tag key={`${label}-${key}`}>
          {key}: {value}
        </Tag>
      ))}
    </Space>
  );
}
