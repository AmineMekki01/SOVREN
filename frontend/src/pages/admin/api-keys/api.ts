import { request } from "@/lib/api-client";

export interface AgentApiKey {
  id: string;
  agent_slug: string;
  name: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface AgentApiKeyCreated extends AgentApiKey {
  key: string;
}

export interface AgentApiKeyCreate {
  agent_slug: string;
  name: string;
}

export const agentApiKeysApi = {
  listApiKeys: () => request<AgentApiKey[]>("/admin/agent-api-keys"),
  createApiKey: (body: AgentApiKeyCreate) =>
    request<AgentApiKeyCreated>("/admin/agent-api-keys", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  revokeApiKey: (id: string) =>
    request<AgentApiKey>(`/admin/agent-api-keys/${encodeURIComponent(id)}/revoke`, {
      method: "POST",
    }),
  deleteApiKey: (id: string) =>
    request<void>(`/admin/agent-api-keys/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
};
