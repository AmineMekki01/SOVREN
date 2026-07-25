import { request } from "@/lib/api-client";

export interface UsageSummary {
  total_tokens: number;
  total_cost_usd: number;
  total_requests: number;
  input_tokens: number;
  output_tokens: number;
  by_agent: { agent_slug: string; tokens: number; cost: number; requests: number }[];
  by_user: { user_id: string; user_email: string | null; tokens: number; cost: number; requests: number }[];
  by_model: { model: string; tokens: number; cost: number; requests: number }[];
}

export interface UsageTimeseriesPoint {
  date: string;
  total_tokens: number;
  total_cost_usd: number;
  request_count: number;
}

export interface RecentUsageItem {
  id: string;
  user_email: string | null;
  agent_slug: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface TokenBudgetOut {
  id: string;
  scope: string;
  scope_id: string;
  monthly_cost_limit_usd: number;
  created_at: string;
  updated_at: string;
}

export interface TokenBudgetCreate {
  scope: string;
  scope_id: string;
  monthly_cost_limit_usd: number;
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
  getRecentUsage: (params?: { limit?: number; offset?: number; agent_slug?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<RecentUsageItem[]>(`/admin/usage/recent${qs}`);
  },
  getBudgets: () =>
    request<TokenBudgetOut[]>(`/admin/usage/budgets`),
  upsertBudget: (body: TokenBudgetCreate) =>
    request<TokenBudgetOut>(`/admin/usage/budgets`, { method: "PUT", body: JSON.stringify(body) }),
  deleteBudget: (budgetId: string) =>
    request<void>(`/admin/usage/budgets/${encodeURIComponent(budgetId)}`, { method: "DELETE" }),
};
