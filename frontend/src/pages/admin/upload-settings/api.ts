import { request } from "@/lib/api-client";

export interface UploadSettings {
  id: string;
  enabled: boolean;
  s3_connector_id: string | null;
  s3_bucket: string;
  s3_base_prefix: string;
  retention_days: number;
  max_file_size_mb: number;
  encryption: string;
}

export interface UploadSettingsUpdate {
  enabled?: boolean;
  confirm_disable?: boolean;
  s3_connector_id?: string | null;
  s3_bucket?: string;
  s3_base_prefix?: string;
  retention_days?: number;
  max_file_size_mb?: number;
  encryption?: string;
}

export const uploadSettingsApi = {
  getUploadSettings: () => request<UploadSettings>("/admin/upload-settings"),
  updateUploadSettings: (body: UploadSettingsUpdate) =>
    request<UploadSettings>("/admin/upload-settings", { method: "PUT", body: JSON.stringify(body) }),
};
