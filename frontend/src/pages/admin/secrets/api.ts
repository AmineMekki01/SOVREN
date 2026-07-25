import { request } from "@/lib/api-client";

export interface Secret {
  id: string;
  slug: string;
  name: string;
  secret_type: string;
  connector_count: number;
  created_at: string;
  updated_at: string;
}

export interface SecretDetail extends Secret {
  non_sensitive_credentials: Record<string, unknown>;
}

export interface SecretCreate {
  slug: string;
  name: string;
  secret_type: string;
  credentials: Record<string, unknown>;
}

export interface SecretUpdate {
  name?: string;
  credentials?: Record<string, unknown>;
}

export const secretsApi = {
  listSecrets: () => request<Secret[]>("/admin/secrets"),
  createSecret: (body: SecretCreate) =>
    request<Secret>("/admin/secrets", { method: "POST", body: JSON.stringify(body) }),
  getSecret: (slug: string) =>
    request<SecretDetail>(`/admin/secrets/${encodeURIComponent(slug)}`),
  updateSecret: (slug: string, body: SecretUpdate) =>
    request<Secret>(`/admin/secrets/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteSecret: (slug: string) =>
    request<void>(`/admin/secrets/${encodeURIComponent(slug)}`, { method: "DELETE" }),
};
