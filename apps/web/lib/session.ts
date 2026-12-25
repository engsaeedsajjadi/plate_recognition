// Authentication state and the authenticated fetch wrapper.
// Tokens are kept in localStorage; refresh is serialised across tabs because a re-used refresh
// token ends the whole session on the server.

export interface Membership {
  organization_id: string;
  organization_name: string;
  role: string;
  branch_id: string | null;
  permissions: string[];
}

export interface Me {
  id: string;
  email: string;
  full_name: string;
  is_superadmin: boolean;
  memberships: Membership[];
}

interface Tokens {
  access_token: string;
  refresh_token: string;
}

const KEY = "anpr.session";
const ORG_KEY = "anpr.organization";

export class RequestError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

let memory: Tokens | null = null;

function tokens(): Tokens | null {
  const raw = read(KEY);
  if (!raw) return memory;
  try {
    return JSON.parse(raw) as Tokens;
  } catch {
    return null;
  }
}

function save(next: Tokens | null) {
  memory = next;
  try {
    if (next) window.localStorage.setItem(KEY, JSON.stringify(next));
    else window.localStorage.removeItem(KEY);
  } catch {
    /* storage blocked: the session lives only in memory */
  }
}

export function setOrganization(id: string | null) {
  try {
    if (id) window.localStorage.setItem(ORG_KEY, id);
    else window.localStorage.removeItem(ORG_KEY);
  } catch {
    /* ignore */
  }
}

export const getOrganization = () => read(ORG_KEY);
export const hasSession = () => tokens() !== null;

let listeners: (() => void)[] = [];
export function onSignedOut(listener: () => void) {
  listeners.push(listener);
  return () => {
    listeners = listeners.filter((l) => l !== listener);
  };
}

function endSession() {
  save(null);
  listeners.forEach((l) => l());
}

export async function toError(response: Response): Promise<RequestError> {
  let code = "error";
  let message = `${response.status} ${response.statusText}`;
  try {
    const body = await response.json();
    code = body?.error?.code ?? code;
    message = body?.error?.message ?? message;
  } catch {
    /* not JSON */
  }
  return new RequestError(response.status, code, message);
}

async function doRefresh(stale: string): Promise<boolean> {
  const current = tokens();
  if (!current) return false;
  if (current.access_token !== stale) return true; // another tab already refreshed
  const response = await fetch("/api/v1/auth/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: current.refresh_token }),
  });
  if (!response.ok) {
    if (response.status === 401) endSession();
    return false;
  }
  save((await response.json()) as Tokens);
  return true;
}

let pending: Promise<boolean> | null = null;

function refresh(stale: string): Promise<boolean> {
  const run = async (): Promise<boolean> =>
    typeof navigator !== "undefined" && navigator.locks
      ? ((await navigator.locks.request("anpr.refresh", () => doRefresh(stale))) as boolean)
      : doRefresh(stale);
  pending ??= run().finally(() => {
    pending = null;
  });
  return pending;
}

export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const send = () => {
    const headers = new Headers(init.headers);
    const current = tokens();
    if (current) headers.set("Authorization", `Bearer ${current.access_token}`);
    const organization = getOrganization();
    if (organization) headers.set("X-Organization-ID", organization);
    return { token: current?.access_token, promise: fetch(`/api/v1${path}`, { ...init, headers, cache: "no-store" }) };
  };
  const first = send();
  let response = await first.promise;
  if (response.status === 401 && first.token && (await refresh(first.token))) {
    response = await send().promise;
  }
  if (response.status === 401 && first.token) endSession();
  return response;
}

export async function api<T>(path: string, options: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined = options.form;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }
  const response = await apiFetch(path, { method: options.method ?? "GET", headers, body });
  if (!response.ok) throw await toError(response);
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export async function signIn(email: string, password: string): Promise<void> {
  const response = await fetch("/api/v1/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) throw await toError(response);
  setOrganization(null);
  save((await response.json()) as Tokens);
}

export async function signOut(): Promise<void> {
  try {
    await apiFetch("/auth/logout", { method: "POST" });
  } finally {
    setOrganization(null);
    endSession();
  }
}
