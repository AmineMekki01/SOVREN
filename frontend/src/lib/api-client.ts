export class ApiError extends Error {
  status: number;
  detail: unknown;
  code?: string;
  retryable: boolean;

  constructor(status: number, message: string, detail?: unknown, code?: string, retryable = false) {
    super(message);
    this.status = status;
    this.detail = detail !== undefined ? detail : message;
    this.code = code;
    this.retryable = retryable;
  }
}

let accessToken: string | null = null;

function getToken(): string | null {
  return accessToken;
}

export function setToken(token: string | null): void {
  accessToken = token;
}

// A 401 from an endpoint that mints a session means bad credentials, not an
// expired token; refreshing on it would turn a failed login into a logout.
const NO_REFRESH_ON_401 = ["/auth/refresh", "/auth/login", "/auth/sso/exchange", "/auth/accept-invite"];

let refreshInFlight: Promise<boolean> | null = null;

let sessionExpiredHandler: (() => void) | null = null;

export function setSessionExpiredHandler(handler: (() => void) | null): void {
  sessionExpiredHandler = handler;
}

/** Trades the refresh cookie for a new access token, coalescing concurrent
 * callers onto one request. Every refresh in the app must go through here:
 * the cookie jar is shared by all tabs and both React StrictMode mounts, so
 * two independent refreshes send the same cookie and the loser arrives one
 * version stale, which the server reads as a stolen token. */
async function tryRefresh(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = fetch("/api/auth/refresh", { method: "POST" })
      .then(async (res) => {
        if (!res.ok) {
          if (res.status === 401 || res.status === 403) sessionExpiredHandler?.();
          return false;
        }
        const body = await res.json();
        setToken(body.access_token);
        return true;
      })
      .catch(() => false)
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

/** Refresh before bounded work if the bearer will expire too soon.
 * The unsigned expiry is only a scheduling hint; the server still authorizes every request.
 */
export async function getFreshToken(minLifetimeSeconds: number): Promise<string | null> {
  const hasLifetime = (token: string) => {
    try {
      const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
      return typeof payload.exp === "number" && Number.isFinite(payload.exp)
        && payload.exp * 1000 - Date.now() > minLifetimeSeconds * 1000;
    } catch { return false; }
  };
  const token = getToken();
  if (!token) return null;
  if (hasLifetime(token)) return token;
  if (!await tryRefresh()) return null;
  const fresh = getToken();
  return fresh && hasLifetime(fresh) ? fresh : null;
}

interface FastApiValidationIssue {
  loc?: Array<string | number>;
  msg?: string;
}

function isValidationIssue(value: unknown): value is FastApiValidationIssue {
  return typeof value === "object" && value !== null && "msg" in value;
}

/** FastAPI's own request-validation errors (a field failed Pydantic
 * validation before the endpoint ever ran) come back as `detail: [{loc,
 * msg, type}, ...]`, not a string -- left alone, that whole struct gets
 * JSON.stringify'd into one unreadable blob. Render each issue as
 * "field.path: message" instead, so the field that's actually wrong is
 * visible without opening devtools. */
function describeValidationErrors(issues: FastApiValidationIssue[]): string {
  return issues
    .map((issue) => {
      const msg = (issue.msg ?? JSON.stringify(issue)).replace(/^Value error, /, "");
      const path = (issue.loc ?? [])
        .filter((part) => part !== "body")
        .map((part, i) => (typeof part === "number" ? `[${part}]` : i === 0 ? String(part) : `.${part}`))
        .join("");
      return path ? `${path}: ${msg}` : msg;
    })
    .join("; ");
}

function authedFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const token = getToken();
  const isFormData = options.body instanceof FormData;
  const desktop = typeof window !== "undefined" && Boolean(window.electronAPI?.localCoding);
  return fetch(`/api${path}`, {
    ...options,
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(desktop ? { "X-Sovren-Client": "desktop" } : {}),
      ...options.headers,
    },
  });
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let res = await authedFetch(path, options);

  if (res.status === 401 && !NO_REFRESH_ON_401.some((p) => path.startsWith(p)) && (await tryRefresh())) {
    res = await authedFetch(path, options);
  }

  if (!res.ok) {
    let message = res.statusText;
    let rawDetail: unknown = message;
    let code: string | undefined;
    let retryable = res.status >= 500;
    try {
      const body = await res.json();
      code = typeof body.code === "string" ? body.code : undefined;
      retryable = typeof body.retryable === "boolean" ? body.retryable : retryable;
      rawDetail = body.context !== undefined ? body.context : body.detail;
      if (Array.isArray(body.issues) && body.issues.every(isValidationIssue)) {
        message = describeValidationErrors(body.issues);
      } else if (typeof body.detail === "string") {
        message = body.detail;
      } else if (Array.isArray(body.detail) && body.detail.every(isValidationIssue)) {
        message = describeValidationErrors(body.detail);
      } else {
        message = JSON.stringify(body.detail);
      }
    } catch {
      // keep statusText
    }
    throw new ApiError(res.status, message, rawDetail, code, retryable);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export async function streamRequest(
  path: string,
  body: unknown,
  signal: AbortSignal,
): Promise<Response> {
  const options = (): RequestInit => ({
    method: "POST",
    body: JSON.stringify(body),
    signal,
  });
  let res = await authedFetch(path, options());
  if (res.status === 401 && (await tryRefresh())) {
    res = await authedFetch(path, options());
  }
  return res;
}

export { getToken, tryRefresh };

// `Agent` (the lightweight chat-facing agent descriptor) and its listing
// endpoint are consumed symmetrically by two unrelated domains — the chat
// plane's agent switcher and the admin usage dashboard's agent filter —
// with no CRUD owner for the resource in either domain. Kept here
// alongside `request`/`ApiError` rather than assigned to one arbitrarily.
export interface Agent {
  slug: string;
  name: string;
  description: string;
  tools: string[] | null;
  allow_uploads: boolean;
  agent_type: string;
  is_router: boolean;
  is_orchestrator: boolean;
  memory_enabled?: boolean;
  model_id?: string | null;
  suggested_prompts: string[];
}

export const coreApi = {
  listAgents: () => request<Agent[]>("/agents"),
};
