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
  last_activity_at: string | null;
}

export interface TenantBilling {
  platform_fee_eur: number;
  seat_price_eur: number;
  seats: number;
  mrr_eur: number;
  cogs_30d_eur: number;
  margin_eur: number;
  margin_pct: number | null;
  fx_rate: number;
  /** EUR of provider cost included per seat per month, per metered tier.
   *  Two tiers, not one: the metered price range spans ~10x on its own. */
  plus_allowance_eur_per_seat: number;
  pro_allowance_eur_per_seat: number;
  /** Worst case: every seat spends its full allowance on both tiers. */
  max_cogs_eur: number;
  min_margin_pct: number | null;
}

export interface TenantOut {
  id: string;
  slug: string;
  name: string;
  status: string;
  created_at: string;
  sovereignty_profile: string;
  metrics: TenantMetrics;
  billing: TenantBilling;
}

export const platformTenantsApi = {
  listTenants: () => request<TenantOut[]>("/platform/tenants"),
  updateTenantStatus: (id: string, status: TenantStatus) =>
    request<TenantOut>(`/platform/tenants/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  updateTenantBilling: (
    id: string,
    body: {
      platform_fee_eur: number;
      seat_price_eur: number;
      plus_allowance_eur_per_seat: number;
      pro_allowance_eur_per_seat: number;
    },
  ) =>
    request<TenantOut>(`/platform/tenants/${id}/billing`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  purgeTenant: (id: string, confirmSlug: string) =>
    request<{ task_id: string; status: string }>(`/platform/tenants/${id}/purge`, {
      method: "POST",
      body: JSON.stringify({ confirm_slug: confirmSlug }),
    }),
};
