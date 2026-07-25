import { request } from "@/lib/api-client";

export interface KnowledgeSourceStatus {
  id: string;
  slug: string;
  name: string;
  source_type: string;
  status: string;
  chunk_count: number;
  last_sync_at: string | null;
  connector_name: string | null;
}

export interface ConnectorStatus {
  id: string;
  slug: string;
  name: string;
  connector_type: string;
  created_at: string | null;
}

export interface SystemStatus {
  status: "ok" | "degraded";
  knowledge_sources: KnowledgeSourceStatus[];
  connectors: ConnectorStatus[];
}

export const adminHealthApi = {
  // System Status
  getSystemStatus: () => request<SystemStatus>("/admin/status"),
};
