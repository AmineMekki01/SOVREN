import { request } from "@/lib/api-client";

export interface PlatformAttachmentRetention {
  tenant_id: string;
  tenant_name: string;
  retention_days: number;
  overdue_attachments: number;
}

export const platformAttachmentRetentionApi = {
  listPlatformAttachmentRetention: () => request<PlatformAttachmentRetention[]>("/platform/attachment-retention"),
};
