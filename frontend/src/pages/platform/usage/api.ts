import { request } from "@/lib/api-client";

export interface PlatformUsageByTenant {
  tenant_id: string;
  tenant_slug: string;
  tenant_name: string;
  tokens: number;
  cost: number;
  provider_cost_eur: number;
  billed_cost_eur: number;
  requests: number;
  credits: number;
  credits_value_eur: number;
}

export interface PlatformUsageByProvider {
  provider: string;
  operation: string;
  billing_class: string;
  cost_status: string;
  requests: number;
  provider_cost_usd: number;
  provider_cost_eur: number;
  billed_cost_eur: number;
  credits: number;
  unpriced_records: number;
}

export interface PlatformUsageSummary {
  total_tokens: number;
  total_cost_usd: number;
  total_billed_cost_eur: number;
  total_requests: number;
  input_tokens: number;
  output_tokens: number;
  credits_used: number;
  credits_value_eur: number;
  unpriced_records: number;
  by_tenant: PlatformUsageByTenant[];
  by_provider: PlatformUsageByProvider[];
  cache_usage?: {
    reported_calls: number; unreported_calls: number; reported_input_tokens: number;
    cache_read_tokens: number; cache_write_tokens: number; reasoning_tokens: number;
    hit_rate_pct: number | null;
  };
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
