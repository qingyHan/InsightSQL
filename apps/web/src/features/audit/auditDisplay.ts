export const auditEntityLabels: Record<string, string> = {
  datasource: "数据源",
  semantic_model: "语义模型",
  query_session: "查询会话",
  monitor_rule: "巡检规则",
  monitor_run: "巡检运行",
  alert: "告警",
  system_runtime: "系统运行",
};

const actionLabels: Record<string, string> = {
  "datasource.created": "创建数据源",
  "datasource.updated": "修改数据源",
  "datasource.archived": "移除数据源",
  "datasource.schema_synced": "同步数据源结构",
  "datasource.connection_failed": "数据源连接失败",
  "datasource.sync_failed": "数据源同步失败",
  "semantic.created": "创建语义模型",
  "semantic.updated": "修改语义模型",
  "semantic.deleted": "删除语义模型",
  "query_session.created": "创建查询会话",
  "query_session.approved": "批准查询",
  "query_session.rejected": "拒绝查询",
  "query_session.executed": "执行查询",
  "query_session.llm_understanding": "完成查询理解",
  "query_session.llm_insight": "生成查询洞察",
  "monitor_rule.created": "创建巡检规则",
  "monitor_rule.updated": "修改巡检规则",
  "monitor_rule.archived": "移除巡检规则",
  "monitor_run.started": "开始巡检运行",
  "monitor_run.completed": "完成巡检运行",
  "monitor_run.failed": "巡检运行失败",
  "alert.acknowledged": "确认告警",
  "alert.closed": "关闭告警",
  training_ops_refreshed: "刷新训练运营数据",
  delivery_center_refreshed: "刷新交付验收快照",
};

export const auditRoleLabels: Record<string, string> = {
  admin: "管理员",
  analyst: "分析师",
  auditor: "审计员",
  business_user: "业务用户",
};

const detailLabels: Record<string, string> = {
  name: "名称",
  db_type: "数据库类型",
  database_name: "数据库",
  snapshot_version: "结构版本",
  table_count: "数据表",
  previous_status: "原状态",
  status: "状态",
  changed_fields: "修改内容",
  generated_alert_count: "生成告警",
  metric_name: "指标",
  dimension_name: "维度",
  schedule_type: "执行周期",
  schedule_minutes: "巡检周期",
  trigger_type: "触发方式",
  trigger_source: "触发方式",
  rule_id: "巡检规则",
  datasource_id: "数据源",
  session_id: "查询会话",
  error_type: "错误类型",
  metric_count: "指标",
  dimension_count: "维度",
  current_revision: "语义版本",
  change_count: "变更项",
  question: "问题",
  question_count: "待澄清问题",
  summary: "理解摘要",
  backend: "理解方式",
  model: "模型",
  provider: "提供方",
  used_fallback: "启用降级路径",
};

const fieldLabels: Record<string, string> = {
  name: "名称",
  status: "状态",
  schedule_type: "执行周期",
  metric_name: "指标",
  dimension_name: "维度",
  host: "主机地址",
  port: "端口",
  database_name: "数据库",
  username: "连接账号",
  password: "连接密码",
  options: "数据用途",
};

const valueLabels: Record<string, string> = {
  mysql: "MySQL",
  postgresql: "PostgreSQL",
  remote: "远程模型",
  heuristic: "规则理解",
};

const statusLabels: Record<string, string> = {
  active: "运行中",
  paused: "已暂停",
  archived: "已移除",
  completed: "已完成",
  failed: "失败",
};

export function formatAuditAction(action: string, entityType: string) {
  if (actionLabels[action]) return actionLabels[action];
  const verb = action.split(".").slice(-1)[0];
  const verbLabels: Record<string, string> = {
    created: "创建",
    updated: "修改",
    archived: "移除",
    started: "开始",
    completed: "完成",
    failed: "失败",
    refreshed: "刷新",
  };
  const entity = auditEntityLabels[entityType] ?? "系统对象";
  return verb && verbLabels[verb] ? `${verbLabels[verb]}${entity}` : `${entity}操作记录`;
}

function formatAuditDetailValue(key: string, value: unknown) {
  if (Array.isArray(value)) {
    return value.map((item) => fieldLabels[String(item)] ?? String(item)).join("、");
  }
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "number") {
    if (key === "generated_alert_count") return `${value} 条`;
    if (key === "schedule_minutes") return `${value} 分钟`;
    if (key === "snapshot_version" || key === "current_revision") return `v${value}`;
    if (key === "table_count") return `${value} 张`;
    if (key === "metric_count" || key === "dimension_count" || key === "change_count") return `${value} 项`;
    if (key === "question_count") return `${value} 个`;
    return String(value);
  }
  if (value === null || value === undefined || value === "") return "未设置";
  const text = String(value);
  if (key === "schedule_minutes") return `${text} 分钟`;
  if (key === "trigger_source" && text === "async") return "后台任务";
  if (valueLabels[text]) return valueLabels[text];
  if (key.includes("status")) return statusLabels[text] ?? text;
  if (key.endsWith("_id")) return text.length > 12 ? `${text.slice(0, 8)}…` : text;
  return text;
}

export function summarizeAuditDetail(action: string, detail: Record<string, unknown>) {
  if (action === "training_ops_refreshed") {
    return "训练运营报告、反馈资产与就绪证据已重新生成";
  }
  if (action.startsWith("session_trace.")) {
    return "已保留查询会话状态与操作者上下文";
  }

  const preferredKeys = action.startsWith("semantic.")
    ? ["metric_count", "dimension_count", "current_revision"]
    : action === "query_session.llm_understanding"
      ? ["summary", "backend", "used_fallback"]
      : Object.keys(detail);
  const entries = preferredKeys
    .filter((key) => detail[key] !== undefined && detailLabels[key])
    .slice(0, 3)
    .map((key) => `${detailLabels[key]}：${formatAuditDetailValue(key, detail[key])}`);

  return entries.length > 0 ? entries.join(" · ") : "已记录完整操作证据";
}

export function formatAuditTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}
