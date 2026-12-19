import { message } from "antd";

/**
 * 统一错误处理工具
 * 用于格式化和显示错误消息
 */

/**
 * 格式化错误对象为用户友好的消息
 */
export function formatErrorMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  if (typeof error === "string") {
    return error;
  }
  if (error && typeof error === "object" && "message" in error) {
    return String(error.message);
  }
  return "操作失败，请稍后重试";
}

/**
 * 显示错误消息（使用 message.error）
 * 用于简短的错误提示
 */
export function showError(error: unknown, fallbackMessage?: string): void {
  const errorMessage = formatErrorMessage(error);
  message.error(fallbackMessage ? `${fallbackMessage}：${errorMessage}` : errorMessage);
}

/**
 * 显示成功消息
 */
export function showSuccess(msg: string): void {
  message.success(msg);
}

/**
 * 显示警告消息
 */
export function showWarning(msg: string): void {
  message.warning(msg);
}

/**
 * 显示信息消息
 */
export function showInfo(msg: string): void {
  message.info(msg);
}

/**
 * 异步操作错误处理包装器
 * 自动捕获错误并显示消息
 */
export async function handleAsyncOperation<T>(
  operation: () => Promise<T>,
  options?: {
    successMessage?: string;
    errorMessage?: string;
    onSuccess?: (result: T) => void;
    onError?: (error: unknown) => void;
  }
): Promise<T | null> {
  try {
    const result = await operation();
    if (options?.successMessage) {
      showSuccess(options.successMessage);
    }
    if (options?.onSuccess) {
      options.onSuccess(result);
    }
    return result;
  } catch (error) {
    showError(error, options?.errorMessage);
    if (options?.onError) {
      options.onError(error);
    }
    return null;
  }
}
