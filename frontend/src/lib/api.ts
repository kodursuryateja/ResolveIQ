const TOKEN_KEY = "resolveiq.token";
const SESSION_KEY = "resolveiq.session";

export interface ApiErrorShape {
  status: number;
  code: string;
  message: string;
  fields?: { loc: string; msg: string }[];
}

export class ApiError extends Error {
  status: number;
  code: string;
  fields?: { loc: string; msg: string }[];

  constructor({ status, code, message, fields }: ApiErrorShape) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function cachedSession<T>(): T | null {
  const raw = localStorage.getItem(SESSION_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function cacheSession(value: unknown | null) {
  if (value) localStorage.setItem(SESSION_KEY, JSON.stringify(value));
  else localStorage.removeItem(SESSION_KEY);
}

const BASE = import.meta.env.VITE_API_BASE_URL ?? "/api";

async function parseError(response: Response): Promise<ApiError> {
  let body: any = null;
  try {
    body = await response.json();
  } catch {
    /* non-JSON error */
  }
  const err = body?.error ?? {};
  return new ApiError({
    status: response.status,
    code: err.code ?? `http_${response.status}`,
    message:
      err.message ??
      (response.status === 401
        ? "Your session has expired. Please sign in again."
        : response.status === 403
          ? "You do not have permission to perform this action."
          : `Request failed (${response.status}).`),
    fields: err.fields,
  });
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  formData?: FormData;
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body: BodyInit | undefined;
  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method: options.method ?? "GET",
      headers,
      body,
      signal: options.signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError({
      status: 0,
      code: "network_error",
      message: "Cannot reach the ResolveIQ API. Is the backend running?",
    });
  }

  if (response.status === 401 && !path.startsWith("/auth/login")) {
    setToken(null);
    cacheSession(null);
    if (!window.location.pathname.startsWith("/login")) {
      window.location.assign("/login");
    }
    throw await parseError(response);
  }

  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) return (await response.json()) as T;
  return (await response.text()) as unknown as T;
}

export const apiBase = BASE;
