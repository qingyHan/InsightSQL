/**
 * 查询会话、执行结果、图表与异步任务等类型（从 `api.ts` 拆出）。
 * 依赖：`./common`、`./filters`；不反向依赖 `api.ts`。
 */

import type { AuditEntityType, QueryStatus, UserRole } from "./common";
import type { FilterCondition, FilterOperator } from "./filters";

export interface ClarificationQuestion {
  key: string;
  question: string;
  options: string[];
  required: boolean;
}

export interface StructuredQueryRequest {
  ir_version: string;
  intent_type: string;
  source_question?: string | null;
  business_object?: string | null;
  metrics?: string[];
  dimensions?: string[];
  time_range?: Record<string, string> | null;
  filters?: FilterCondition[];
  scoped_filters?: FilterCondition[];
  metric_filters?: MetricFilterCondition[];
  comparison_basis?: string | null;
  drilldown_target?: string | null;
  partition_dimensions?: string[];
  ranking_order?: "asc" | "desc" | null;
  ranking_window_function?: string | null;
  result_limit?: number | null;
  aggregation_mode: string;
  evidence_expectation: string;
  clarified_slots?: string[];
  requires_clarification: boolean;
  assumptions?: string[];
  confidence: number;
}

export interface MetricFilterCondition {
  metric_name: string;
  operator: FilterOperator;
  value: unknown;
}

export interface PlanStep {
  step_id: string;
  name: string;
  goal: string;
  step_type: string;
  depends_on?: string[];
  binding_dimensions?: string[];
  target_dimension?: string | null;
  time_range?: Record<string, string> | null;
  metadata?: Record<string, unknown>;
}

export interface QueryPlan {
  decomposition_score: number;
  route_score: number;
  strategy: string;
  explanation: string;
  steps?: PlanStep[];
  logical_plan?: Record<string, unknown> | null;
  planning_signal_trace?: Record<string, unknown>[];
}

export interface RuntimeBinding {
  source_step_id: string;
  source_field: string;
  target_dimension_name: string;
  operator: FilterOperator;
  row_selector: string;
  description?: string | null;
}

export interface SqlDraftStep {
  step_id: string;
  sql: string;
  rationale: string;
  execution_mode: string;
  risk_summary?: string[];
  target_tables?: string[];
  target_fields?: string[];
  risk_level: string;
  estimated_scan_level: string;
  sensitive_fields?: string[];
  runtime_bindings?: RuntimeBinding[];
  derived_spec?: Record<string, unknown>;
  bind_params?: Record<string, unknown>;
}

export interface ExecutionDataset {
  step_id: string;
  title: string;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  masked_fields?: string[];
}

export interface ExecutionResult {
  status: string;
  datasets?: ExecutionDataset[];
  elapsed_ms: number;
  warnings?: string[];
  message?: string | null;
  error_type?: string | null;
  failed_step_id?: string | null;
  failed_sql?: string | null;
  safety_decisions?: SafetyDecision[];
  derived_metrics?: Record<string, unknown>;
}

export interface TraceEvent {
  trace_id: string;
  session_id: string;
  stage: string;
  status: string;
  input_summary?: Record<string, unknown>;
  output_summary?: Record<string, unknown>;
  evidence_refs?: Record<string, unknown>[];
  risk_flags?: Record<string, unknown>[];
  duration_ms?: number | null;
  visible_level: string;
  error?: Record<string, unknown> | null;
  user_summary?: string | null;
  technical_detail?: Record<string, unknown>;
  timestamp?: string | null;
  module?: string | null;
  message?: string | null;
}

export interface SemanticContext {
  semantic_version: string;
  semantic_revision?: Record<string, unknown>;
  governance_signals?: Record<string, unknown>[];
  matched_metrics?: Record<string, unknown>[];
  matched_dimensions?: Record<string, unknown>[];
  matched_terms?: Record<string, unknown>[];
  time_rules?: Record<string, unknown>[];
  sensitive_fields?: Record<string, unknown>[];
  role_policies?: Record<string, unknown>[];
  example_queries?: Record<string, unknown>[];
  schema_warnings?: string[];
}

export interface SafetyDecision {
  decision: "allow" | "block" | string;
  reason: string;
  policy: string;
  visible_to_user: boolean;
  risk_level: string;
  blocked_fields?: Array<{
    table?: string;
    field?: string;
    access?: string;
  }>;
  blocked_statement?: string;
  remediation?: string;
}

export interface RepairAttempt {
  attempt_no?: number | null;
  strategy?: string | null;
  categories?: string[];
  category: string;
  before_sql?: string | null;
  after_sql?: string | null;
  success: boolean;
  hint: string;
  confidence: number;
  error_source: string;
  status: string;
  trigger: string;
  reason?: string | null;
  message?: string | null;
  error_type?: string | null;
  repair_taxonomy?: Record<string, unknown>;
  timestamp?: string | null;
  [key: string]: unknown;
}

export interface ChartSpec {
  chart_type: string;
  title: string;
  dataset_step_id: string;
  option: Record<string, unknown>;
  option_candidates?: Record<string, Record<string, unknown>>;
  data_binding?: Record<string, unknown>;
  interaction?: Record<string, unknown>;
  highlight_rules?: Record<string, unknown>[];
  layout?: Record<string, unknown>;
  recommendation?: Record<string, unknown>;
  explanation?: Record<string, unknown>;
}

export interface InsightItem {
  level: "A" | "B" | "C";
  statement: string;
  evidence_refs?: string[];
  confidence: number;
  actionability: boolean;
}

export interface InsightReport {
  summary: string;
  current_state?: InsightItem[];
  comparison?: InsightItem[];
  anomalies?: InsightItem[];
  reasons?: InsightItem[];
  suggestions?: InsightItem[];
}

export interface QueryEvent {
  event_type: string;
  session_id?: string;
  timestamp?: string;
  payload: Record<string, unknown>;
}

export interface QuerySuggestionItem {
  id: string;
  title: string;
  question: string;
  source: "semantic_template" | "recent_session" | "starter" | string;
  reason: string;
  datasource_id?: string | null;
  confidence: number;
  tags?: string[];
}

export interface QuerySuggestionResponse {
  datasource_id?: string | null;
  query?: string | null;
  generated_at: string;
  suggestions?: QuerySuggestionItem[];
  strategy: string;
  boundaries?: string[];
}

export interface BackgroundTask {
  id: string;
  tenant_id: string;
  task_type: "query_execution" | "monitor_rule_run";
  entity_type: AuditEntityType;
  entity_id: string;
  status: "pending" | "running" | "succeeded" | "failed";
  submitted_by_user_id: string;
  submitted_by_role: string;
  payload?: Record<string, unknown>;
  result?: Record<string, unknown>;
  error_message?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface QuerySession {
  id: string;
  parent_session_id?: string | null;
  tenant_id: string;
  user_id: string;
  user_role: string;
  datasource_id: string;
  raw_question: string;
  status: QueryStatus;
  approval_status: string;
  understanding_summary?: string | null;
  understanding_trace?: Record<string, unknown> | null;
  clarification_questions?: ClarificationQuestion[];
  clarification_answers?: Record<string, unknown>;
  structured_request?: StructuredQueryRequest | null;
  query_plan?: QueryPlan | null;
  grounded_context?: Record<string, unknown>;
  sql_draft?: { approval_required: boolean; steps?: SqlDraftStep[] } | null;
  execution_result?: ExecutionResult | null;
  chart_specs?: ChartSpec[];
  insight_report?: InsightReport | null;
  insight_trace?: Record<string, unknown> | null;
  follow_up_context?: Record<string, unknown>;
  trace_events?: TraceEvent[];
  semantic_context?: SemanticContext | null;
  safety_decisions?: SafetyDecision[];
  repair_attempts?: RepairAttempt[];
  state_history?: Array<{
    from_status?: string;
    to_status: string;
    module: string;
    note: string;
    actor_user_id: string;
    actor_role: string;
    timestamp: string;
  }>;
  audit_log?: Array<{
    action: string;
    actor_user_id?: string;
    actor_role?: string;
    timestamp: string;
    payload: Record<string, unknown>;
  }>;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface QuerySessionFeedback {
  id: string;
  session_id: string;
  tenant_id: string;
  actor_user_id: string;
  actor_role: UserRole;
  feedback_type: string;
  helpful: boolean;
  rating?: number | null;
  comment?: string | null;
  tags?: string[];
  ui_context?: Record<string, unknown>;
  trace?: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface QuerySessionApprovalTaskResponse {
  task: BackgroundTask;
  session: QuerySession;
}

export interface QuerySessionClose {
  comment?: string | null;
  expected_version?: number | null;
}

export interface QuerySessionBriefing {
  exported_at: string;
  session_id: string;
  current_stage: string;
  stage_summary: Array<{
    key: string;
    label: string;
    status: string;
    detail: string;
  }>;
  blockers: Array<{
    key: string;
    level: string;
    title: string;
    description: string;
  }>;
  next_actions: Array<{
    key: string;
    label: string;
    target: string;
    reason: string;
  }>;
  recommended_follow_ups: string[];
  memory_summary: Record<string, unknown>;
  metrics: Record<string, number | string | boolean>;
}

export interface QuerySessionHandoff {
  exported_at: string;
  session_id: string;
  briefing: QuerySessionBriefing;
  evidence_summary: Record<string, string | number | boolean | null>;
  operational_highlights: Array<{
    key: string;
    title: string;
    detail: string;
    target: string;
  }>;
  feedback_highlights: Array<{
    feedback_type: string;
    helpful: boolean;
    rating?: number | null;
    comment?: string | null;
    created_at: string;
  }>;
  export_targets: Array<{
    key: string;
    label: string;
    path: string;
    filename: string;
  }>;
}
