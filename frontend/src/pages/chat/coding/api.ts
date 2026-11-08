import { request } from '@/lib/api-client';
export interface CodingRepository { id: string; name: string; repository: string; default_branch: string; provider: string; agent_slug: string; agent_name: string; connection_type?: "personal" | "organization" | "local"; git_status?: "none" | "unborn" | "ready"; active_conversation_id?:string|null }
export interface CodingAgent { slug: string; name: string; model_id?: string }
export interface CodingModel { id: string; label: string; provider: string; context_window: number; reasoning_efforts: string[]; default_reasoning_effort: string }
export interface PersonalRepositoryInput { agent_slug: string; provider: "github" | "gitlab"; repository: string; default_branch: string; base_url?: string; token: string }
export interface CodingOperation { id: string; operation: string; detail: string; status: string; result: { stdout?: string; error?: string; exit_code?: number; output_truncated?: boolean }; created_at: string }
export interface CodingWorkspace { id: string; conversation_id: string; repository: string; base_branch: string; base_commit: string; working_branch: string; agent_slug: string; status: string; connector_id?: string | null; personal_repository_id?: string | null; review_url?: string; execution_kind?: "server" | "local"; git_status?: "none" | "unborn" | "ready" | "unknown"; git_branch?: string; git_commit?: string; git_metadata_error?: string; operations: CodingOperation[]; ownership_generation?:number }
export interface CodingReview { revision: string; files: { path: string; status: string; binary: boolean }[]; diff: string; truncated: boolean; error?: string }
export interface CacheSummary {calls:number; input_tokens:number; output_tokens:number; cache_read_tokens:number|null;cache_write_tokens:number|null;reasoning_tokens:number|null;reported_calls:number;unreported_calls:number;cache_share_pct:number|null;unpriced_calls?:number;billed_cost_eur?:number|null;credits?:number|null;provider_cost_usd?:number|null;model?:string}
export interface CodingUsage {summary:CacheSummary;by_model:CacheSummary[];recent_calls:{id:string;model:string;operation:string;created_at:string;input_tokens:number;output_tokens:number;cache_read_tokens:number|null;cache_write_tokens:number|null;reasoning_tokens:number|null;cost_status?:string;cost_source?:string;billed_cost_eur?:number|null;provider_cost_usd?:number|null}[]}
export interface RuntimeJob {job_id:string;job_kind:'command'|'server';state:string;command:string;cwd:string;stdout:string;exit_code?:number;error?:string;output_truncated?:boolean}
export interface CodingActionEvidence { call_id:string; operation:string; input:Record<string,string|number|boolean>; input_truncated:boolean; output:string|null; total_chars:number; next_offset:number|null; output_limited:boolean; redacted:boolean; edit_diff:string|null; files?:{path:string;status:string;binary:boolean}[]|null }
const path = (id: string) => `/coding/conversations/${encodeURIComponent(id)}`;
export const codingApi = {
  actionEvidence: (id:string,message:string,call:string,start=0,signal?:AbortSignal) => request<CodingActionEvidence>(`${path(id)}/messages/${encodeURIComponent(message)}/actions/${encodeURIComponent(call)}?start_char=${start}`,{signal}),
  pendingLocal: (device: string) => request<{id: string}[]>(`/coding/local/pending?device_id=${encodeURIComponent(device)}`),
  agents: () => request<CodingAgent[]>('/coding/agents'),
  models: () => request<CodingModel[]>('/coding/models'),
  addPersonalRepository: (id: string, body: PersonalRepositoryInput) => request<CodingRepository>(`/coding/projects/${encodeURIComponent(id)}/personal-repositories`, {method: "POST", body: JSON.stringify(body)}),
  revokePersonalRepository: (id: string) => request(`/coding/personal-repositories/${encodeURIComponent(id)}`, {method: "DELETE"}),
  projectRepositories: (id: string) => request<CodingRepository[]>(`/coding/projects/${encodeURIComponent(id)}/repositories`),
  connectProject: (id: string, row: CodingRepository) => request(`/coding/projects/${encodeURIComponent(id)}/repositories`, { method: "PUT", body: JSON.stringify({agent_slug: row.agent_slug, [row.connection_type === "personal" || row.connection_type === "local" ? "personal_repository_id" : "connector_id"]: row.id}) }),
  repositories: () => request<CodingRepository[]>('/coding/repositories'),
  workspace: (id: string) => request<CodingWorkspace>(`${path(id)}/workspace`),
  jobs: (id: string) => request<{jobs: RuntimeJob[]}>(`${path(id)}/jobs`),
  cancelJob: (id: string, job: string) => request(`${path(id)}/jobs/${encodeURIComponent(job)}/cancel`, {method:'POST'}),
  start: (id: string, agent: string, connector: string, connectionType: "personal" | "organization" | "local" = "organization") => request<CodingWorkspace>(`${path(id)}/workspace`, { method: 'PUT', body: JSON.stringify({ agent_slug: agent, [connectionType === "personal" || connectionType === "local" ? "personal_repository_id" : "connector_id"]: connector }) }),
  review: (id: string) => request<CodingReview>(`${path(id)}/review`),
  usage: (id:string) => request<CodingUsage>(`${path(id)}/usage`),
  handoff:(id:string,workspace:CodingWorkspace)=>request<{conversation_id:string;workspace_id:string;ownership_generation:number}>(`${path(id)}/workspace/handoff`,{method:'POST',body:JSON.stringify({expected_workspace_id:workspace.id,expected_generation:workspace.ownership_generation||1})}),
  publish: (id: string, revision: string, title: string, description: string) => request<{url: string}>(`${path(id)}/review-requests`, { method: 'POST', body: JSON.stringify({ revision, title, description, confirm: true }) }),
  close: (id: string) => request(`${path(id)}/workspace`, { method: 'DELETE' }),
};
