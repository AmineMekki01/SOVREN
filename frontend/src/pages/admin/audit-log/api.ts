import { request } from "@/lib/api-client";

export interface AuditLogEntry {
  id: string;
  actor_email: string;
  action: string;
  target_type: string;
  target_id: string | null;
  extra: Record<string, unknown> | null;
  created_at: string;
}

export const auditLogApi = {
  // Audit log (read-only)
  getAuditLog: (params?: { action?: string; actor_email?: string; skip?: number; limit?: number }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<AuditLogEntry[]>(`/admin/audit-log${qs}`);
  },
};
