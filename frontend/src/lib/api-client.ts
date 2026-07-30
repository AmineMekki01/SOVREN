export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail !== undefined ? detail : message;
  }
}

function getToken(): string | null {
  return localStorage.getItem("token");
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const isFormData = options.body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    ...options,
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (!res.ok) {
    let message = res.statusText;
    let rawDetail: unknown = message;
    try {
      const body = await res.json();
      rawDetail = body.detail;
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      // keep statusText
    }
    throw new ApiError(res.status, message, rawDetail);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export { getToken };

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
  suggested_prompts: string[];
}

export const coreApi = {
  listAgents: () => request<Agent[]>("/agents"),
};
