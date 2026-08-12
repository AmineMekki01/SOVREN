import { request } from "@/lib/api-client";

export interface PlatformUsageByTenant {
  tenant_id: string;
  tenant_slug: string;
  tenant_name: string;
  tokens: number;
  cost: number;
  requests: number;
  credits: number;
  credits_value_eur: number;
}

export interface PlatformUsageSummary {
  total_tokens: number;
  total_cost_usd: number;
  total_requests: number;
  input_tokens: number;
  output_tokens: number;
  credits_used: number;
  credits_value_eur: number;
  by_tenant: PlatformUsageByTenant[];
}

export interface PlatformUsageTimeseriesPoint {
  date: string;
  total_tokens: number;
  total_cost_usd: number;
  request_count: number;
}

export const platformUsageApi = {
  getPlatformUsageSummary: (params?: { start_date?: string; end_date?: string; tenant_id?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<PlatformUsageSummary>(`/platform/usage/summary${qs}`);
  },
  getPlatformUsageTimeseries: (params?: { days?: number; tenant_id?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<PlatformUsageTimeseriesPoint[]>(`/platform/usage/timeseries${qs}`);
  },
};
