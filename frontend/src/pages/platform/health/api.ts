import { request } from "@/lib/api-client";

export interface ServiceHealth {
  status: "ok" | "error";
  detail?: string;
  collections?: number;
}

export interface PlatformStatus {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  services: {
    database: ServiceHealth;
    qdrant: ServiceHealth;
    redis: ServiceHealth;
  };
}

export const platformHealthApi = {
  getPlatformStatus: () => request<PlatformStatus>("/platform/status"),
};
