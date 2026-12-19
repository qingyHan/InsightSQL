import type { AlertStatus } from "../../types/api";
import { ALERT_STATUS_COLORS } from "../../constants/colors";

/**
 * Alert 状态对应的标签颜色映射
 * - open: 红色（危急）
 * - acknowledged: 金色（已确认）
 * - closed: 绿色（已关闭）
 *
 * 注意：AlertStatus 使用 open/acknowledged/closed，
 * 而 ALERT_STATUS_COLORS 使用 active/acknowledged/resolved
 * 这里做映射转换
 */
export const statusColorMap: Record<AlertStatus, string> = {
  open: ALERT_STATUS_COLORS.active,
  acknowledged: 'gold', // 保持原有的 gold 颜色
  closed: ALERT_STATUS_COLORS.resolved,
};

export const alertStatusLabels: Record<AlertStatus, string> = {
  open: "待处理",
  acknowledged: "已确认",
  closed: "已关闭",
};

export const alertSeverityLabels = {
  info: "提示",
  warning: "关注",
  critical: "高风险",
} as const;
