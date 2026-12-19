import type {
  AccessControlBriefing,
  AccessControlHandoff,
  AccessControlSummary,
  AlertRecord,
  AlertStatus,
  AuthSession,
  AuditEntityType,
  BackgroundTask,
  CorrectionRepositoryList,
  AuditLog,
  DatasourceProfile,
  Datasource,
  DatasourceUpdate,
  DeliveryCenterBriefing,
  DeliveryCenterHandoff,
  DeliveryCenterSummary,
  DemoBootstrapResponse,
  MonitorRule,
  MonitorRuleUpdate,
  MonitorRunRecord,
  MonitorRunTaskResponse,
  QuerySession,
  QuerySessionApprovalTaskResponse,
  QuerySessionBriefing,
  QuerySessionClose,
  QuerySessionHandoff,
  QuerySessionFeedback,
  QuerySuggestionResponse,
  SemanticConfig,
  SemanticBootstrap,
  SemanticRevisionDetail,
  SemanticRevisionList,
  SemanticSuggestion,
  LocalLLMStatus,
  LLMRuntimeConfig,
  RuntimeFeedbackBriefing,
  RuntimeFeedbackDashboard,
  RuntimeFeedbackHandoff,
  RuntimeFeedbackTrainingPack,
  SystemRuntimeBriefing,
  SystemRuntimeHandoff,
  TaskCenterBriefing,
  TaskCenterHandoff,
  TaskCenterSummary,
  TrainingOpsBriefing,
  TrainingOpsHandoff,
  TrainingOpsSummary,
  UserRole,
} from "../types/api";

import { apiDownloadBlob, apiRequest, getApiBaseUrl } from "./httpClient";

export function getSessionEventsUrl(sessionId: string): string {
  const base = getApiBaseUrl();
  const url = new URL(`${base}/query-sessions/${sessionId}/events`);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  return url.toString();
}

export function getAuthSession(): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/session");
}

export function createDemoSession(payload?: { user_id?: string; user_role?: UserRole }): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/demo-sessions", {
    method: "POST",
    body: JSON.stringify(payload ?? {}),
  });
}

export function clearAuthSession(): Promise<AuthSession> {
  return apiRequest<AuthSession>("/auth/session", {
    method: "DELETE",
  });
}

export function listDatasources(): Promise<Datasource[]> {
  return apiRequest<Datasource[]>("/datasources");
}

export function createDatasource(payload: Record<string, unknown>): Promise<Datasource> {
  return apiRequest<Datasource>("/datasources", { method: "POST", body: JSON.stringify(payload) });
}

export function updateDatasource(datasourceId: string, payload: DatasourceUpdate): Promise<Datasource> {
  return apiRequest<Datasource>(`/datasources/${datasourceId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function archiveDatasource(datasourceId: string): Promise<Datasource> {
  return apiRequest<Datasource>(`/datasources/${datasourceId}`, { method: "DELETE" });
}

export function createDemoEnterpriseBootstrapRun(forceRebuild = true): Promise<DemoBootstrapResponse> {
  return apiRequest<DemoBootstrapResponse>("/datasources/demo-enterprise-bootstrap-runs", {
    method: "POST",
    body: JSON.stringify({ force_rebuild: forceRebuild }),
  });
}

export function createDatasourceSchemaSyncRun(datasourceId: string): Promise<Record<string, unknown>> {
  return apiRequest<Record<string, unknown>>(
    `/datasources/${datasourceId}/schema-sync-runs`,
    { method: "POST" }
  );
}

export function getDatasourceProfile(datasourceId: string): Promise<DatasourceProfile> {
  return apiRequest<DatasourceProfile>(`/datasources/${datasourceId}/profile`);
}

export function getSemanticConfig(datasourceId: string): Promise<{ datasource_id: string; config: SemanticConfig }> {
  return apiRequest<{ datasource_id: string; config: SemanticConfig }>(`/semantic-models/${datasourceId}`);
}

export function deleteSemanticConfig(datasourceId: string): Promise<void> {
  return apiRequest<void>(`/semantic-models/${datasourceId}`, { method: "DELETE" });
}

export function saveSemanticConfig(payload: { datasource_id: string; config: SemanticConfig }) {
  return apiRequest<{ datasource_id: string; config: SemanticConfig }>(`/semantic-models/${payload.datasource_id}`, {
    method: "PUT",
    body: JSON.stringify({ config: payload.config }),
  });
}

export function getSemanticSuggestions(datasourceId: string): Promise<SemanticSuggestion> {
  return apiRequest<SemanticSuggestion>(`/semantic-models/${datasourceId}/suggestions`);
}

export function listSemanticRevisions(datasourceId: string): Promise<SemanticRevisionList> {
  return apiRequest<SemanticRevisionList>(`/semantic-models/${datasourceId}/revisions`);
}

export function getSemanticRevision(datasourceId: string, revisionId: string): Promise<SemanticRevisionDetail> {
  return apiRequest<SemanticRevisionDetail>(`/semantic-models/${datasourceId}/revisions/${revisionId}`);
}

export function restoreSemanticRevision(datasourceId: string, revisionId: string) {
  return apiRequest<{ datasource_id: string; config: SemanticConfig }>(
    `/semantic-models/${datasourceId}/revisions/${revisionId}/restorations`,
    { method: "POST" }
  );
}

export function createSemanticBootstrapDraft(
  datasourceId: string,
  payload: { industry_template?: string | null; dictionary_text?: string | null }
): Promise<SemanticBootstrap> {
  return apiRequest<SemanticBootstrap>(`/semantic-models/${datasourceId}/bootstrap-drafts`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function listSessions(params?: {
  q?: string;
  datasourceId?: string;
  status?: string;
}): Promise<QuerySession[]> {
  const query = new URLSearchParams();
  if (params?.q) {
    query.set("q", params.q);
  }
  if (params?.datasourceId) {
    query.set("datasource_id", params.datasourceId);
  }
  if (params?.status) {
    query.set("status", params.status);
  }
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiRequest<QuerySession[]>(`/query-sessions${suffix}`);
}

export function createSession(payload: { datasource_id: string; question: string }) {
  return apiRequest<QuerySession>("/query-sessions", { method: "POST", body: JSON.stringify(payload) });
}

export function getQuerySuggestions(params?: {
  datasourceId?: string;
  q?: string;
  limit?: number;
}): Promise<QuerySuggestionResponse> {
  const query = new URLSearchParams();
  if (params?.datasourceId) {
    query.set("datasource_id", params.datasourceId);
  }
  if (params?.q) {
    query.set("q", params.q);
  }
  if (params?.limit) {
    query.set("limit", String(params.limit));
  }
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiRequest<QuerySuggestionResponse>(`/query-sessions/suggestions${suffix}`);
}

export function createFollowUpSession(
  sessionId: string,
  payload: {
    question: string;
    focus_dimension?: string;
    focus_value?: string;
    target_dimension?: string;
    inherit_time_range?: boolean;
  }
) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}/follow-up-sessions`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function resumeSession(sessionId: string) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}/resumptions`, { method: "POST" });
}

export function clarifySession(sessionId: string, answers: Record<string, string>, expectedVersion?: number) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}/clarification-responses`, {
    method: "POST",
    body: JSON.stringify({ answers, expected_version: expectedVersion }),
  });
}

export function approveSession(sessionId: string, approved: boolean, expectedVersion?: number) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}/approval-decisions`, {
    method: "POST",
    body: JSON.stringify({ approved, expected_version: expectedVersion }),
  });
}

export function closeSession(sessionId: string, payload: QuerySessionClose = {}) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}/closures`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createSessionApprovalTask(
  sessionId: string,
  approved: boolean,
  expectedVersion?: number
) {
  return apiRequest<QuerySessionApprovalTaskResponse>(`/query-sessions/${sessionId}/approval-tasks`, {
    method: "POST",
    body: JSON.stringify({ approved, expected_version: expectedVersion }),
  });
}

export function getSession(sessionId: string) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}`);
}

export function archiveSession(sessionId: string) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}`, { method: "DELETE" });
}

export function getSessionResult(sessionId: string) {
  return apiRequest<QuerySession>(`/query-sessions/${sessionId}/result`);
}

export function getSessionBriefing(sessionId: string) {
  return apiRequest<QuerySessionBriefing>(`/query-sessions/${sessionId}/briefing`);
}

export function getSessionHandoff(sessionId: string) {
  return apiRequest<QuerySessionHandoff>(`/query-sessions/${sessionId}/handoff`);
}

export function listSessionFeedback(sessionId: string) {
  return apiRequest<QuerySessionFeedback[]>(`/query-sessions/${sessionId}/feedback`);
}

export function submitSessionFeedback(
  sessionId: string,
  payload: {
    feedback_type: string;
    helpful: boolean;
    rating?: number | null;
    comment?: string | null;
    tags?: string[];
    ui_context?: Record<string, unknown>;
  }
) {
  return apiRequest<QuerySessionFeedback>(`/query-sessions/${sessionId}/feedback`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function downloadSessionReportHtml(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/html`);
}

export async function downloadSessionReportPdf(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/pdf`);
}

export async function downloadSessionEvidenceJson(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/evidence`);
}

export async function downloadSessionBriefingMarkdown(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/briefing.md`);
}

export async function downloadSessionHandoffMarkdown(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/handoff.md`);
}

export async function downloadSessionHandoffJson(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/handoff`);
}

export async function downloadSessionShareMarkdown(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/share.md`);
}

export async function downloadSessionArchiveManifestJson(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/archive-manifest`);
}

export async function downloadSessionArchiveZip(sessionId: string): Promise<Blob> {
  return apiDownloadBlob(`/query-sessions/${sessionId}/export/archive.zip`);
}

export function listMonitorRules(datasourceId?: string) {
  const suffix = datasourceId ? `?datasource_id=${encodeURIComponent(datasourceId)}` : "";
  return apiRequest<MonitorRule[]>(`/monitor-rules${suffix}`);
}

export function createMonitorRule(payload: Record<string, unknown>) {
  return apiRequest<MonitorRule>("/monitor-rules", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateMonitorRule(ruleId: string, payload: MonitorRuleUpdate) {
  return apiRequest<MonitorRule>(`/monitor-rules/${ruleId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function archiveMonitorRule(ruleId: string) {
  return apiRequest<MonitorRule>(`/monitor-rules/${ruleId}`, { method: "DELETE" });
}

export function createMonitorRuleRun(ruleId: string) {
  return apiRequest<{ rule: MonitorRule; run_record: MonitorRunRecord; generated_alerts: AlertRecord[] }>(
    `/monitor-rules/${ruleId}/runs`,
    { method: "POST" }
  );
}

export function createMonitorRuleRunTask(ruleId: string) {
  return apiRequest<MonitorRunTaskResponse>(`/monitor-rules/${ruleId}/run-tasks`, {
    method: "POST",
  });
}

export function listMonitorRuns(ruleId: string) {
  return apiRequest<MonitorRunRecord[]>(`/monitor-rules/${ruleId}/runs`);
}

export function listAlerts(datasourceId?: string, status?: string) {
  const query = new URLSearchParams();
  if (datasourceId) {
    query.set("datasource_id", datasourceId);
  }
  if (status) {
    query.set("status", status);
  }
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiRequest<AlertRecord[]>(`/alerts${suffix}`);
}

export function updateAlertStatus(
  alertId: string,
  status: Extract<AlertStatus, "acknowledged" | "closed">,
  note?: string
) {
  return apiRequest<AlertRecord>(`/alerts/${alertId}/status`, {
    method: "PUT",
    body: JSON.stringify({ status, note }),
  });
}

export function listAuditLogs(params?: {
  datasourceId?: string;
  entityType?: AuditEntityType;
  actorRole?: UserRole;
  limit?: number;
}) {
  const query = new URLSearchParams();
  if (params?.datasourceId) {
    query.set("datasource_id", params.datasourceId);
  }
  if (params?.entityType) {
    query.set("entity_type", params.entityType);
  }
  if (params?.actorRole) {
    query.set("actor_role", params.actorRole);
  }
  if (params?.limit) {
    query.set("limit", String(params.limit));
  }
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiRequest<AuditLog[]>(`/audit/logs${suffix}`);
}

export function getLocalLLMStatus(): Promise<LocalLLMStatus> {
  return apiRequest<LocalLLMStatus>("/local-llm/status");
}

export function getLLMRuntimeConfig(): Promise<LLMRuntimeConfig> {
  return apiRequest<LLMRuntimeConfig>("/local-llm/runtime-config");
}

export function getSystemRuntimeBriefing(): Promise<SystemRuntimeBriefing> {
  return apiRequest<SystemRuntimeBriefing>("/system-runtime/briefing");
}

export function getSystemRuntimeHandoff(): Promise<SystemRuntimeHandoff> {
  return apiRequest<SystemRuntimeHandoff>("/system-runtime/handoff");
}

export function getCorrectionRepository(params?: { datasourceId?: string; limit?: number }): Promise<CorrectionRepositoryList> {
  const query = new URLSearchParams();
  if (params?.datasourceId) {
    query.set("datasource_id", params.datasourceId);
  }
  if (params?.limit) {
    query.set("limit", String(params.limit));
  }
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiRequest<CorrectionRepositoryList>(`/system-runtime/correction-repository${suffix}`);
}

export function getDeliveryCenterSummary(): Promise<DeliveryCenterSummary> {
  return apiRequest<DeliveryCenterSummary>("/delivery-center/summary");
}

export function createDeliveryCenterRefreshRun(): Promise<DeliveryCenterSummary> {
  return apiRequest<DeliveryCenterSummary>("/delivery-center/refresh-runs", {
    method: "POST",
  });
}

export function getDeliveryCenterBriefing(): Promise<DeliveryCenterBriefing> {
  return apiRequest<DeliveryCenterBriefing>("/delivery-center/briefing");
}

export function getDeliveryCenterHandoff(): Promise<DeliveryCenterHandoff> {
  return apiRequest<DeliveryCenterHandoff>("/delivery-center/handoff");
}

export async function downloadDeliveryCenterBriefingMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/delivery-center/export/briefing.md");
}

export async function downloadDeliveryCenterHandoffMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/delivery-center/export/handoff.md");
}

export async function downloadDeliveryCenterHandoffJson(): Promise<Blob> {
  return apiDownloadBlob("/delivery-center/export/handoff");
}

export async function downloadDeliveryCenterShareMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/delivery-center/export/share.md");
}

export async function downloadDeliveryCenterArchiveManifestJson(): Promise<Blob> {
  return apiDownloadBlob("/delivery-center/export/archive-manifest");
}

export async function downloadDeliveryCenterArchiveZip(): Promise<Blob> {
  return apiDownloadBlob("/delivery-center/export/archive.zip");
}

export function getAccessControlSummary(): Promise<AccessControlSummary> {
  return apiRequest<AccessControlSummary>("/access-control/summary");
}

export function getAccessControlBriefing(): Promise<AccessControlBriefing> {
  return apiRequest<AccessControlBriefing>("/access-control/briefing");
}

export function getAccessControlHandoff(): Promise<AccessControlHandoff> {
  return apiRequest<AccessControlHandoff>("/access-control/handoff");
}

export function listBackgroundTasks(params?: {
  status?: string;
  taskType?: string;
  submittedByRole?: UserRole;
  limit?: number;
}): Promise<BackgroundTask[]> {
  const query = new URLSearchParams();
  if (params?.status) {
    query.set("status", params.status);
  }
  if (params?.taskType) {
    query.set("task_type", params.taskType);
  }
  if (params?.submittedByRole) {
    query.set("submitted_by_role", params.submittedByRole);
  }
  if (params?.limit) {
    query.set("limit", String(params.limit));
  }
  const suffix = query.size ? `?${query.toString()}` : "";
  return apiRequest<BackgroundTask[]>(`/tasks${suffix}`);
}

export function getTaskCenterSummary(): Promise<TaskCenterSummary> {
  return apiRequest<TaskCenterSummary>("/tasks/summary");
}

export function getTaskCenterBriefing(): Promise<TaskCenterBriefing> {
  return apiRequest<TaskCenterBriefing>("/tasks/briefing");
}

export function getTaskCenterHandoff(): Promise<TaskCenterHandoff> {
  return apiRequest<TaskCenterHandoff>("/tasks/handoff");
}

export async function downloadTaskCenterBriefingMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/tasks/export/briefing.md");
}

export async function downloadTaskCenterHandoffMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/tasks/export/handoff.md");
}

export async function downloadTaskCenterHandoffJson(): Promise<Blob> {
  return apiDownloadBlob("/tasks/export/handoff");
}

export async function downloadTaskCenterShareMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/tasks/export/share.md");
}

export async function downloadTaskCenterArchiveManifestJson(): Promise<Blob> {
  return apiDownloadBlob("/tasks/export/archive-manifest");
}

export async function downloadTaskCenterArchiveZip(): Promise<Blob> {
  return apiDownloadBlob("/tasks/export/archive.zip");
}

export async function downloadAccessControlBriefingMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/access-control/export/briefing.md");
}

export async function downloadAccessControlHandoffMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/access-control/export/handoff.md");
}

export async function downloadAccessControlHandoffJson(): Promise<Blob> {
  return apiDownloadBlob("/access-control/export/handoff");
}

export async function downloadAccessControlShareMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/access-control/export/share.md");
}

export async function downloadAccessControlArchiveManifestJson(): Promise<Blob> {
  return apiDownloadBlob("/access-control/export/archive-manifest");
}

export async function downloadAccessControlArchiveZip(): Promise<Blob> {
  return apiDownloadBlob("/access-control/export/archive.zip");
}

export async function downloadSystemRuntimeBriefingMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/briefing.md");
}

export async function downloadSystemRuntimeHandoffMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/handoff.md");
}

export async function downloadSystemRuntimeHandoffJson(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/handoff");
}

export async function downloadSystemRuntimeShareMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/share.md");
}

export async function downloadSystemRuntimeArchiveManifestJson(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/archive-manifest");
}

export async function downloadSystemRuntimeStartupGuide(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/startup-guide.md");
}

export async function downloadSystemRuntimeArchiveZip(): Promise<Blob> {
  return apiDownloadBlob("/system-runtime/export/archive.zip");
}

export function updateLLMRuntimeConfig(backendMode: string): Promise<LLMRuntimeConfig> {
  return apiRequest<LLMRuntimeConfig>("/local-llm/runtime-config", {
    method: "PUT",
    body: JSON.stringify({ backend_mode: backendMode }),
  });
}

export function getRuntimeFeedbackDashboard(): Promise<RuntimeFeedbackDashboard> {
  return apiRequest<RuntimeFeedbackDashboard>("/runtime-feedback/dashboard");
}

export function getRuntimeFeedbackTrainingPack(): Promise<RuntimeFeedbackTrainingPack> {
  return apiRequest<RuntimeFeedbackTrainingPack>("/runtime-feedback/training-pack");
}

export function getRuntimeFeedbackBriefing(): Promise<RuntimeFeedbackBriefing> {
  return apiRequest<RuntimeFeedbackBriefing>("/runtime-feedback/briefing");
}

export function getRuntimeFeedbackHandoff(): Promise<RuntimeFeedbackHandoff> {
  return apiRequest<RuntimeFeedbackHandoff>("/runtime-feedback/handoff");
}

export function createRuntimeFeedbackRefreshRun(): Promise<RuntimeFeedbackDashboard> {
  return apiRequest<RuntimeFeedbackDashboard>("/runtime-feedback/refresh-runs", {
    method: "POST",
  });
}

export async function downloadRuntimeFeedbackBriefingMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/runtime-feedback/export/briefing.md");
}

export async function downloadRuntimeFeedbackHandoffMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/runtime-feedback/export/handoff.md");
}

export async function downloadRuntimeFeedbackHandoffJson(): Promise<Blob> {
  return apiDownloadBlob("/runtime-feedback/export/handoff");
}

export async function downloadRuntimeFeedbackShareMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/runtime-feedback/export/share.md");
}

export async function downloadRuntimeFeedbackArchiveManifestJson(): Promise<Blob> {
  return apiDownloadBlob("/runtime-feedback/export/archive-manifest");
}

export async function downloadRuntimeFeedbackArchiveZip(): Promise<Blob> {
  return apiDownloadBlob("/runtime-feedback/export/archive.zip");
}

export async function downloadRuntimeFeedbackArtifact(artifactKey: string): Promise<Blob> {
  const normalizedArtifactKey = artifactKey.trim();
  if (!normalizedArtifactKey) {
    throw new Error("运行反馈产物 key 不能为空");
  }
  return apiDownloadBlob(`/runtime-feedback/export/${encodeURIComponent(normalizedArtifactKey)}`);
}

export function getTrainingOpsSummary(): Promise<TrainingOpsSummary> {
  return apiRequest<TrainingOpsSummary>("/training-ops/summary");
}

export function getTrainingOpsBriefing(): Promise<TrainingOpsBriefing> {
  return apiRequest<TrainingOpsBriefing>("/training-ops/briefing");
}

export function getTrainingOpsHandoff(): Promise<TrainingOpsHandoff> {
  return apiRequest<TrainingOpsHandoff>("/training-ops/handoff");
}

export function createTrainingOpsRefreshRun(): Promise<TrainingOpsSummary> {
  return apiRequest<TrainingOpsSummary>("/training-ops/refresh-runs", {
    method: "POST",
  });
}

export function createTrainingOpsOfflineRefreshRun(): Promise<TrainingOpsSummary> {
  return apiRequest<TrainingOpsSummary>("/training-ops/offline-refresh-runs", {
    method: "POST",
  });
}

export function normalizeApiDownloadPath(path: string): string {
  const trimmed = path.trim();
  if (!trimmed) {
    throw new Error("下载路径不能为空");
  }

  const apiBase = getApiBaseUrl();
  const apiBaseUrl = new URL(apiBase);
  let candidate = trimmed;
  if (candidate.startsWith("http://") || candidate.startsWith("https://")) {
    const url = new URL(candidate);
    if (url.origin !== apiBaseUrl.origin) {
      throw new Error("下载链接必须指向当前 API 服务");
    }
    candidate = `${url.pathname}${url.search}`;
  }

  const apiBasePath = apiBaseUrl.pathname.replace(/\/$/, "");
  const normalized = candidate.startsWith(`${apiBasePath}/`)
    ? candidate.slice(apiBasePath.length)
    : candidate;
  if (!normalized.startsWith("/")) {
    throw new Error("下载路径必须使用绝对业务路径");
  }
  return normalized;
}

export async function downloadTrainingOpsReport(path: string): Promise<Blob> {
  return apiDownloadBlob(normalizeApiDownloadPath(path));
}

export async function downloadTrainingOpsReportsArchive(): Promise<Blob> {
  return apiDownloadBlob("/training-ops/export/archive.zip");
}

export async function downloadTrainingOpsBriefingMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/training-ops/export/briefing.md");
}

export async function downloadTrainingOpsHandoffMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/training-ops/export/handoff.md");
}

export async function downloadTrainingOpsHandoffJson(): Promise<Blob> {
  return apiDownloadBlob("/training-ops/export/handoff");
}

export async function downloadTrainingOpsShareMarkdown(): Promise<Blob> {
  return apiDownloadBlob("/training-ops/export/share.md");
}

export async function downloadTrainingOpsArchiveManifestJson(): Promise<Blob> {
  return apiDownloadBlob("/training-ops/export/archive-manifest");
}

export function getBackgroundTask(taskId: string): Promise<BackgroundTask> {
  return apiRequest<BackgroundTask>(`/tasks/${taskId}`);
}
