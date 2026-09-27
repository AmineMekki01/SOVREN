import { request } from "@/lib/api-client";

export interface UsageSummary {
  total_requests: number;
  by_agent: { agent_slug: string; requests: number; credits: number }[];
  by_user: { user_id: string | null; user_email: string | null; actor_type: string; actor_id: string | null; requests: number; credits: number }[];
  by_model: {
    model: string;
    provider: string;
    display_name?: string;
    requests: number;
    credits: number;
    provider_cost_usd: number;
    provider_cost_eur: number;
    unpriced_records: number;
    cost_status: string;
    billing_class: "legacy" | "managed" | "customer_hosted" | "unpriced";
  }[];
  by_provider: {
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
  }[];
  unpriced_records: number;
  credits_used: number;
  credits_included: number;
  used_pct: number;
  overage_enabled: boolean;
}

export interface CreditPlan {
  monthly_credits: number;
  alert_threshold_pct: number;
  overage_enabled: boolean;
}

export interface UsageTimeseriesPoint {
  date: string;
  request_count: number;
  credits: number;
}

export interface RecentUsageItem {
  id: string;
  user_email: string | null;
  actor_type: string;
  actor_id: string | null;
  agent_slug: string;
  model: string;
  models: string[];
  display_name?: string | null;
  created_at: string;
  call_count: number;
  credits: number;
}

export const usageApi = {
  // Token Usage
  getUsageSummary: (params?: { start_date?: string; end_date?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<UsageSummary>(`/admin/usage/summary${qs}`);
  },
  getUsageTimeseries: (params?: { days?: number; agent_slug?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<UsageTimeseriesPoint[]>(`/admin/usage/timeseries${qs}`);
  },
  getRecentUsage: (params?: { limit?: number; offset?: number; agent_slug?: string; user_id?: string; model?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<RecentUsageItem[]>(`/admin/usage/recent${qs}`);
  },
  getCreditPlan: () => request<CreditPlan>("/admin/usage/credit-plan"),
  updateCreditPlan: (body: CreditPlan) =>
    request<CreditPlan>("/admin/usage/credit-plan", { method: "PUT", body: JSON.stringify(body) }),
};
