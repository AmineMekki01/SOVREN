import { request } from "@/lib/api-client";
import type { Skill, SkillCreate, SkillUpdate } from "@/pages/admin/skills/api";

export type MemoryVerificationPolicy = "always" | "skip_quick" | "deep_only";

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

export interface LegalConfigParseResult {
  text: string;
  filename: string;
}

export interface LegalConfig {
  review_model?: string;
  guidelines_text: string;
  guidelines_filename: string;
  template_text: string;
  template_filename: string;
}

export interface AgentLabel {
  id: string;
  slug: string;
  name: string | null;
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
  connected_connectors?: string[] | null;
  tools: string[] | null;
  is_orchestrator: boolean;
  is_router: boolean;
  routes_to: string[] | null;
  suggested_prompts: string[] | null;
  visibility: string;
  created_by: string | null;
  allow_uploads: boolean;
  allowed_users: string[] | null;
  beta_users: string[] | null;
  agent_type: string;
  research_config: ResearchConfig | null;
  legal_config: LegalConfig | null;
  memory_enabled: boolean;
  memory_verification_policy?: MemoryVerificationPolicy;
  created_at: string;
  updated_at: string;
  updated_by?: string | null;
  draft_config: Record<string, unknown> | null;
  is_published: boolean;
  published_at: string | null;
  published_version_id: string | null;
  /** "frontier_only" | "sovereign_only" | null -- whether this agent's
   * published model no longer matches the tenant's *current* sovereignty
   * profile. Computed by the backend per-request, not stored. */
  sovereignty_status?: "frontier_only" | "sovereign_only" | null;
}

export interface AgentVersion {
  id: string;
  agent_settings_id: string;
  version_number: number;
  notes: string | null;
  created_by: string | null;
  created_at: string;
}

export interface AgentVersionDetail extends AgentVersion {
  config: Record<string, unknown>;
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
  connected_connectors?: string[];
  tools?: string[];
  is_orchestrator?: boolean;
  is_router?: boolean;
  routes_to?: string[];
  suggested_prompts?: string[];
  visibility?: string;
  created_by?: string;
  allow_uploads?: boolean;
  allowed_users?: string[];
  beta_users?: string[];
  agent_type?: string;
  research_config?: ResearchConfig | null;
  legal_config?: LegalConfig | null;
  memory_enabled?: boolean;
  memory_verification_policy?: MemoryVerificationPolicy;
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
  connected_connectors?: string[];
  tools?: string[];
  is_orchestrator?: boolean;
  is_router?: boolean;
  routes_to?: string[];
  suggested_prompts?: string[];
  visibility?: string;
  created_by?: string;
  allow_uploads?: boolean;
  allowed_users?: string[];
  beta_users?: string[];
  agent_type?: string;
  research_config?: ResearchConfig | null;
  legal_config?: LegalConfig | null;
  memory_enabled?: boolean;
  memory_verification_policy?: MemoryVerificationPolicy;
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
  path?: string | null;
}

export interface WorkflowKeyValue {
  name: string;
  value: string;
}

export interface WorkflowHttpAuth {
  type: "none" | "api_key_header" | "api_key_query" | "bearer" | "basic";
  secret_slug?: string | null;
  header_name?: string | null;
  param_name?: string | null;
}

export interface WorkflowHttpOutput {
  name: string;
  path: string;
}

export interface WorkflowHttpConfig {
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  url: string;
  query_params: WorkflowKeyValue[];
  headers: WorkflowKeyValue[];
  body_type: "none" | "json" | "text";
  body?: string | null;
  auth: WorkflowHttpAuth;
  timeout_seconds: number;
  outputs: WorkflowHttpOutput[];
  /** Optional exact HTTPS hostnames permitted after URL templating. */
  allowed_hosts?: string[];
}

export interface WorkflowHttpPolicy {
  max_timeout_seconds: number;
}

export interface WorkflowTransformConfig {
  outputs: WorkflowHttpOutput[];
}

export interface WorkflowNode {
  id: string;
  type?: "agent" | "tool" | "http" | "transform" | "input" | "output" | "summarize" | "ask_user";
  agent_slug?: string | null;
  tool_slug?: string | null;
  label?: string | null;
  instructions?: string | null;
  inputs?: WorkflowInput[];
  outputs?: WorkflowOutput[];
  prompt_template?: string | null;
  output_var?: string;
  response_format?: "text" | "json";
  position?: WorkflowPosition | null;
  http_config?: WorkflowHttpConfig | null;
  transform_config?: WorkflowTransformConfig | null;
  input_config?: WorkflowInputConfig | null;
  output_config?: WorkflowOutputConfig | null;
  summarize_config?: WorkflowSummarizeConfig | null;
  ask_user_config?: WorkflowAskUserConfig | null;
}

export interface WorkflowCondition {
  output: string;
  operator: "equals" | "not_equals" | "contains" | "not_contains" | "is_empty" | "is_not_empty";
  value?: string | null;
}

export interface WorkflowEdge {
  id: string;
  source: string;
  target: string;
  condition?: WorkflowCondition | null;
  /** User-dragged bend point(s) for the canvas rendering only -- cosmetic,
   * never read by workflow execution. Absent/empty means auto-routed. */
  waypoints?: Array<{ x: number; y: number }> | null;
}

export interface WorkflowInputDeclaration {
  name: string;
  description?: string;
}

export interface WorkflowInputConfig {
  fields: WorkflowInputDeclaration[];
}

export interface WorkflowOutputConfig {
  source: string;
}

export interface WorkflowSummarizeConfig {
  instructions: string;
}

export interface WorkflowAskUserConfig {
  question: string;
  answer_type: "text" | "options";
  options?: string[] | null;
}

export interface WorkflowDefinition {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
}

export interface AgentWorkflow {
  id: string;
  slug: string;
  name: string | null;
  description: string | null;
  trigger_description: string | null;
  enabled: boolean;
  assigned_agent_slugs?: string[] | null;
  definition: WorkflowDefinition | null;
  draft_definition: Record<string, unknown> | null;
  is_published: boolean;
  published_at: string | null;
  published_version_id: string | null;
  last_run_at: string | null;
  last_run_skipped_steps: Array<{ node_id: string; label: string; reason: string }> | null;
  created_at: string;
  updated_at: string;
}

export interface AgentWorkflowUpsert {
  name: string;
  description?: string | null;
  trigger_description?: string | null;
  enabled: boolean;
  assigned_agent_slugs?: string[];
  definition: WorkflowDefinition;
}

export interface AgentWorkflowSummary {
  id: string;
  slug: string;
  name: string | null;
  enabled: boolean;
  assigned_agent_slugs: string[] | null;
  is_published: boolean;
  last_run_at: string | null;
  updated_at: string;
}

export interface AgentWorkflowPublishRequest {
  notes?: string | null;
}

export interface AgentWorkflowVersion {
  id: string;
  agent_workflow_id: string;
  version_number: number;
  notes: string | null;
  created_by: string | null;
  created_at: string;
}

export interface AgentWorkflowVersionDetail extends AgentWorkflowVersion {
  definition: Record<string, unknown>;
}

export interface WorkflowTestRunRequest {
  definition: WorkflowDefinition;
  input: Record<string, string>;
}

export interface WorkflowStepTrace {
  node_id: string;
  label: string;
  status: "ok" | "skipped" | "failed";
  prompt: string | null;
  output: string | null;
  reason: string | null;
  duration_ms: number;
}

export interface WorkflowPendingQuestion {
  question: string;
  answer_type: "text" | "options";
  options?: string[] | null;
}

export interface WorkflowTestRunResult {
  status: "completed" | "paused";
  output: string;
  steps: WorkflowStepTrace[];
  pending_question?: WorkflowPendingQuestion | null;
  continuation_token?: string | null;
}

export interface WorkflowTestRunContinueRequest {
  continuation_token: string;
  answer: string;
  definition: WorkflowDefinition;
}

// Agent Evaluation
export interface EvalOutputAssertions {
  exact?: string;
  must_contain?: string[];
  must_not_contain?: string[];
  regex?: string[];
}

export interface EvalToolArgumentAssertions {
  required_keys?: string[];
  equals?: Record<string, unknown>;
}

export interface EvalToolAssertions {
  required?: string[];
  forbidden?: string[];
  arguments?: Record<string, EvalToolArgumentAssertions>;
}

export interface EvalSourceAssertions {
  allowed_document_ids?: string[];
  required_document_ids?: string[];
  forbidden_document_ids?: string[];
  allowed_ids?: string[];
  required_ids?: string[];
  forbidden_ids?: string[];
  require_citations?: boolean;
}

export interface AgentEvalAssertions {
  output?: EvalOutputAssertions | null;
  tools?: EvalToolAssertions | null;
  sources?: EvalSourceAssertions | null;
}

export interface AgentEvalTest {
  id: string;
  test_set_id: string;
  question: string;
  expected_answer: string;
  assertions?: AgentEvalAssertions | null;
  created_at: string;
}

export interface AgentEvalTestCreate {
  question: string;
  expected_answer: string;
  assertions?: AgentEvalAssertions;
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
  error_code?: string | null;
  thresholds: Record<string, number>;
  config_source: string;
  config_hash?: string | null;
  test_hash?: string | null;
  judge_model?: string | null;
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
  question?: string;
  expected_answer?: string | null;
  assertions?: AgentEvalAssertions | null;
  actual_answer: string | null;
  retrieved_contexts: string[] | null;
  metrics: Record<string, number> | null;
  metric_passes: Record<string, boolean> | null;
  details?: Record<string, unknown> | null;
  score: number | null;
  passed: boolean | null;
  status?: string;
  error?: string | null;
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

export interface AgentFeedbackSummary {
  total: number;
  thumbs_up: number;
  thumbs_down: number;
  up_rate_pct: number;
}

export const agentsApi = {
  getWorkflowHttpPolicy: () => request<WorkflowHttpPolicy>("/admin/workflow-http-policy"),
  // Admin agent settings
  listAgentSettings: () => request<AgentSetting[]>("/admin/agents"),
  getAgentLabels: () => request<AgentLabel[]>("/admin/agents/labels"),
  createAgentSetting: (body: AgentSettingCreate) =>
    request<AgentSetting>("/admin/agents", { method: "POST", body: JSON.stringify(body) }),
  updateAgentSetting: (slug: string, body: AgentSettingUpdate) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteAgentSetting: (slug: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(slug)}`, { method: "DELETE" }),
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
  getAgentSetting: (slug: string) =>
    request<AgentSetting>(`/admin/agents/${encodeURIComponent(slug)}`),
  parseLegalConfigUpload: (file: File) => {
    const formData = new FormData();
    formData.append("file", file);
    return request<LegalConfigParseResult>("/admin/agents/legal-config/parse-upload", {
      method: "POST",
      body: formData,
    });
  },

  // Agent workflows (an agent can own several, each its own draft/publish lifecycle)
  listAgentWorkflows: (agentSlug: string) =>
    request<AgentWorkflowSummary[]>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows`),
  listWorkflowCatalog: () => request<AgentWorkflowSummary[]>("/admin/workflows"),
  updateWorkflowAssignments: (workflowSlug: string, assigned_agent_slugs: string[]) =>
    request<AgentWorkflowSummary>(`/admin/workflows/${encodeURIComponent(workflowSlug)}/assignments`, { method: "PUT", body: JSON.stringify({ assigned_agent_slugs }) }),
  getAgentWorkflow: (agentSlug: string, workflowSlug: string) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}`),
  saveAgentWorkflowDraft: (agentSlug: string, workflowSlug: string, body: AgentWorkflowUpsert) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/draft`, { method: "POST", body: JSON.stringify(body) }),
  publishAgentWorkflow: (agentSlug: string, workflowSlug: string, body?: AgentWorkflowPublishRequest) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/publish`, { method: "POST", body: JSON.stringify(body || {}) }),
  discardAgentWorkflowDraft: (agentSlug: string, workflowSlug: string) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/discard-draft`, { method: "POST" }),
  listAgentWorkflowVersions: (agentSlug: string, workflowSlug: string) =>
    request<AgentWorkflowVersion[]>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/versions`),
  getAgentWorkflowVersion: (agentSlug: string, workflowSlug: string, versionId: string) =>
    request<AgentWorkflowVersionDetail>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/versions/${encodeURIComponent(versionId)}`),
  restoreAgentWorkflowVersion: (agentSlug: string, workflowSlug: string, versionId: string) =>
    request<AgentWorkflow>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/restore/${encodeURIComponent(versionId)}`, { method: "POST" }),
  testRunAgentWorkflow: (agentSlug: string, workflowSlug: string, body: WorkflowTestRunRequest) =>
    request<WorkflowTestRunResult>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/test-run`, { method: "POST", body: JSON.stringify(body) }),
  continueAgentWorkflowTestRun: (agentSlug: string, workflowSlug: string, body: WorkflowTestRunContinueRequest) =>
    request<WorkflowTestRunResult>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}/test-run/continue`, { method: "POST", body: JSON.stringify(body) }),
  deleteAgentWorkflow: (agentSlug: string, workflowSlug: string) =>
    request<void>(`/admin/agents/${encodeURIComponent(agentSlug)}/workflows/${encodeURIComponent(workflowSlug)}`, { method: "DELETE" }),

  // Message feedback (admin view)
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
};
