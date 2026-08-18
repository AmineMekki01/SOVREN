import { request } from "@/lib/api-client";

export interface AdoptionPoint {
  date: string;
  agent_slug: string;
  active_users: number;
  conversations: number;
}

export interface AgentModelBreakdown {
  agent_slug: string;
  model: string;
  requests: number;
  credits: number;
}

export interface FeedbackTrendPoint {
  date: string;
  agent_slug: string;
  thumbs_up: number;
  thumbs_down: number;
}

export interface ErrorRatePoint {
  date: string;
  agent_slug: string;
  total: number;
  errors: number;
}

export interface RetentionPoint {
  agent_slug: string;
  weeks_since_first_use: number;
  retained_pct: number;
  cohort_size: number;
}

export interface AdoptionSummaryPoint {
  agent_slug: string;
  active_users: number;
  conversations: number;
}

export interface AdoptionSummary {
  tenant_user_count: number;
  by_agent: AdoptionSummaryPoint[];
}

function qs(params: Record<string, string | number | undefined>): string {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined);
  return entries.length
    ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)])).toString()}`
    : "";
}

export const analyticsApi = {
  getAdoption: (params?: { days?: number }) =>
    request<AdoptionPoint[]>(`/admin/usage/adoption${qs(params || {})}`),
  getAdoptionSummary: (params?: { days?: number }) =>
    request<AdoptionSummary>(`/admin/usage/adoption-summary${qs(params || {})}`),
  getModelBreakdownByAgent: (params?: { start_date?: string; end_date?: string }) =>
    request<AgentModelBreakdown[]>(`/admin/usage/model-breakdown-by-agent${qs(params || {})}`),
  getFeedbackTrend: (params?: { days?: number }) =>
    request<FeedbackTrendPoint[]>(`/admin/feedback/trend${qs(params || {})}`),
  getErrorRate: (params?: { days?: number }) =>
    request<ErrorRatePoint[]>(`/admin/usage/error-rate${qs(params || {})}`),
  getRetention: (params?: { weeks?: number }) =>
    request<RetentionPoint[]>(`/admin/usage/retention${qs(params || {})}`),
};
