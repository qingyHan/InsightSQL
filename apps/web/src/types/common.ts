/**
 * 多域共用的枚举与字面量类型，避免 `querySession` 与 `api` 之间循环依赖。
 */

export type UserRole = "admin" | "analyst" | "auditor" | "business_user";

export type QueryStatus =
  | "created"
  | "understanding"
  | "clarify_pending"
  | "planned"
  | "sql_draft_ready"
  | "approval_pending"
  | "executing"
  | "post_processing"
  | "visualizing"
  | "insight_generating"
  | "completed"
  | "failed"
  | "cancelled";

export type AuditEntityType =
  | "datasource"
  | "semantic_model"
  | "query_session"
  | "query_feedback"
  | "monitor_rule"
  | "monitor_run"
  | "alert"
  | "system_runtime";
