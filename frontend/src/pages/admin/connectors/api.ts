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
  secret_id: string;
  config?: Record<string, unknown> | null;
}

export interface ConnectorUpdate {
  name?: string;
  secret_id?: string;
  config?: Record<string, unknown> | null;
}

export interface ConnectorTestResult {
  ok: boolean;
  detail: string | null;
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
};
