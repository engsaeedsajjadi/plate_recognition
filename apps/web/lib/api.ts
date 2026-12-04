// Typed client for the FastAPI backend. Requests go to same-origin /api (proxied to the backend).

export type CheckStatus = "ok" | "error" | "skipped";

export interface CheckResult {
  status: CheckStatus;
  critical: boolean;
  latency_ms: number | null;
  detail: string | null;
}

export interface ReadinessReport {
  status: "ready" | "degraded" | "not_ready";
  checks: Record<string, CheckResult>;
}

export interface SystemInfo {
  name: string;
  version: string;
  environment: string;
  git_commit: string | null;
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function getJson<T>(path: string, { allowStatuses = [] as number[] } = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, { headers: { Accept: "application/json" }, cache: "no-store" });
  if (!response.ok && !allowStatuses.includes(response.status)) {
    throw new ApiError(response.status, `${response.status} ${response.statusText}`);
  }
  return (await response.json()) as T;
}

// 503 still carries a full readiness report in its body.
export const fetchReadiness = () => getJson<ReadinessReport>("/health/ready", { allowStatuses: [503] });
export const fetchSystemInfo = () => getJson<SystemInfo>("/system/info");
