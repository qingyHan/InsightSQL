import { formatRuntimeFeedbackProvider } from "../../utils/runtimeFeedbackLabels";

const BACKEND_MODE_LABELS: Record<string, string> = {
  local: "本地模型",
  local_api: "本地兼容 API",
  api: "统一远程 API",
  compatible_api: "兼容 API",
  local_hybrid_api: "本地混合 API",
};

export function formatLocalLLMBackendMode(mode: string | null | undefined, fallback = "未获取") {
  if (!mode) {
    return fallback;
  }
  return BACKEND_MODE_LABELS[mode] ?? formatRuntimeFeedbackProvider(mode);
}

export function formatLocalLLMProvider(provider: string) {
  return formatRuntimeFeedbackProvider(provider);
}

export function formatLocalLLMProviderStatus(configured: boolean, reachable: boolean | null | undefined) {
  if (!configured) {
    return "尚未配置连接信息";
  }
  if (reachable === true) {
    return "最近一次验证可连接";
  }
  if (reachable === false) {
    return "最近一次验证未通过";
  }
  return "连接信息已配置，尚未验证";
}

export function formatLocalLLMApiStyle(apiStyle: string | null | undefined) {
  if (apiStyle === "lmstudio_rest_provider") {
    return "LM Studio REST 接口";
  }
  if (apiStyle === "openai_compatible") {
    return "OpenAI-compatible 接口";
  }
  return apiStyle ?? "未知";
}

export function formatLocalLLMConfigured(configured: boolean) {
  return configured ? "已配置" : "未配置";
}

export function formatLocalLLMReachable(reachable: boolean) {
  return reachable ? "可连接" : "不可连接";
}

export function formatLocalLLMModelState(isConfigured: boolean) {
  return isConfigured ? "已配置" : "可用";
}
