import { getBackgroundTask } from "../services/api";
import type { BackgroundTask } from "../types/api";

interface WaitForBackgroundTaskOptions {
  maxAttempts?: number;
  intervalMs?: number;
  failureMessage?: string;
  timeoutMessage?: string;
}

export async function waitForBackgroundTaskCompletion(
  taskId: string,
  options?: WaitForBackgroundTaskOptions
): Promise<BackgroundTask> {
  const maxAttempts = options?.maxAttempts ?? 90;
  const intervalMs = options?.intervalMs ?? 1000;

  for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
    const task = await getBackgroundTask(taskId);
    if (task.status === "succeeded") {
      return task;
    }
    if (task.status === "failed") {
      throw new Error(options?.failureMessage ?? task.error_message ?? "后台任务执行失败");
    }
    await new Promise((resolve) => window.setTimeout(resolve, intervalMs));
  }

  throw new Error(options?.timeoutMessage ?? "后台任务等待超时，请前往任务中心继续跟踪。");
}

export function backgroundTaskTarget(taskType?: string): string {
  if (taskType === "monitor_rule_run") {
    return "alerts";
  }
  return "workbench";
}
