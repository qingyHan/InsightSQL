/**
 * 前端文案常量字典（弊病2修复）
 *
 * 后端 API 在 next_actions、blockers、recommended_commands 等字段中
 * 已使用英文 key 作为程序化标识符（如 "bootstrap_demo"、"verify_scheduler_runtime"）。
 * 本文件维护了 key → 中文展示 的映射，使前端可以本地化控制文案，
 * 而不完全依赖后端返回的 label/reason 字符串。
 *
 * 使用方式：
 *   import { getActionLabel, getActionReason } from "../constants/actionLabels";
 *   const label = getActionLabel(action.key) ?? action.label;
 */

/** 下一步动作 key → 中文标签 */
export const ACTION_LABEL_MAP: Record<string, string> = {
  bootstrap_demo: "初始化演示数据源",
  verify_scheduler_runtime: "先恢复调度器运行态",
  review_pending_approvals: "先消化待审批高关注会话",
  review_failed_sessions: "优先复盘失败会话",
  reduce_runtime_repair_dependency: "继续压缩执行期修复依赖",
  tune_runtime_performance: "继续压缩完整完成耗时",
  open_workbench: "去查询工作台验证主链",
  collect_feedback: "继续沉淀运行反馈",
  check_local_llm: "先检查本地模型服务",
};

/** 下一步动作 key → 中文原因说明 */
export const ACTION_REASON_MAP: Record<string, string> = {
  bootstrap_demo: "先把演示 MySQL 数据源拉起来，再去查询工作台验证整条 NL→SQL 主链。",
  verify_scheduler_runtime:
    "主动洞察依赖调度器持续扫描规则，当前应先确认调度 backend、运行状态和最近失败原因。",
  review_pending_approvals:
    "当前有待审批会话仍需重点复核，应先处理高风险、敏感字段和运行时绑定草案，再继续扩大会话覆盖。",
  review_failed_sessions:
    "近期失败会话会直接拖慢项目完成度，优先把失败类型、修复策略和慢点位看清楚。",
  reduce_runtime_repair_dependency:
    "最近有会话在执行期才完成修复，下一步应优先把修复热点问题前移到审批前解决。",
  tune_runtime_performance:
    "当前系统级 25s 达标率仍偏低，下一步应优先复盘慢会话和审批等待环节。",
  open_workbench: "数据源已就绪，下一步应验证自然语言理解、SQL 执行、图表和洞察输出。",
  collect_feedback: "本地模型在线后，优先积累真实反馈、图表偏好和修订意见。",
  check_local_llm: "如果你希望走本地 7B 或 local_api 路径，应先恢复本地模型连通性。",
};

/** 阻塞项 key → 中文标题 */
export const BLOCKER_TITLE_MAP: Record<string, string> = {
  no_active_datasource: "没有 active 数据源",
  event_broker_multi_instance_not_active: "多实例事件总线尚未激活",
  scheduler_not_running: "调度器当前未处于运行态",
  scheduler_apscheduler_fallback: "调度器未进入 APScheduler 主路径",
  scheduler_recent_failures: "调度器最近出现执行失败",
  local_llm_unreachable: "本地模型未连通",
  failed_sessions_exist: "近期仍有失败会话",
  approval_review_pressure: "待审批会话仍有重点复核压力",
  runtime_repair_pressure: "执行期修复仍有依赖",
  completion_sla_low: "完整完成 SLA 仍偏低",
  approval_wait_long: "部分会话审批等待偏长",
};

/** 运行阶段 key → 中文描述 */
export const STAGE_LABEL_MAP: Record<string, string> = {
  datasource_bootstrap_required: "数据源初始化中",
  runtime_attention: "运行态需关注",
  local_model_attention: "本地模型需关注",
  warming_up: "系统预热阶段",
  performance_tuning: "性能调优中",
  steady: "运行稳定",
};

/**
 * 根据 key 获取动作标签；若没有本地映射则返回 undefined（调用方使用后端 label 作为备用）
 */
export function getActionLabel(key: string | undefined): string | undefined {
  if (!key) return undefined;
  return ACTION_LABEL_MAP[key];
}

/**
 * 根据 key 获取动作说明；若没有本地映射则返回 undefined（调用方使用后端 reason 作为备用）
 */
export function getActionReason(key: string | undefined): string | undefined {
  if (!key) return undefined;
  return ACTION_REASON_MAP[key];
}

/**
 * 根据 key 获取阻塞项标题；若没有本地映射则返回后端原文
 */
export function getBlockerTitle(key: string | undefined, fallback?: string): string {
  if (!key) return fallback ?? "";
  return BLOCKER_TITLE_MAP[key] ?? fallback ?? key;
}

/**
 * 根据 key 获取运行阶段描述；若没有本地映射则返回原 key
 */
export function getStageLabel(stage: string | undefined): string {
  if (!stage) return "待同步";
  return STAGE_LABEL_MAP[stage] ?? stage;
}
