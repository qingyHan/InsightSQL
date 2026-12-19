import { message } from "antd";

/**
 * 复制命令/文本到剪贴板
 * @param command 要复制的文本内容
 * @param label 提示标签（用于显示 "已复制 {label}"）
 */
export async function copyCommand(command: string, label: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(command);
    message.success(`已复制 ${label}`);
  } catch (error) {
    message.error(`复制失败: ${error instanceof Error ? error.message : "未知错误"}`);
  }
}

/**
 * 复制纯文本到剪贴板（不显示提示）
 * @param text 要复制的文本
 */
export async function copyToClipboard(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch (error) {
    console.error("复制到剪贴板失败:", error);
    throw error;
  }
}
