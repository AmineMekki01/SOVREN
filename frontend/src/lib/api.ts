export interface User {
  id: string;
  email: string;
  role: "user" | "admin";
  is_platform_staff?: boolean;
  is_active?: boolean;
  preferred_language?: "fr" | "en";
  tenant_name?: string | null;
  tenant_slug?: string | null;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface DbUser {
  id: string;
  email: string;
  first_name: string | null;
  last_name: string | null;
  occupation: string | null;
  role: string;
  is_active?: boolean;
  invite_status?: "pending" | "expired" | null;
  created_at: string;
}

export interface SSOSettingsOut {
  provider_name: string;
  client_id: string;
  client_secret_set: boolean;
  issuer_url: string;
  enabled: boolean;
}

export interface Conversation {
  id: string;
  title: string | null;
  folder_id: string | null;
  entry_agent: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationFolder {
  id: string;
  name: string;
  color: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationFolderCreate {
  name: string;
  color?: string | null;
}

export interface ConversationFolderUpdate {
  name?: string;
  color?: string | null;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  agent_id: string | null;
  citations: unknown[] | null;
  has_trace: boolean;
  attachments: ChatAttachment[];
  created_at: string;
}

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
  parent_observation_id: string | null;
}

export interface TraceDetail {
  id: string;
  name: string | null;
  timestamp: string;
  latency: number | null;
  total_cost: number | null;
  input: unknown | null;
  output: unknown | null;
  observations: TraceObservation[];
  conversation_id: string | null;
  agent_id: string | null;
}

export interface ConversationDetail extends Conversation {
  messages: Message[];
}

export interface Agent {
  slug: string;
  name: string;
  description: string;
  tools: string[] | null;
  allow_uploads: boolean;
  agent_type: string;
  is_router: boolean;
  is_orchestrator: boolean;
  icon_url?: string | null;
  memory_enabled?: boolean;
}

export interface AgentMemoryOut {
  id: string;
  category: string;
  content: string;
  status: string;
  importance_score: number;
  tags: string[] | null;
  access_count: number;
  created_at: string;
  updated_at: string;
}

export interface AuditLogEntry {
  id: string;
  actor_email: string;
  action: string;
  target_type: string;
  target_id: string | null;
  extra: Record<string, unknown> | null;
  created_at: string;
}

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail !== undefined ? detail : message;
  }
}

function getToken(): string | null {
  return localStorage.getItem("token");
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const isFormData = options.body instanceof FormData;
  const res = await fetch(`/api${path}`, {
    ...options,
    headers: {
      ...(isFormData ? {} : { "Content-Type": "application/json" }),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (!res.ok) {
    let message = res.statusText;
    let rawDetail: unknown = message;
    try {
      const body = await res.json();
      rawDetail = body.detail;
      message = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      // keep statusText
    }
    throw new ApiError(res.status, message, rawDetail);
  }

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export interface ResearchConfig {
  max_researcher_iterations: number;
  max_concurrent_research_units: number;
  max_react_tool_calls: number;
  clarification_model: string;
  research_model: string;
  compression_model: string;
  final_report_model: string;
  search_tools: string[];
  connected_sources: string[];
}

export interface ModelOption {
  name: string;
  provider: string;
  label: string;
  jurisdiction: string;
  deep_research_allowed: boolean;
}

export interface AgentSetting {
  id: string;
  slug: string;
  name: string | null;
  description: string | null;
  llm_model: string | null;
  system_prompt: string | null;
  retrieval_top_k: number;
  retrieval_enabled: boolean;
  web_search_enabled: boolean;
  web_search_max_results: number;
  jira_tickets_limit: number;
  connected_sources: string[] | null;
  tools: string[] | null;
  is_orchestrator: boolean;
  is_router: boolean;
  routes_to: string[] | null;
  mode_profile: Record<string, unknown> | null;
  visibility: string;
  created_by: string | null;
  allow_uploads: boolean;
  allowed_users: string[] | null;
  beta_users: string[] | null;
  agent_type: string;
  research_config: ResearchConfig | null;
  memory_enabled: boolean;
  icon_url?: string | null;
  created_at: string;
  updated_at: string;
  draft_config: Record<string, unknown> | null;
  is_published: boolean;
  published_at: string | null;
  published_version_id: string | null;
}

export interface AgentVersionDetail extends AgentVersion {
  config: Record<string, unknown>;
}

export interface TestDraftRequest {
  content: string;
  mode?: string;
}

export interface TestDraftResponse {
  response: string;
  trace_url: string | null;
}

export interface AgentVersion {
  id: string;
  agent_settings_id: string;
  version_number: number;
  notes: string | null;
  created_by: string | null;
  created_at: string;
}

export interface AgentPublishRequest {
  notes?: string | null;
  force_publish_despite_failing_eval?: boolean;
}

/** Shape of the 409 `detail` body when publish is blocked by a failing eval
 * run (see backend/app/api/admin_agents.py's publish_agent). */
export interface EvalGateFailureDetail {
  message: string;
  run_id: string;
  completed_at: string | null;
  failing_metrics: Record<string, { score: number | null; metric_passes: Record<string, boolean> | null }> | null;
}

export interface AgentSettingUpdate {
  name?: string;
  description?: string;
  llm_model?: string;
  system_prompt?: string;
  retrieval_top_k?: number;
  retrieval_enabled?: boolean;
  web_search_enabled?: boolean;
  web_search_max_results?: number;
  jira_tickets_limit?: number;
  connected_sources?: string[];
  tools?: string[];
  is_orchestrator?: boolean;
  is_router?: boolean;
  routes_to?: string[];
  mode_profile?: Record<string, unknown>;
  visibility?: string;
  created_by?: string;
  allow_uploads?: boolean;
  allowed_users?: string[];
  beta_users?: string[];
  agent_type?: string;
  research_config?: ResearchConfig | null;
  memory_enabled?: boolean;
}

export interface AgentSettingCreate {
  slug: string;
  name?: string;
  description?: string;
  llm_model?: string;
  system_prompt?: string;
  retrieval_top_k?: number;
  retrieval_enabled?: boolean;
  web_search_enabled?: boolean;
  web_search_max_results?: number;
  jira_tickets_limit?: number;
  connected_sources?: string[];
  tools?: string[];
  is_orchestrator?: boolean;
  is_router?: boolean;
  routes_to?: string[];
  mode_profile?: Record<string, unknown>;
  visibility?: string;
  created_by?: string;
  allow_uploads?: boolean;
  allowed_users?: string[];
  beta_users?: string[];
  agent_type?: string;
  research_config?: ResearchConfig | null;
  memory_enabled?: boolean;
}

export interface AgentTemplate {
  id: string;
  name: string;
  description: string | null;
  tags: string[];
}

export interface AgentTemplateDetail extends AgentTemplate {
  agent_config: Record<string, unknown>;
  workflows: Array<Record<string, unknown>>;
}

export interface AgentTemplateDeployRequest {
  slug: string;
  name?: string;
  description?: string;
}

export interface KnowledgeSource {
  id: string;
  slug: string;
  name: string;
  source_type: string;
  config: Record<string, unknown> | null;
  status: string;
  last_sync_at: string | null;
  chunk_count: number;
  connector_id: string | null;
  created_at: string;
}

export interface KnowledgeSourceCreate {
  slug: string;
  name: string;
  source_type: string;
  config?: Record<string, unknown>;
  connector_id?: string | null;
}

export interface SyncDocumentStatus {
  source_id: string;
  title: string;
  chunk_count: number;
  source_modified_at: string | null;
  ingested_at: string | null;
  source_type: string | null;
  file_name: string | null;
  source_url: string | null;
}

export interface SyncStatusOut {
  slug: string;
  status: string;
  last_sync_at: string | null;
  chunk_count: number;
  document_count: number;
  documents: SyncDocumentStatus[];
}

export interface Connector {
  id: string;
  slug: string;
  name: string;
  connector_type: string;
  secret_id: string | null;
  secret_name: string | null;
  config: Record<string, unknown> | null;
  created_at: string;
}

export interface ConnectorCreate {
  slug: string;
  name: string;
  connector_type: string;
  secret_id: string;
  config?: Record<string, unknown> | null;
}

export interface ConnectorUpdate {
  name?: string;
  secret_id?: string;
  config?: Record<string, unknown> | null;
}

export interface Secret {
  id: string;
  slug: string;
  name: string;
  secret_type: string;
  connector_count: number;
  created_at: string;
  updated_at: string;
}

export interface SecretDetail extends Secret {
  non_sensitive_credentials: Record<string, unknown>;
}

export interface SecretCreate {
  slug: string;
  name: string;
  secret_type: string;
  credentials: Record<string, unknown>;
}

export interface SecretUpdate {
  name?: string;
  credentials?: Record<string, unknown>;
}

export interface ServiceHealth {
  status: "ok" | "error";
  detail?: string;
  collections?: number;
}

export interface KnowledgeSourceStatus {
  id: string;
  slug: string;
  name: string;
  source_type: string;
  status: string;
  chunk_count: number;
  last_sync_at: string | null;
  connector_name: string | null;
}

export interface ConnectorStatus {
  id: string;
  slug: string;
  name: string;
  connector_type: string;
  created_at: string | null;
}

export interface SystemStatus {
  status: "ok" | "degraded";
  knowledge_sources: KnowledgeSourceStatus[];
  connectors: ConnectorStatus[];
}

export interface PlatformStatus {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  services: {
    database: ServiceHealth;
    qdrant: ServiceHealth;
    redis: ServiceHealth;
  };
}

export interface UploadSettings {
  id: string;
  enabled: boolean;
  s3_connector_id: string | null;
  s3_bucket: string;
  s3_base_prefix: string;
  retention_days: number;
  max_file_size_mb: number;
  encryption: string;
}

export interface UploadSettingsUpdate {
  enabled?: boolean;
  s3_connector_id?: string | null;
  s3_bucket?: string;
  s3_base_prefix?: string;
  retention_days?: number;
  max_file_size_mb?: number;
  encryption?: string;
}

export interface AccessRequestCreate {
  company: string;
  full_name: string;
  email: string;
  job_title?: string | null;
  message?: string | null;
  locale: "fr" | "en";
}

export type AccessRequestStatus = "new" | "contacted" | "provisioned" | "declined";

export interface AccessRequestOut {
  id: string;
  company: string;
  full_name: string;
  email: string;
  job_title: string | null;
  message: string | null;
  locale: string;
  status: AccessRequestStatus;
  created_at: string;
}

export type IssueReportStatus = "open" | "investigating" | "resolved" | "closed";

export interface IssueReportCreate {
  subject: string;
  description: string;
}

export interface IssueReportOut {
  id: string;
  subject: string;
  description: string;
  status: IssueReportStatus;
  created_at: string;
  updated_at: string;
}

export interface PlatformIssueReportOut extends IssueReportOut {
  tenant_id: string;
  tenant_name: string;
  reported_by_email: string;
  is_public: boolean;
}

/** A "known issue": a report staff flagged public. No tenant identity is
 *  ever included -- marking one tenant's report public must not reveal to
 *  other tenants which customer filed it. */
export interface PublicIssueReportOut {
  id: string;
  subject: string;
  description: string;
  status: IssueReportStatus;
  created_at: string;
  updated_at: string;
}

export type TracingMode = "full" | "masked" | "off";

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

export type SovereigntyProfile = "frontier_eu_resident" | "eu_sovereign";

export interface LLMSettings {
  id: string;
  tracing_mode: TracingMode;
  sovereignty_profile: SovereigntyProfile;
  eval_judge_model: string | null;
}

export interface LLMSettingsUpdate {
  tracing_mode: TracingMode;
  sovereignty_profile: SovereigntyProfile;
  eval_judge_model?: string | null;
}

export interface ChatAttachment {
  id: string;
  filename: string;
  mime_type: string | null;
  file_size: number;
  extracted_text: string | null;
  created_at: string;
}

export interface JiraTicketDraft {
  summary: string;
  description: string;
  project_key: string | null;
  issue_type: string;
}

export interface JiraTicket {
  id: string;
  key: string;
  url: string;
  summary: string;
}

export interface NotionResource {
  id: string;
  name: string;
  type: string;
  url: string | null;
}

export interface S3Bucket {
  name: string;
  created_at: string | null;
}

export interface GDriveResource {
  id: string;
  name: string;
  type: string;
  mime_type: string | null;
  url: string | null;
}

export interface UsageSummary {
  total_tokens: number;
  total_cost_usd: number;
  total_requests: number;
  input_tokens: number;
  output_tokens: number;
  by_agent: { agent_slug: string; tokens: number; cost: number; requests: number }[];
  by_user: { user_id: string; user_email: string | null; tokens: number; cost: number; requests: number }[];
  by_model: { model: string; tokens: number; cost: number; requests: number }[];
}

export interface UsageTimeseriesPoint {
  date: string;
  total_tokens: number;
  total_cost_usd: number;
  request_count: number;
}

export interface RecentUsageItem {
  id: string;
  user_email: string | null;
  agent_slug: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface TokenBudgetOut {
  id: string;
  scope: string;
  scope_id: string;
  monthly_cost_limit_usd: number;
  created_at: string;
  updated_at: string;
}

export interface TokenBudgetCreate {
  scope: string;
  scope_id: string;
  monthly_cost_limit_usd: number;
}

export interface MessageFeedback {
  id: string;
  message_id: string;
  conversation_id: string;
  user_id: string;
  agent_id: string;
  thumbs_up: boolean;
  comment: string | null;
  screenshot_attachment_id: string | null;
  conversation_snapshot: Array<{ id: string; role: string; content: string; agent_id?: string | null; created_at: string }> | null;
  tool_calls_log: Array<{ tool: string; args: Record<string, unknown>; timestamp?: string; status?: string; result?: unknown }> | null;
  retrieved_sources: Array<{ rank: number; title: string; id: string; url?: string }> | null;
  conversation_actions: Array<{ type: string; ticket_key?: string; ticket_url?: string; summary?: string; raw?: string; message_id: string; created_at: string }> | null;
  created_at: string;
}

export interface MessageFeedbackCreate {
  thumbs_up: boolean;
  comment?: string | null;
  screenshot_attachment_id?: string | null;
}

export interface AgentFeedbackSummary {
  total: number;
  thumbs_up: number;
  thumbs_down: number;
  up_rate_pct: number;
}

export interface WorkflowPosition {
  x: number;
  y: number;
}

export interface WorkflowInput {
  name: string;
  source?: string | null;
  description?: string | null;
}

export interface WorkflowOutput {
  name: string;
  description?: string | null;
}

export interface WorkflowNode {
  id: string;
  agent_slug: string;
  label?: string | null;
  instructions?: string | null;
  inputs?: WorkflowInput[];
  outputs?: WorkflowOutput[];
  prompt_template?: string | null;
  output_var?: string;
  position?: WorkflowPosition | null;
}

export interface WorkflowEdge {
  id: string;
  source: string;
  target: string;
}

export interface WorkflowDefinition {
  input_schema: string[];
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  output: string;
}

export interface AgentWorkflow {
  id: string;
  owner_agent_slug: string;
  name: string;
  description: string | null;
  enabled: boolean;
  definition: WorkflowDefinition;
  created_at: string;
  updated_at: string;
}

export interface AgentWorkflowCreate {
  name: string;
  description?: string;
  enabled?: boolean;
  definition: WorkflowDefinition;
}

export interface AgentWorkflowUpdate {
  name?: string;
  description?: string;
  enabled?: boolean;
  definition?: WorkflowDefinition;
}

// Agent Evaluation
export interface AgentEvalTest {
  id: string;
  test_set_id: string;
  question: string;
  expected_answer: string;
  created_at: string;
}

export interface AgentEvalTestCreate {
  question: string;
  expected_answer: string;
}

export interface AgentEvalTestSet {
  id: string;
  agent_id: string;
  name: string;
  description: string | null;
  created_at: string;
  created_by: string;
}

export interface AgentEvalTestSetDetail extends AgentEvalTestSet {
  tests: AgentEvalTest[];
}

export interface AgentEvalTestSetCreate {
  name: string;
  description?: string;
}

export interface AgentEvalRun {
  id: string;
  agent_id: string;
  name: string;
  status: string;
  thresholds: Record<string, number>;
  config_source: string;
  agent_version_id?: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  created_by: string;
  pass_count: number;
  fail_count: number;
  total_tests: number;
}

export interface AgentEvalRunCreate {
  name: string;
  test_set_ids: string[];
  thresholds: Record<string, number>;
}

export interface AgentEvalResult {
  id: string;
  run_id: string;
  test_id: string;
  test_name: string;
  actual_answer: string | null;
  retrieved_contexts: string[] | null;
  metrics: Record<string, number> | null;
  metric_passes: Record<string, boolean> | null;
  score: number | null;
  passed: boolean | null;
  duration_ms: number | null;
  trace_url: string | null;
  created_at: string;
}

export interface AgentEvalRunDetail extends AgentEvalRun {
  results: AgentEvalResult[];
}

export interface AgentEvalSchedule {
  id: string;
  agent_id: string;
  name: string;
  frequency: string;
  interval: number;
  start_date: string;
  end_date: string | null;
  test_set_ids: string[] | null;
  thresholds: Record<string, number> | null;
  enabled: boolean;
  last_triggered_at: string | null;
  created_at: string;
  created_by: string;
}

export interface AgentEvalScheduleCreate {
  name: string;
  frequency: string;
  interval?: number;
  start_date: string;
  end_date?: string | null;
  test_set_ids?: string[];
  thresholds?: Record<string, number>;
  enabled?: boolean;
}

export interface AgentEvalScheduleUpdate {
  name?: string;
  frequency?: string;
  interval?: number;
  start_date?: string;
  end_date?: string | null;
  test_set_ids?: string[];
  thresholds?: Record<string, number>;
  enabled?: boolean;
}

export interface Skill {
  id: string;
  name: string;
  description: string;
  content: string;
  scope: "shared" | "agent";
  agent_slug: string | null;
  is_enabled: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface SkillCreate {
  name: string;
  description: string;
  content?: string;
  scope?: "shared" | "agent";
  agent_slug?: string | null;
  is_enabled?: boolean;
}

export interface SkillUpdate {
  name?: string;
  description?: string;
  content?: string;
  is_enabled?: boolean;
}

export const api = {
  login: (email: string, password: string) =>
    request<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  acceptInvite: (token: string, password: string) =>
    request<AuthResponse>("/auth/accept-invite", {
      method: "POST",
      body: JSON.stringify({ token, password }),
    }),
  me: () => request<User>("/auth/me"),
  updatePreferredLanguage: (preferred_language: "fr" | "en") =>
    request<User>("/auth/me/preferences", {
      method: "PATCH",
      body: JSON.stringify({ preferred_language }),
    }),
  resolveLoginMethod: (email: string) =>
    request<{ method: "sso" | "password"; sso_login_url?: string }>("/auth/login/resolve", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  // Self-serve user data export/erasure
  exportMyData: () => request<Record<string, unknown>>("/users/me/export-data"),
  clearMyData: (password: string) =>
    request<void>("/users/me/data", { method: "DELETE", body: JSON.stringify({ password }) }),

  listConversations: (folderId?: string | null, unfiled?: boolean) => {
    const params = new URLSearchParams();
    if (unfiled) params.set("unfiled", "true");
    else if (folderId !== undefined && folderId !== null) params.set("folder_id", folderId);
    const qs = params.toString() ? `?${params.toString()}` : "";
    return request<Conversation[]>(`/conversations${qs}`);
  },
  searchConversations: (q: string) =>
    request<Conversation[]>(`/conversations/search?q=${encodeURIComponent(q)}`),
  createConversation: () => request<Conversation>("/conversations", { method: "POST" }),
  getConversation: (id: string) => request<ConversationDetail>(`/conversations/${id}`),
  deleteConversation: (id: string) =>
    request<void>(`/conversations/${id}`, { method: "DELETE" }),
  moveConversationToFolder: (id: string, folderId: string | null) =>
    request<Conversation>(`/conversations/${id}/folder`, {
      method: "PATCH",
      body: JSON.stringify({ folder_id: folderId }),
    }),
  renameConversation: (id: string, title: string) =>
    request<Conversation>(`/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  // Conversation folders
  listConversationFolders: () => request<ConversationFolder[]>("/conversation-folders"),
  createConversationFolder: (body: ConversationFolderCreate) =>
    request<ConversationFolder>("/conversation-folders", { method: "POST", body: JSON.stringify(body) }),
  updateConversationFolder: (id: string, body: ConversationFolderUpdate) =>
    request<ConversationFolder>(`/conversation-folders/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteConversationFolder: (id: string) =>
    request<void>(`/conversation-folders/${id}`, { method: "DELETE" }),

  listAgents: () => request<Agent[]>("/agents"),
  getAgentMemories: (slug: string) => request<AgentMemoryOut[]>(`/agents/${encodeURIComponent(slug)}/memory`),
  deleteAgentMemory: (slug: string, memoryId: string) =>
    request<void>(`/agents/${encodeURIComponent(slug)}/memory/${memoryId}`, { method: "DELETE" }),

  // Admin users
  listUsers: () => request<DbUser[]>("/admin/users"),
  inviteUser: (body: { email: string; role: "user" | "admin" }) =>
    request<DbUser>("/admin/users/invite", { method: "POST", body: JSON.stringify(body) }),
  updateUser: (id: string, body: { role?: "user" | "admin"; is_active?: boolean }) =>
    request<DbUser>(`/admin/users/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(body) }),
  resendInvite: (id: string) =>
    request<DbUser>(`/admin/users/${encodeURIComponent(id)}/resend-invite`, { method: "POST" }),
  cancelInvite: (id: string) =>
    request<void>(`/admin/users/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // Admin SSO settings
  getSsoSettings: () => request<SSOSettingsOut>("/admin/sso-settings"),
  updateSsoSettings: (body: {
    provider_name: string;
    client_id: string;
    client_secret?: string | null;
    issuer_url: string;
    enabled: boolean;
  }) =>
    request<SSOSettingsOut>("/admin/sso-settings", {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  testSsoConnection: (issuer_url: string) =>
    request<{
      ok: boolean;
      authorization_endpoint?: string;
      token_endpoint?: string;
      jwks_uri?: string;
    }>("/admin/sso-settings/test", { method: "POST", body: JSON.stringify({ issuer_url }) }),

  // Admin agent settings
  listModels: () => request<ModelOption[]>("/admin/agents/models"),
  listAgentSettings: () => request<AgentSetting[]>("/admin/agents"),
  createAgentSetting: (body: AgentSettingCreate) =>
    request<AgentSetting>("/admin/agents", { method: "POST", body: JSON.stringify(body) }),
  updateAgentSetting: (slug: string, body: AgentSettingUpdate) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteAgentSetting: (slug: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}`, { method: "DELETE" }),
  uploadAgentIcon: (slug: string, file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}/icon`, { method: "POST", body: formData });
  },
  deleteAgentIcon: (slug: string) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}/icon`, { method: "DELETE" }),
  publishAgent: (slug: string, body?: AgentPublishRequest) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}/publish`, { method: "POST", body: JSON.stringify(body || {}) }),
  discardAgentDraft: (slug: string) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}/discard-draft`, { method: "POST" }),
  listAgentVersions: (slug: string) =>
    request<AgentVersion[]>(`/admin/agents/${encodeURIComponent(slug)}/versions`),
  getAgentVersion: (slug: string, versionId: string) =>
    request<AgentVersionDetail>(`/admin/agents/${encodeURIComponent(slug)}/versions/${encodeURIComponent(versionId)}`),
  restoreAgentVersion: (slug: string, versionId: string) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}/restore/${encodeURIComponent(versionId)}`, { method: "POST" }),
  testAgentDraft: (slug: string, body: TestDraftRequest) =>
    request<TestDraftResponse>(`/admin/agents/${encodeURIComponent(slug)}/test-draft`, { method: "POST", body: JSON.stringify(body) }),

  // Admin agent templates
  listAgentTemplates: () => request<AgentTemplate[]>("/admin/agent-templates"),
  getAgentTemplate: (id: string) => request<AgentTemplateDetail>(`/admin/agent-templates/${encodeURIComponent(id)}`),
  deployAgentTemplate: (id: string, body: AgentTemplateDeployRequest) =>
    request<AgentSetting>(`/admin/agent-templates/${encodeURIComponent(id)}/deploy`, { method: "POST", body: JSON.stringify(body) }),

  // Agent workflows
  listAgentWorkflows: (slug: string) =>
    request<AgentWorkflow[]>(`/admin/agents/${encodeURIComponent(slug)}/workflows`),
  createAgentWorkflow: (slug: string, body: AgentWorkflowCreate) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(slug)}/workflows`, { method: "POST", body: JSON.stringify(body) }),
  updateAgentWorkflow: (slug: string, workflowId: string, body: AgentWorkflowUpdate) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(slug)}/workflows/${encodeURIComponent(workflowId)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteAgentWorkflow: (slug: string, workflowId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/workflows/${encodeURIComponent(workflowId)}`, { method: "DELETE" }),

  // Knowledge sources
  requestAccess: (body: AccessRequestCreate) =>
    request<{ received: boolean }>("/access-requests", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listAccessRequests: (status?: AccessRequestStatus) =>
    request<AccessRequestOut[]>(
      `/platform/access-requests${status ? `?status=${status}` : ""}`
    ),
  updateAccessRequestStatus: (id: string, status: AccessRequestStatus) =>
    request<AccessRequestOut>(`/platform/access-requests/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

  // Issue reports
  listIssueReports: (status?: IssueReportStatus) =>
    request<IssueReportOut[]>(`/issue-reports${status ? `?status=${status}` : ""}`),
  createIssueReport: (body: IssueReportCreate) =>
    request<IssueReportOut>("/issue-reports", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listKnownIssues: (status?: IssueReportStatus) =>
    request<PublicIssueReportOut[]>(
      `/issue-reports/known${status ? `?status=${status}` : ""}`
    ),
  listPlatformIssueReports: (status?: IssueReportStatus) =>
    request<PlatformIssueReportOut[]>(
      `/platform/issue-reports${status ? `?status=${status}` : ""}`
    ),
  updatePlatformIssueReportVisibility: (id: string, is_public: boolean) =>
    request<PlatformIssueReportOut>(`/platform/issue-reports/${id}/visibility`, {
      method: "PATCH",
      body: JSON.stringify({ is_public }),
    }),
  updatePlatformIssueReportStatus: (id: string, status: IssueReportStatus) =>
    request<PlatformIssueReportOut>(`/platform/issue-reports/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),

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
  listKnowledgeSources: () => request<KnowledgeSource[]>("/admin/knowledge-sources"),
  createKnowledgeSource: (body: KnowledgeSourceCreate) =>
    request<KnowledgeSource>("/admin/knowledge-sources", { method: "POST", body: JSON.stringify(body) }),
  deleteKnowledgeSource: (slug: string) =>
    request<void>(`/admin/knowledge-sources/${encodeURIComponent(slug)}`, { method: "DELETE" }),
  updateKnowledgeSource: (slug: string, body: { name?: string; connector_id?: string | null; config?: Record<string, unknown> }) =>
    request<KnowledgeSource>(`/admin/knowledge-sources/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  syncKnowledgeSource: (slug: string) =>
    request<{ task_id: string; status: string }>(`/admin/knowledge-sources/${encodeURIComponent(slug)}/sync`, { method: "POST" }),
  getSyncStatus: (slug: string) =>
    request<SyncStatusOut>(`/admin/knowledge-sources/${encodeURIComponent(slug)}/sync-status`),

  // Connectors (reference a Secret for credentials)
  listConnectors: () => request<Connector[]>("/admin/connectors"),
  createConnector: (body: ConnectorCreate) =>
    request<Connector>("/admin/connectors", { method: "POST", body: JSON.stringify(body) }),
  updateConnector: (slug: string, body: ConnectorUpdate) =>
    request<Connector>(`/admin/connectors/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteConnector: (slug: string) =>
    request<void>(`/admin/connectors/${encodeURIComponent(slug)}`, { method: "DELETE" }),

  // Secrets (credential vault - connectors reference these)
  listSecrets: () => request<Secret[]>("/admin/secrets"),
  createSecret: (body: SecretCreate) =>
    request<Secret>("/admin/secrets", { method: "POST", body: JSON.stringify(body) }),
  getSecret: (slug: string) =>
    request<SecretDetail>(`/admin/secrets/${encodeURIComponent(slug)}`),
  updateSecret: (slug: string, body: SecretUpdate) =>
    request<Secret>(`/admin/secrets/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteSecret: (slug: string) =>
    request<void>(`/admin/secrets/${encodeURIComponent(slug)}`, { method: "DELETE" }),

  // Jira
  generateJiraDraft: (conversationId: string) =>
    request<JiraTicketDraft>(`/chat/${conversationId}/actions/jira-draft`, { method: "POST" }),
  createJiraTicket: (conversationId: string, body: Omit<JiraTicketDraft, "project_key"> & { project_key?: string | null }) =>
    request<JiraTicket>(`/chat/${conversationId}/actions/jira-create`, { method: "POST", body: JSON.stringify(body) }),
 
  // Browse Notion from connector
  listNotionDatabases: (connectorSlug: string) =>
    request<NotionResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/notion/databases`),
  listNotionPages: (connectorSlug: string) =>
    request<NotionResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/notion/pages`),

  // Upload settings
  getUploadSettings: () => request<UploadSettings>("/admin/upload-settings"),
  updateUploadSettings: (body: UploadSettingsUpdate) =>
    request<UploadSettings>("/admin/upload-settings", { method: "PUT", body: JSON.stringify(body) }),

  // LLM settings
  getLLMSettings: () => request<LLMSettings>("/admin/llm-settings"),
  updateLLMSettings: (body: LLMSettingsUpdate) =>
    request<LLMSettings>("/admin/llm-settings", { method: "PUT", body: JSON.stringify(body) }),

  // Trace viewer (tenant-scoped proxy — admins never get direct Langfuse access)
  getMessageTrace: (messageId: string) =>
    request<TraceDetail>(`/admin/messages/${encodeURIComponent(messageId)}/trace`),
  getEvalResultTrace: (agentSlug: string, runId: string, resultId: string) =>
    request<TraceDetail>(
      `/admin/agents/${encodeURIComponent(agentSlug)}/eval-runs/${runId}/results/${resultId}/trace`,
    ),
  getAgentSetting: (slug: string) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}`),

  // Audit log (read-only)
  getAuditLog: (params?: { action?: string; actor_email?: string; skip?: number; limit?: number }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<AuditLogEntry[]>(`/admin/audit-log${qs}`);
  },

  // Chat file upload
  uploadChatFile: (conversationId: string, file: File, subfolder?: string) => {
    const formData = new FormData();
    formData.append("file", file);
    const qs = subfolder ? `?subfolder=${encodeURIComponent(subfolder)}` : "";
    return request<ChatAttachment>(`/chat/${conversationId}/upload${qs}`, {
      method: "POST",
      body: formData,
    });
  },

  // Message feedback
  submitMessageFeedback: (conversationId: string, messageId: string, body: MessageFeedbackCreate) =>
    request<MessageFeedback>(`/chat/${conversationId}/messages/${messageId}/feedback`, { method: "POST", body: JSON.stringify(body) }),
  uploadFeedbackScreenshot: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<ChatAttachment>("/feedback/upload-screenshot", {
      method: "POST",
      body: formData,
    });
  },
  getAgentFeedbackSummary: (slug: string) =>
    request<AgentFeedbackSummary>(`/admin/agents/${encodeURIComponent(slug)}/feedback/summary`),
  getAgentFeedback: (slug: string, params?: { thumbs_up?: boolean; skip?: number; limit?: number }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<MessageFeedback[]>(`/admin/agents/${encodeURIComponent(slug)}/feedback${qs}`);
  },

  // Agent Evaluation Test Sets
  listEvalTestSets: (slug: string) =>
    request<AgentEvalTestSetDetail[]>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets`),
  createEvalTestSet: (slug: string, body: AgentEvalTestSetCreate) =>
    request<AgentEvalTestSet>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets`, { method: "POST", body: JSON.stringify(body) }),
  updateEvalTestSet: (slug: string, testSetId: string, body: Partial<AgentEvalTestSetCreate>) =>
    request<AgentEvalTestSet>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets/${encodeURIComponent(testSetId)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteEvalTestSet: (slug: string, testSetId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets/${encodeURIComponent(testSetId)}`, { method: "DELETE" }),
  createEvalTest: (slug: string, testSetId: string, body: AgentEvalTestCreate) =>
    request<AgentEvalTest>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets/${encodeURIComponent(testSetId)}/tests`, { method: "POST", body: JSON.stringify(body) }),
  updateEvalTest: (slug: string, testSetId: string, testId: string, body: Partial<AgentEvalTestCreate>) =>
    request<AgentEvalTest>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets/${encodeURIComponent(testSetId)}/tests/${encodeURIComponent(testId)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteEvalTest: (slug: string, testSetId: string, testId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/eval-test-sets/${encodeURIComponent(testSetId)}/tests/${encodeURIComponent(testId)}`, { method: "DELETE" }),

  // Agent Evaluation Runs
  listEvalRuns: (slug: string) =>
    request<AgentEvalRun[]>(`/admin/agents/${encodeURIComponent(slug)}/eval-runs`),
  createEvalRun: (slug: string, body: AgentEvalRunCreate) =>
    request<AgentEvalRun>(`/admin/agents/${encodeURIComponent(slug)}/eval-runs`, { method: "POST", body: JSON.stringify(body) }),
  getEvalRunDetail: (slug: string, runId: string) =>
    request<AgentEvalRunDetail>(`/admin/agents/${encodeURIComponent(slug)}/eval-runs/${encodeURIComponent(runId)}`),
  deleteEvalRun: (slug: string, runId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/eval-runs/${encodeURIComponent(runId)}`, { method: "DELETE" }),

  // Agent Evaluation Schedules
  listEvalSchedules: (slug: string) =>
    request<AgentEvalSchedule[]>(`/admin/agents/${encodeURIComponent(slug)}/eval-schedules`),
  createEvalSchedule: (slug: string, body: AgentEvalScheduleCreate) =>
    request<AgentEvalSchedule>(`/admin/agents/${encodeURIComponent(slug)}/eval-schedules`, { method: "POST", body: JSON.stringify(body) }),
  updateEvalSchedule: (slug: string, scheduleId: string, body: AgentEvalScheduleUpdate) =>
    request<AgentEvalSchedule>(`/admin/agents/${encodeURIComponent(slug)}/eval-schedules/${encodeURIComponent(scheduleId)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteEvalSchedule: (slug: string, scheduleId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/eval-schedules/${encodeURIComponent(scheduleId)}`, { method: "DELETE" }),

  // Skills - shared library
  listAllSkills: () => request<Skill[]>("/admin/skills"),
  createSkill: (body: SkillCreate) =>
    request<Skill>("/admin/skills", { method: "POST", body: JSON.stringify(body) }),
  updateSkill: (id: string, body: SkillUpdate) =>
    request<Skill>(`/admin/skills/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteSkill: (id: string) =>
    request<void>(`/admin/skills/${encodeURIComponent(id)}`, { method: "DELETE" }),

  // Skills - per-agent
  listAgentSkills: (slug: string) =>
    request<Skill[]>(`/admin/agents/${encodeURIComponent(slug)}/skills`),
  createAgentSkill: (slug: string, body: SkillCreate) =>
    request<Skill>(`/admin/agents/${encodeURIComponent(slug)}/skills`, { method: "POST", body: JSON.stringify(body) }),
  updateAgentSkill: (slug: string, skillId: string, body: SkillUpdate) =>
    request<Skill>(`/admin/agents/${encodeURIComponent(slug)}/skills/${encodeURIComponent(skillId)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteAgentSkill: (slug: string, skillId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/skills/${encodeURIComponent(skillId)}`, { method: "DELETE" }),
  toggleAgentSkill: (slug: string, skillId: string) =>
    request<Skill>(`/admin/agents/${encodeURIComponent(slug)}/skills/${encodeURIComponent(skillId)}/toggle`, { method: "POST" }),
  assignSharedSkill: (slug: string, skillId: string) =>
    request<Skill>(`/admin/agents/${encodeURIComponent(slug)}/skills/assign`, { method: "POST", body: JSON.stringify({ skill_id: skillId }) }),
  unassignSharedSkill: (slug: string, skillId: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}/skills/${encodeURIComponent(skillId)}/unassign`, { method: "DELETE" }),
  batchUpdateAgentSkills: (slug: string, body: { assign: string[]; unassign: string[] }) =>
    request<Skill[]>(`/admin/agents/${encodeURIComponent(slug)}/skills/batch`, { method: "POST", body: JSON.stringify(body) }),

  // Browse S3 from connector
  listS3Buckets: (connectorSlug: string) =>
    request<S3Bucket[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/s3/buckets`),

  // Browse Google Drive from connector
  listGDriveRoot: (connectorSlug: string) =>
    request<GDriveResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/gdrive/folders`),
  listGDriveChildren: (connectorSlug: string, folderId: string) =>
    request<GDriveResource[]>(`/admin/connectors/${encodeURIComponent(connectorSlug)}/browse/gdrive/folders/${encodeURIComponent(folderId)}/children`),

  // Token Usage
  getUsageSummary: (params?: { start_date?: string; end_date?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<UsageSummary>(`/admin/usage/summary${qs}`);
  },
  getUsageTimeseries: (params?: { days?: number; agent_slug?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<UsageTimeseriesPoint[]>(`/admin/usage/timeseries${qs}`);
  },
  getRecentUsage: (params?: { limit?: number; offset?: number; agent_slug?: string }) => {
    const qs = params ? `?${new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString()}` : "";
    return request<RecentUsageItem[]>(`/admin/usage/recent${qs}`);
  },
  getBudgets: () =>
    request<TokenBudgetOut[]>(`/admin/usage/budgets`),
  upsertBudget: (body: TokenBudgetCreate) =>
    request<TokenBudgetOut>(`/admin/usage/budgets`, { method: "PUT", body: JSON.stringify(body) }),
  deleteBudget: (budgetId: string) =>
    request<void>(`/admin/usage/budgets/${encodeURIComponent(budgetId)}`, { method: "DELETE" }),

  // System Status
  getSystemStatus: () => request<SystemStatus>("/admin/status"),
  getPlatformStatus: () => request<PlatformStatus>("/platform/status"),
};

export { getToken };
