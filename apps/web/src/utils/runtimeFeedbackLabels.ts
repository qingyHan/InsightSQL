const FEEDBACK_TYPE_LABELS: Record<string, string> = {
  result_quality: "结果质量",
  visualization_preference: "图表偏好",
  workflow: "工作流体验",
  ui_experience: "页面交互",
};

const FEEDBACK_TAG_LABELS: Record<string, string> = {
  metric_mismatch: "指标口径不准",
  dimension_mismatch: "维度选择不准",
  sql_issue: "SQL 可疑",
  weak_evidence: "洞察证据不足",
  chart_preference: "图表偏好",
  repair_helpful: "修复有帮助",
  latency: "响应偏慢",
  needs_followup: "需要追问",
  runtime: "运行态",
  workflow: "工作流体验",
  visual_override: "图表调整",
  chart: "图表",
  insight: "洞察",
  accepted: "保留结果",
  revision: "需要修订",
  handoff: "交接",
  result_quality: "结果质量",
  bootstrap: "Bootstrap 样本",
};

const PROVIDER_LABELS: Record<string, string> = {
  api: "统一远程 API",
  local_api: "本地/API 路由",
  compatible_api: "兼容 API",
  local_hybrid_api: "本地混合 API",
  local: "本地模型",
  heuristic: "规则引擎",
  heuristic_fast_path: "规则快速路径",
  fallback: "回退链路",
  policy_guard: "策略阻断",
  openai: "OpenAI",
  deepseek: "DeepSeek",
  unknown: "未知",
};

const ACTOR_ROLE_LABELS: Record<string, string> = {
  admin: "管理员",
  analyst: "分析师",
  auditor: "审计员",
  business_user: "业务用户",
};

const GOVERNANCE_STATUS_LABELS: Record<string, string> = {
  active: "已启用",
  inactive: "未启用",
  pending: "待处理",
  pass: "通过",
  passed: "通过",
  ready: "就绪",
  success: "成功",
  succeeded: "成功",
  review: "需复核",
  attention: "需关注",
  blocked: "阻断",
  failed: "失败",
  missing: "未记录",
};

const RUNTIME_FEEDBACK_EXPORT_ERROR_LABELS: Record<string, string> = {
  OperationalError: "数据库操作异常",
  TimeoutError: "数据库连接超时",
  ConnectionError: "数据库连接异常",
};

const FEEDBACK_RESOLUTION_LABELS: Record<string, string> = {
  accepted: "已采纳",
  revision: "需修订",
  pending: "待处理",
  rejected: "已拒绝",
};

const GOVERNANCE_MESSAGE_REPLACEMENTS: Array<[RegExp, string]> = [
  [/\bmodel-backed runtime\b/gi, "模型驱动运行"],
  [/\bmodel-backed feedback\b/gi, "模型驱动反馈"],
  [/\bmodel-backed\b/gi, "模型驱动"],
  [/\bruntime feedback\b/gi, "运行反馈"],
  [/\bpreference\b/gi, "偏好反馈"],
  [/\brevision\b/gi, "修订反馈"],
  [/\bstandalone-ready\b/gi, "独立可用"],
  [/\bsession exports\b/gi, "会话导出"],
  [/\btrace stages\b/gi, "失败阶段"],
  [/\bwarning codes\b/gi, "复核信号"],
  [/\bprovider mix\b/gi, "来源组合"],
  [/\bquality gate\b/gi, "质量门禁"],
];

function readDisplayText(value: unknown, fallback = "") {
  if (typeof value === "string" && value.trim().length > 0) {
    return value.trim();
  }
  if (typeof value === "number" && Number.isFinite(value)) {
    return String(value);
  }
  return fallback;
}

export function formatRuntimeFeedbackType(key: string) {
  return FEEDBACK_TYPE_LABELS[key] ?? key;
}

export function formatRuntimeFeedbackProvider(key: unknown) {
  const text = readDisplayText(key, "unknown");
  return PROVIDER_LABELS[text] ?? text;
}

export function formatRuntimeFeedbackTag(key: string) {
  return FEEDBACK_TAG_LABELS[key] ?? key;
}

export function formatRuntimeFeedbackRating(key: string) {
  return /^\d+$/.test(key) ? `${key} 分` : key;
}

export function formatRuntimeFeedbackResolution(key: string) {
  return FEEDBACK_RESOLUTION_LABELS[key] ?? key;
}

export function formatRuntimeFeedbackActorRole(key: string) {
  return ACTOR_ROLE_LABELS[key] ?? key;
}

export function formatGovernanceStatus(value: unknown, fallback = "未记录") {
  const text = readDisplayText(value);
  if (!text) {
    return fallback;
  }
  return GOVERNANCE_STATUS_LABELS[text] ?? text;
}

export function formatBooleanLabel(value: unknown, trueLabel = "是", falseLabel = "否", fallback = "未记录") {
  if (value === true) {
    return trueLabel;
  }
  if (value === false) {
    return falseLabel;
  }
  return fallback;
}

export function formatRuntimeFeedbackExportDbRefreshStatus(ok: unknown, errorType: unknown) {
  if (ok === true) {
    return "刷新成功";
  }
  if (ok === false) {
    const errorText = readDisplayText(errorType, "未知错误");
    const reason = RUNTIME_FEEDBACK_EXPORT_ERROR_LABELS[errorText] ?? errorText;
    return `使用既有产物 · ${reason}`;
  }
  return "未记录";
}

export function formatRuntimeFeedbackExportDbRefreshMessage(value: unknown) {
  const text = readDisplayText(value);
  if (!text) {
    return "";
  }
  return text
    .replace(
      "System database unavailable; refreshed governance reports from existing runtime feedback artifacts.",
      "系统数据库不可用，已基于现有运行反馈导出物刷新治理报告。",
    )
    .replace("System database unavailable", "系统数据库不可用")
    .replace("existing runtime feedback artifacts", "现有运行反馈导出物");
}

export function formatRuntimeFeedbackGovernanceMessage(value: unknown) {
  const text = readDisplayText(value);
  if (!text) {
    return "";
  }
  const formattedText = GOVERNANCE_MESSAGE_REPLACEMENTS.reduce(
    (formattedText, [pattern, replacement]) => formattedText.replace(pattern, replacement),
    text,
  );
  return formattedText.replace(
    /(模型驱动运行|模型驱动反馈|运行反馈|偏好反馈|修订反馈|独立可用|会话导出|失败阶段|复核信号|来源组合|质量门禁)\s+(?=[\u4e00-\u9fff])/g,
    "$1",
  );
}
