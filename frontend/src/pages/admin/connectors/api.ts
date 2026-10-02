import { request } from "@/lib/api-client";

export interface Connector {
  id: string;
  slug: string;
  name: string;
  connector_type: string;
  secret_id: string | null;
  secret_name: string | null;
  config: Record<string, unknown> | null;
  created_at: string;
}

export interface ConnectorCreate {
  slug: string;
  name: string;
  connector_type: string;
  secret_id: string | null;
  config?: Record<string, unknown> | null;
}

export interface ConnectorUpdate {
  name?: string;
  secret_id?: string | null;
  config?: Record<string, unknown> | null;
}

export interface ConnectorTestResult {
  ok: boolean;
  detail: string | null;
}

export interface McpDiscoveredTool {
  name: string;
  description: string;
  input_schema: Record<string, unknown>;
  read_only_hint: boolean;
  supported: boolean;
  reason: string | null;
  schema_hash: string | null;
  suggested_slug: string;
  imported_slug: string | null;
}

export interface McpImportedTool {
  slug: string;
  name: string;
  tool_name: string;
}

export interface McpImportResult {
  imported: McpImportedTool[];
  already_imported: McpImportedTool[];
}

export interface McpImportRequest {
  tool_names: string[];
  acknowledge_risks: boolean;
  schema_hashes: Record<string, string>;
}

export const connectorsApi = {
  listConnectors: () => request<Connector[]>("/admin/connectors"),
  createConnector: (body: ConnectorCreate) =>
    request<Connector>("/admin/connectors", { method: "POST", body: JSON.stringify(body) }),
  updateConnector: (slug: string, body: ConnectorUpdate) =>
    request<Connector>(`/admin/connectors/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteConnector: (slug: string) =>
    request<void>(`/admin/connectors/${encodeURIComponent(slug)}`, { method: "DELETE" }),
  testConnector: (slug: string) =>
    request<ConnectorTestResult>(`/admin/connectors/${encodeURIComponent(slug)}/test`, { method: "POST" }),
  listMcpTools: (slug: string) =>
    request<McpDiscoveredTool[]>(`/admin/connectors/${encodeURIComponent(slug)}/mcp-tools`),
  importMcpTools: (slug: string, body: McpImportRequest) =>
    request<McpImportResult>(`/admin/connectors/${encodeURIComponent(slug)}/mcp-tools/import`, { method: "POST", body: JSON.stringify(body) }),
};
