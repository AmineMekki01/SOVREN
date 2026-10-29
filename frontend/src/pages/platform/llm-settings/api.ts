import { request } from "@/lib/api-client";

export interface PlatformLLMSettings {
  id: string;
  internal_model_eu_sovereign: string;
  internal_model_frontier: string | null;
  eval_judge_model_eu_sovereign: string;
  eval_judge_model_frontier: string | null;
  vision_model_eu_sovereign: string;
  vision_model_frontier: string | null;
  updated_at: string;
}

export interface PlatformLLMSettingsUpdate {
  internal_model_eu_sovereign: string;
  internal_model_frontier?: string | null;
  eval_judge_model_eu_sovereign: string;
  eval_judge_model_frontier?: string | null;
  vision_model_eu_sovereign: string;
  vision_model_frontier?: string | null;
}

export interface PlatformModelOption {
  name: string;
  provider: string;
  label: string;
  jurisdiction: string;
  status?: "active" | "deprecated";
}

export interface PlatformModelOptions {
  eu_sovereign: PlatformModelOption[];
  frontier: PlatformModelOption[];
}

export const platformLlmSettingsApi = {
  getPlatformLlmSettings: () => request<PlatformLLMSettings>("/platform/llm-settings"),
  updatePlatformLlmSettings: (body: PlatformLLMSettingsUpdate) =>
    request<PlatformLLMSettings>("/platform/llm-settings", { method: "PUT", body: JSON.stringify(body) }),
  listPlatformLlmModels: () => request<PlatformModelOptions>("/platform/llm-settings/models"),
};
