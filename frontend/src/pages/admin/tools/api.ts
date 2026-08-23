import { request } from "@/lib/api-client";

export interface ToolDefinition {
  id: string;
  slug: string;
  name: string;
  description: string;
  handler_key: string;
  connector_slug?: string | null;
  resource_scope?: Record<string, unknown> | null;
  input_schema: Record<string, unknown> | null;
  category: string;
  read_only: boolean;
  is_enabled: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface ToolDefinitionCreate {
  slug: string;
  name: string;
  description: string;
  handler_key: string;
  connector_slug?: string | null;
  resource_scope?: Record<string, unknown> | null;
  input_schema?: Record<string, unknown> | null;
  category?: string;
  read_only?: boolean;
  is_enabled?: boolean;
}

export interface RegisteredToolHandler {
  handler_key: string;
  name: string;
  description: string;
  category: string;
  read_only: boolean;
}

export const toolDefinitionsApi = {
  listToolDefinitions: () => request<ToolDefinition[]>("/admin/tool-definitions"),
  listRegisteredToolHandlers: () => request<RegisteredToolHandler[]>("/admin/tool-definitions/handlers"),
  createToolDefinition: (body: ToolDefinitionCreate) =>
    request<ToolDefinition>("/admin/tool-definitions", { method: "POST", body: JSON.stringify(body) }),
  updateToolDefinition: (slug: string, body: Partial<ToolDefinitionCreate>) =>
    request<ToolDefinition>(`/admin/tool-definitions/${encodeURIComponent(slug)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteToolDefinition: (slug: string) =>
    request<void>(`/admin/tool-definitions/${encodeURIComponent(slug)}`, { method: "DELETE" }),
};
