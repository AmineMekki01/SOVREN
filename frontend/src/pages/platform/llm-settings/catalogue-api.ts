import {request} from "@/lib/api-client";

export type Provider = "openai" | "anthropic" | "mistral" | "scaleway";
export type ModelStatus = "pending" | "active" | "deprecated" | "retired";
export interface ModelDraft {
  id: string; provider: Provider; provider_model_id: string; label: string; status: ModelStatus;
  context_window: number | null; max_output_tokens: number | null;
  cost_per_1k_in: number | null; cost_per_1k_out: number | null;
  cost_per_1k_cache_read?: number | null; cost_per_1k_cache_write?: number | null;
  cache_write_rates?: Partial<Record<"5m" | "1h" | "30m" | "12h", number>>;
  supports_tools: boolean; supports_images: boolean; supports_reasoning_effort: boolean;
  default_reasoning_effort: string; reasoning_efforts?: string[];
  use_responses_api: boolean; emits_reasoning: boolean; open_weight: boolean;
  expected_revision?: number;
}
export interface CatalogueModel extends ModelDraft {
  revision: number; profile: string; last_seen_at: string | null;
}
export interface Catalogue {
  generation: number; default_model_id: string; models: CatalogueModel[];
  providers: {id: Provider; configured: boolean; automatic_sync?: boolean; last_sync_at?: string; last_error?: string}[];
}
export const catalogueApi = {
  list: () => request<Catalogue>("/platform/model-catalogue"),
  save: (draft: ModelDraft, existing: boolean) => request<CatalogueModel>(
    `/platform/model-catalogue/models${existing ? "/" + encodeURIComponent(draft.id) : ""}`,
    {method: existing ? "PUT" : "POST", body: JSON.stringify({
      ...draft, reasoning_efforts: draft.reasoning_efforts?.length ? draft.reasoning_efforts : undefined,
    })},
  ),
  discover: (provider: Provider) => request<{added: number; observed: number}>(
    `/platform/model-catalogue/providers/${provider}/sync`, {method: "POST"},
  ),
  controls: (generation: number, default_model_id: string, automatic_sync: Partial<Record<Provider, boolean>>) =>
    request("/platform/model-catalogue/settings", {method: "PUT", body: JSON.stringify({generation, default_model_id, automatic_sync})}),
};
