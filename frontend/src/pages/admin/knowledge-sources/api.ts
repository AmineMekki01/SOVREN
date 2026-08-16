import { request } from "@/lib/api-client";

export interface KnowledgeSource {
  id: string;
  slug: string;
  name: string;
  source_type: string;
  config: Record<string, unknown> | null;
  status: string;
  last_sync_at: string | null;
  chunk_count: number;
  error_count: number;
  connector_id: string | null;
  created_at: string;
}

export interface KnowledgeSourceCreate {
  slug: string;
  name: string;
  source_type: string;
  config?: Record<string, unknown>;
  connector_id?: string | null;
}

export interface SyncDocumentStatus {
  source_id: string;
  title: string;
  chunk_count: number;
  source_modified_at: string | null;
  ingested_at: string | null;
  source_type: string | null;
  file_name: string | null;
  source_url: string | null;
}

export interface SyncStatusOut {
  slug: string;
  status: string;
  last_sync_at: string | null;
  chunk_count: number;
  document_count: number;
  documents: SyncDocumentStatus[];
}

export interface NotionResource {
  id: string;
  name: string;
  type: string;
  url: string | null;
}

export interface S3Bucket {
  name: string;
  created_at: string | null;
}

export interface GDriveResource {
  id: string;
  name: string;
  type: string;
  mime_type: string | null;
  url: string | null;
}

export const knowledgeSourcesApi = {
  listKnowledgeSources: () => request<KnowledgeSource[]>("/admin/knowledge-sources"),
  createKnowledgeSource: (body: KnowledgeSourceCreate) =>
    request<KnowledgeSource>("/admin/knowledge-sources", { method: "POST", body: JSON.stringify(body) }),
  deleteKnowledgeSource: (slug: string) =>
    request<void>(`/admin/knowledge-sources/${encodeURIComponent(slug)}`, { method: "DELETE" }),
  updateKnowledgeSource: (slug: string, body: { name?: string; connector_id?: string | null; config?: Record<string, unknown> }) =>
    request<KnowledgeSource>(`/admin/knowledge-sources/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  syncKnowledgeSource: (slug: string) =>
    request<{ task_id: string; status: string }>(`/admin/knowledge-sources/${encodeURIComponent(slug)}/sync`, { method: "POST" }),
  getSyncStatus: (slug: string) =>
    request<SyncStatusOut>(`/admin/knowledge-sources/${encodeURIComponent(slug)}/sync-status`),

  // Browse Notion from connector
  listNotionDatabases: (connectorSlug: string) =>
    request<NotionResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/notion/databases`),
  listNotionPages: (connectorSlug: string) =>
    request<NotionResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/notion/pages`),

  // Browse S3 from connector
  listS3Buckets: (connectorSlug: string) =>
    request<S3Bucket[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/s3/buckets`),

  // Browse Google Drive from connector
  listGDriveRoot: (connectorSlug: string) =>
    request<GDriveResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/gdrive/folders`),
  listGDriveChildren: (connectorSlug: string, folderId: string) =>
    request<GDriveResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/gdrive/folders/${encodeURIComponent(folderId)}/children`),
};
