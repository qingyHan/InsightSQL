/** 将相对路径（如 `/api`）与 origin 拼成可给 `fetch` / `URL` 使用的根地址。导出供单测覆盖，无需 mock `import.meta`。 */
export function resolveApiBaseUrlFromRaw(raw: string, windowOrigin?: string): string {
  const trimmed = raw.trim();
  if (!trimmed) {
    throw new Error("VITE_API_BASE_URL 不能为空");
  }
  if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
    return trimmed.replace(/\/$/, "");
  }
  const origin =
    windowOrigin ??
    (typeof window !== "undefined" ? window.location.origin : "http://localhost:5173");
  const path = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
  return `${origin.replace(/\/$/, "")}${path}`.replace(/\/$/, "");
}

function rawApiBase(): string {
  return (import.meta.env.VITE_API_BASE_URL ?? "/api").trim();
}

export function getApiBaseUrl(): string {
  return resolveApiBaseUrlFromRaw(rawApiBase());
}

export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

export function extractErrorMessageFromPayload(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") {
    return fallback;
  }
  const record = payload as { message?: unknown; title?: unknown; detail?: unknown };
  if (typeof record.message === "string" && record.message.trim()) {
    return record.message;
  }
  const detail = record.detail;
  if (detail && typeof detail === "object" && "message" in detail) {
    const msg = (detail as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  if (typeof detail === "string" && detail.trim()) return detail;
  if (typeof record.title === "string" && record.title.trim()) return record.title;
  return fallback;
}

async function extractErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const payload = await response.json();
    return extractErrorMessageFromPayload(payload, fallback);
  } catch {
    return fallback;
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const base = getApiBaseUrl();
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
  } catch (cause) {
    const msg = cause instanceof Error ? cause.message : "网络请求失败";
    throw new ApiError(msg, 0, cause);
  }

  if (!response.ok) {
    const message = await extractErrorMessage(response, `Request failed: ${response.status}`);
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export async function apiDownloadBlob(path: string): Promise<Blob> {
  const base = getApiBaseUrl();
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, {
      credentials: "include",
    });
  } catch (cause) {
    const msg = cause instanceof Error ? cause.message : "网络请求失败";
    throw new ApiError(msg, 0, cause);
  }

  if (!response.ok) {
    const message = await extractErrorMessage(response, `Request failed: ${response.status}`);
    throw new ApiError(message, response.status);
  }

  return response.blob();
}
