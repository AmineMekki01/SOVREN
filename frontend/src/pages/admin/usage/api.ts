import { request } from "@/lib/api-client";

export interface UsageSummary {
  total_requests: number;
  by_agent: { agent_slug: string; requests: number; credits: number }[];
  by_user: { user_id: string; user_email: string | null; requests: number; credits: number }[];
  by_model: {
    model: string;
    display_name?: string;
    requests: number;
    credits: number;
    billing_class?: "managed" | "customer_hosted" | "unpriced";
  }[];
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
  agent_slug: string;
  model: string;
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
