/**
 * 统一的颜色映射常量
 * 用于保持整个应用的颜色使用一致性
 */

/**
 * 状态颜色映射
 * 用于 Tag、Badge、Alert 等组件
 */
export const STATUS_COLORS = {
  success: 'green',
  error: 'red',
  warning: 'orange',
  info: 'blue',
  processing: 'blue',
  default: 'default',
} as const;

/**
 * 风险级别颜色映射
 * 用于 SQL 草案风险级别显示
 */
export const RISK_LEVEL_COLORS = {
  high: 'red',
  medium: 'orange',
  low: 'green',
} as const;

/**
 * 扫描级别颜色映射
 * 用于预计扫描级别显示
 */
export const SCAN_LEVEL_COLORS = {
  high: 'red',
  medium: 'gold',
  low: 'green',
} as const;

/**
 * 会话状态颜色映射
 * 用于查询会话状态显示
 */
export const SESSION_STATUS_COLORS = {
  pending: 'blue',
  clarify_pending: 'orange',
  approval_pending: 'gold',
  executing: 'blue',
  completed: 'green',
  failed: 'red',
  rejected: 'red',
} as const;

/**
 * 数据源状态颜色映射
 */
export const DATASOURCE_STATUS_COLORS = {
  active: 'green',
  inactive: 'default',
  error: 'red',
} as const;

/**
 * 审计操作类型颜色映射
 */
export const AUDIT_ACTION_COLORS = {
  create: 'green',
  update: 'blue',
  delete: 'red',
  query: 'cyan',
  approve: 'green',
  reject: 'red',
} as const;

/**
 * 告警状态颜色映射
 */
export const ALERT_STATUS_COLORS = {
  active: 'red',
  resolved: 'green',
  acknowledged: 'orange',
} as const;

/**
 * 告警严重级别颜色映射
 */
export const ALERT_SEVERITY_COLORS = {
  critical: 'red',
  warning: 'orange',
  info: 'blue',
} as const;

/**
 * 监控规则状态颜色映射
 */
export const MONITOR_RULE_STATUS_COLORS = {
  active: 'green',
  inactive: 'red',
  paused: 'orange',
} as const;

/**
 * 布尔状态颜色映射（通用）
 */
export const BOOLEAN_STATUS_COLORS = {
  true: 'green',
  false: 'red',
  yes: 'green',
  no: 'red',
  online: 'green',
  offline: 'red',
  reachable: 'green',
  unreachable: 'red',
  configured: 'green',
  notConfigured: 'default',
  available: 'green',
  unavailable: 'orange',
  compatible: 'green',
  incompatible: 'red',
} as const;

/**
 * 特殊用途颜色（语义化标签）
 */
export const SEMANTIC_COLORS = {
  dimension: 'cyan',
  suggestion: 'purple',
  score: 'geekblue',
  override: 'orange',
  template: 'processing',
  feedback: 'gold',
  core: 'green',
  readonly: 'blue',
  approval: 'orange',
  preflight: 'gold',
} as const;

// 类型导出
export type StatusColor = typeof STATUS_COLORS[keyof typeof STATUS_COLORS];
export type RiskLevelColor = typeof RISK_LEVEL_COLORS[keyof typeof RISK_LEVEL_COLORS];
export type ScanLevelColor = typeof SCAN_LEVEL_COLORS[keyof typeof SCAN_LEVEL_COLORS];
export type SessionStatusColor = typeof SESSION_STATUS_COLORS[keyof typeof SESSION_STATUS_COLORS];
export type DatasourceStatusColor = typeof DATASOURCE_STATUS_COLORS[keyof typeof DATASOURCE_STATUS_COLORS];
export type AuditActionColor = typeof AUDIT_ACTION_COLORS[keyof typeof AUDIT_ACTION_COLORS];
export type AlertStatusColor = typeof ALERT_STATUS_COLORS[keyof typeof ALERT_STATUS_COLORS];
export type AlertSeverityColor = typeof ALERT_SEVERITY_COLORS[keyof typeof ALERT_SEVERITY_COLORS];
export type MonitorRuleStatusColor = typeof MONITOR_RULE_STATUS_COLORS[keyof typeof MONITOR_RULE_STATUS_COLORS];
export type BooleanStatusColor = typeof BOOLEAN_STATUS_COLORS[keyof typeof BOOLEAN_STATUS_COLORS];
export type SemanticColor = typeof SEMANTIC_COLORS[keyof typeof SEMANTIC_COLORS];
