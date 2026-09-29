import { request } from "@/lib/api-client";

export interface TraceObservation {
  id: string;
  type: string;
  name: string | null;
  model: string | null;
  input: unknown | null;
  output: unknown | null;
  start_time: string;
  end_time: string | null;
  latency: number | null;
  level: string;
  status_message: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  cost: number | null;
  cost_credits: number | null;
  parent_observation_id: string | null;
  metadata: Record<string, unknown> | null;
}

export interface TraceDetail {
  id: string;
  name: string | null;
  timestamp: string;
  latency: number | null;
  total_cost: number | null;
  total_credits: number | null;
  input: unknown | null;
  output: unknown | null;
  observations: TraceObservation[];
  conversation_id: string | null;
  agent_id: string | null;
}

export const tracesApi = {
  // Trace viewer (tenant-scoped proxy — admins never get direct Langfuse access)
  getMessageTrace: (messageId: string) =>
    request<TraceDetail>(`/admin/messages/${encodeURIComponent(messageId)}/trace`),
  getEvalResultTrace: (agentSlug: string, runId: string, resultId: string) =>
    request<TraceDetail>(
      `/admin/agents/${encodeURIComponent(agentSlug)}/eval-runs/${runId}/results/${resultId}/trace`,
    ),
};
