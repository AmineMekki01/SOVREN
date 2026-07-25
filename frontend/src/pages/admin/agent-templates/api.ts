import { request } from "@/lib/api-client";
import type { AgentSetting } from "@/pages/admin/agents/api";

export interface AgentTemplate {
  id: string;
  name: string;
  description: string | null;
  tags: string[];
}

export interface AgentTemplateDetail extends AgentTemplate {
  agent_config: Record<string, unknown>;
  workflows: Array<Record<string, unknown>>;
}

export interface AgentTemplateDeployRequest {
  slug: string;
  name?: string;
  description?: string;
}

export const agentTemplatesApi = {
  listAgentTemplates: () => request<AgentTemplate[]>("/admin/agent-templates"),
  getAgentTemplate: (id: string) => request<AgentTemplateDetail>(`/admin/agent-templates/${encodeURIComponent(id)}`),
  deployAgentTemplate: (id: string, body: AgentTemplateDeployRequest) =>
    request<AgentSetting>(`/admin/agent-templates/${encodeURIComponent(id)}/deploy`, { method: "POST", body: JSON.stringify(body) }),
};
