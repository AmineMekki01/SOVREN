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
  context_window: number;
  max_output_tokens: number;
  selectable: boolean;
  status?: "active" | "deprecated";
  cost_estimate: ModelCostEstimate | null;
}

export interface LLMConnectionModel {
  id: string;
  external_model_id: string;
  label: string;
  context_window: number;
  supports_tools: boolean;
  enabled: boolean;
}

export interface LLMConnection {
  id: string;
  name: string;
  base_url: string;
  has_api_key: boolean;
  enabled: boolean;
  models: LLMConnectionModel[];
}

export const llmModelsApi = {
  listModels: (opts?: { all?: boolean }) =>
    request<ModelOption[]>(opts?.all ? "/admin/agents/models?all=true" : "/admin/agents/models"),
  getLLMSettings: () => request<LLMSettings>("/admin/llm-settings"),
  updateLLMSettings: (body: LLMSettingsUpdate) =>
    request<LLMSettings>("/admin/llm-settings", { method: "PUT", body: JSON.stringify(body) }),
  listLLMConnections: () => request<LLMConnection[]>("/admin/llm-connections"),
  createLLMConnection: (body: { name: string; base_url: string; api_key: string }) =>
    request<Omit<LLMConnection, "models">>("/admin/llm-connections", { method: "POST", body: JSON.stringify(body) }),
  testLLMConnection: (id: string) =>
    request<{ ok: boolean; models: string[] }>(`/admin/llm-connections/${id}/test`, { method: "POST" }),
  addLLMConnectionModel: (id: string, body: { external_model_id: string; label: string; context_window: number; supports_tools: boolean }) =>
    request<LLMConnectionModel>(`/admin/llm-connections/${id}/models`, { method: "POST", body: JSON.stringify(body) }),
  deleteLLMConnection: (id: string) =>
    request<void>(`/admin/llm-connections/${id}`, { method: "DELETE" }),
};
