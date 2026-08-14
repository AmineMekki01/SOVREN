import { request } from "@/lib/api-client";

export type TracingMode = "full" | "masked" | "off";

export type SovereigntyProfile = "frontier_eu_resident" | "eu_sovereign";

export interface LLMSettings {
  id: string;
  tracing_mode: TracingMode;
  sovereignty_profile: SovereigntyProfile;
  include_sovereign_models: boolean;
}

export interface LLMSettingsUpdate {
  tracing_mode: TracingMode;
  sovereignty_profile: SovereigntyProfile;
  include_sovereign_models: boolean;
}

export interface ModelCostEstimate {
  quick: number;
  mid: number;
  deep: number;
  quick_with_search: number;
  mid_with_search: number;
  deep_with_search: number;
}

export interface ModelOption {
  name: string;
  provider: string;
  label: string;
  jurisdiction: string;
  deep_research_allowed: boolean;
  context_window: number;
  max_output_tokens: number;
  selectable: boolean;
  cost_estimate: ModelCostEstimate | null;
}

export const llmModelsApi = {
  listModels: (opts?: { all?: boolean }) =>
    request<ModelOption[]>(opts?.all ? "/admin/agents/models?all=true" : "/admin/agents/models"),
  getLLMSettings: () => request<LLMSettings>("/admin/llm-settings"),
  updateLLMSettings: (body: LLMSettingsUpdate) =>
    request<LLMSettings>("/admin/llm-settings", { method: "PUT", body: JSON.stringify(body) }),
};
