import { request } from "@/lib/api-client";

export type TracingMode = "full" | "masked" | "off";

export type SovereigntyProfile = "frontier_eu_resident" | "eu_sovereign";

export interface LLMSettings {
  id: string;
  tracing_mode: TracingMode;
  sovereignty_profile: SovereigntyProfile;
  include_sovereign_models: boolean;
  eval_judge_model: string | null;
}

export interface LLMSettingsUpdate {
  tracing_mode: TracingMode;
  sovereignty_profile: SovereigntyProfile;
  include_sovereign_models: boolean;
  eval_judge_model?: string | null;
}

export interface ModelOption {
  name: string;
  provider: string;
  label: string;
  jurisdiction: string;
  deep_research_allowed: boolean;
}

export const llmModelsApi = {
  listModels: () => request<ModelOption[]>("/admin/agents/models"),
  getLLMSettings: () => request<LLMSettings>("/admin/llm-settings"),
  updateLLMSettings: (body: LLMSettingsUpdate) =>
    request<LLMSettings>("/admin/llm-settings", { method: "PUT", body: JSON.stringify(body) }),
};
