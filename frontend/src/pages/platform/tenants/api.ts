import { request } from "@/lib/api-client";

/** Which jurisdiction a tenant's inference runs under. */
export type TenantStatus = "active" | "suspended";

/** Cross-tenant aggregates. Counts only — the platform plane never receives
 *  customer content (messages, documents, memories, emails). */
export interface TenantMetrics {
  users: number;
  conversations: number;
  messages: number;
  documents: number;
  tokens_30d: number;
  cost_30d_usd: number;
  credits_used_30d: number;
  credits_value_eur_30d: number;
  last_activity_at: string | null;
}

export interface TenantBilling {
  contract_price_eur: number;
  seats: number;
  mrr_eur: number;
  cogs_30d_eur: number;
  margin_eur: number;
  margin_pct: number | null;
  fx_rate: number;
}

export interface TenantOut {
  id: string;
  slug: string;
  name: string;
  status: string;
  created_at: string;
  workflow_http_timeout_max_seconds?: number;
  sovereignty_profile: string;
  metrics: TenantMetrics;
  billing: TenantBilling;
}

/** What a proposed contract-price change would do to a tenant's credit cap,
 *  computed against usage already accrued this calendar month. */
export interface TenantCreditPreview {
  used_eur: number;
  current_cap_eur: number;
  new_cap_eur: number;
  new_monthly_credits: number;
  overage_enabled: boolean;
  would_exceed_cap: boolean;
}

export const platformTenantsApi = {
  listTenants: () => request<TenantOut[]>("/platform/tenants"),
  updateTenantStatus: (id: string, status: TenantStatus) =>
    request<TenantOut>(`/platform/tenants/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  getTenantCreditPreview: (id: string, contractPriceEur: number) =>
    request<TenantCreditPreview>(
      `/platform/tenants/${id}/credit-preview?contract_price_eur=${encodeURIComponent(contractPriceEur)}`
    ),
  updateTenantBilling: (
    id: string,
    body: {
      contract_price_eur: number;
    },
  ) =>
    request<TenantOut>(`/platform/tenants/${id}/billing`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  updateTenantWorkflowHttpSettings: (id: string, maxTimeoutSeconds: number) =>
    request<TenantOut>(`/platform/tenants/${id}/workflow-http-settings`, {
      method: "PATCH",
      body: JSON.stringify({ max_timeout_seconds: maxTimeoutSeconds }),
    }),
  purgeTenant: (id: string, confirmSlug: string) =>
    request<{ task_id: string; status: string }>(`/platform/tenants/${id}/purge`, {
      method: "POST",
      body: JSON.stringify({ confirm_slug: confirmSlug }),
    }),
};
