import type { TFunction } from "i18next";
import type { AgentSetting, AgentSettingCreate, DbUser, KnowledgeSource } from "@/lib/api";
import { Settings, Wrench, BookOpen, Workflow, WandSparkles, Globe, History, ThumbsUp, Activity, Sparkles, TicketPlus, ListChecks, FileSearch2, MessageSquarePlus } from "lucide-react";

export type TabKey = "overview" | "tools" | "skills" | "knowledge" | "routing" | "workflow" | "prompts" | "deploy" | "versions" | "feedback" | "evaluation";


export function getAllTabs(t: TFunction): { key: TabKey; label: string; icon: typeof Settings }[] {
  return [
    { key: "overview", label: t("tabs.overview"), icon: Settings },
    { key: "tools", label: t("tabs.tools"), icon: Wrench },
    { key: "skills", label: t("tabs.skills"), icon: Sparkles },
    { key: "knowledge", label: t("tabs.knowledge"), icon: BookOpen },
    { key: "routing", label: t("tabs.routing"), icon: Workflow },
    { key: "workflow", label: t("tabs.workflow"), icon: WandSparkles },
    { key: "prompts", label: t("tabs.prompts"), icon: MessageSquarePlus },
    { key: "deploy", label: t("tabs.deploy"), icon: Globe },
    { key: "versions", label: t("tabs.versions"), icon: History },
    { key: "feedback", label: t("tabs.feedback"), icon: ThumbsUp },
    { key: "evaluation", label: t("tabs.evaluation"), icon: Activity },
  ];
}

export const AVAILABLE_TOOLS = ["web_search", "create_jira_ticket", "get_my_jira_tickets", "get_jira_ticket"];

export interface ToolConfigField {
  key: "web_search_max_results" | "jira_tickets_limit";
  label: string;
  min: number;
  max: number;
  default: number;
}

export interface ToolInfo {
  label: string;
  description: string;
  icon: typeof Settings;
  group: "General" | "Jira";
  config?: ToolConfigField;
}

/** Same reasoning as getAllTabs -- rebuilt from `t` at render time. */
export function getToolInfo(t: TFunction): Record<string, ToolInfo> {
  return {
    web_search: {
      label: t("tools.webSearch.label"),
      description: t("tools.webSearch.description"),
      icon: Globe,
      group: "General",
      config: { key: "web_search_max_results", label: t("tools.webSearch.resultsLabel"), min: 1, max: 20, default: 5 },
    },
    create_jira_ticket: {
      label: t("tools.createJiraTicket.label"),
      description: t("tools.createJiraTicket.description"),
      icon: TicketPlus,
      group: "Jira",
    },
    get_my_jira_tickets: {
      label: t("tools.listMyTickets.label"),
      description: t("tools.listMyTickets.description"),
      icon: ListChecks,
      group: "Jira",
      config: { key: "jira_tickets_limit", label: t("tools.listMyTickets.limitLabel"), min: 1, max: 50, default: 20 },
    },
    get_jira_ticket: {
      label: t("tools.lookUpTicket.label"),
      description: t("tools.lookUpTicket.description"),
      icon: FileSearch2,
      group: "Jira",
    },
  };
}

export const TOOL_GROUPS: ToolInfo["group"][] = ["General", "Jira"];

export function toolGroupLabel(t: TFunction, group: ToolInfo["group"]): string {
  return group === "General" ? t("tools.groupGeneral") : t("tools.groupJira");
}

export const DEFAULT_NEW_AGENT: AgentSettingCreate = {
  slug: "",
  name: "",
  description: "",
  llm_model: "",
  system_prompt: "",
  retrieval_top_k: 5,
  web_search_max_results: 5,
  jira_tickets_limit: 20,
  connected_sources: [],
  connected_connectors: [],
  tools: [],
  is_orchestrator: false,
  is_router: false,
  routes_to: [],
  suggested_prompts: [],
  visibility: "all",
  created_by: "",
  allow_uploads: true,
  allowed_users: [],
  memory_enabled: false,
  memory_verification_policy: "always",
};

export const formatUserLabel = (u: DbUser) => [u.first_name, u.last_name].filter(Boolean).join(" ") || u.email;

export const formatDateTime = (value: string | null | undefined) => {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
};

/** Format a completed elapsed interval, or return null when its timestamps are unavailable. */
export function formatElapsedDuration(startAt: string | null | undefined, endAt: string | null | undefined): string | null {
  if (!startAt || !endAt) return null;
  const elapsedMs = Date.parse(endAt) - Date.parse(startAt);
  if (!Number.isFinite(elapsedMs) || elapsedMs < 0) return null;
  const totalSeconds = Math.round(elapsedMs / 1000);
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours) return `${hours}h ${minutes}m ${seconds}s`;
  if (minutes) return `${minutes}m ${seconds}s`;
  return `${(elapsedMs / 1000).toFixed(1)}s`;
}

export function diffWords(oldText: string, newText: string): { type: "same" | "del" | "ins"; text: string }[] {
  const oldWords = oldText.split(/(\s+)/).filter(Boolean);
  const newWords = newText.split(/(\s+)/).filter(Boolean);
  const m = oldWords.length;
  const n = newWords.length;
  const dp = Array.from({ length: m + 1 }, () => Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = oldWords[i] === newWords[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const result: { type: "same" | "del" | "ins"; text: string }[] = [];
  let i = 0, j = 0;
  while (i < m || j < n) {
    if (i < m && j < n && oldWords[i] === newWords[j]) {
      result.push({ type: "same", text: oldWords[i] });
      i++; j++;
    } else if (j < n && (i >= m || dp[i][j + 1] >= dp[i + 1][j])) {
      result.push({ type: "ins", text: newWords[j] });
      j++;
    } else if (i < m) {
      result.push({ type: "del", text: oldWords[i] });
      i++;
    } else {
      break;
    }
  }
  return result;
}

export function resolveSourceNames(ids: string[] | null | undefined, sourceList: KnowledgeSource[]): string {
  if (!ids || ids.length === 0) return "-";
  return ids.map((id) => sourceList.find((s) => s.id === id)?.name || id).join(", ");
}

export function mergeAgentDraft(agent: AgentSetting): AgentSetting {
  if (!agent.draft_config || Object.keys(agent.draft_config).length === 0) return agent;
  const draft = agent.draft_config;
  const merged: AgentSetting = { ...agent };
  if ("name" in draft) merged.name = draft.name as string | null;
  if ("description" in draft) merged.description = draft.description as string | null;
  if ("llm_model" in draft) merged.llm_model = draft.llm_model as string | null;
  if ("system_prompt" in draft) merged.system_prompt = draft.system_prompt as string | null;
  if ("retrieval_top_k" in draft) merged.retrieval_top_k = draft.retrieval_top_k as number;
  if ("connected_sources" in draft) merged.connected_sources = draft.connected_sources as string[] | null;
  if ("connected_connectors" in draft) merged.connected_connectors = draft.connected_connectors as string[] | null;
  if ("tools" in draft) merged.tools = draft.tools as string[] | null;
  if ("web_search_max_results" in draft) merged.web_search_max_results = draft.web_search_max_results as number;
  if ("jira_tickets_limit" in draft) merged.jira_tickets_limit = draft.jira_tickets_limit as number;
  if ("is_orchestrator" in draft) merged.is_orchestrator = draft.is_orchestrator as boolean;
  if ("routes_to" in draft) merged.routes_to = draft.routes_to as string[] | null;
  if ("suggested_prompts" in draft) merged.suggested_prompts = draft.suggested_prompts as string[] | null;
  if ("visibility" in draft) merged.visibility = draft.visibility as string;
  if ("created_by" in draft) merged.created_by = draft.created_by as string | null;
  if ("allow_uploads" in draft) merged.allow_uploads = draft.allow_uploads as boolean;
  if ("allowed_users" in draft) merged.allowed_users = draft.allowed_users as string[] | null;
  if ("beta_users" in draft) merged.beta_users = draft.beta_users as string[] | null;
  if ("agent_type" in draft) merged.agent_type = draft.agent_type as string;
  if ("research_config" in draft) merged.research_config = draft.research_config as AgentSetting["research_config"];
  if ("memory_enabled" in draft) merged.memory_enabled = draft.memory_enabled as boolean;
  if ("memory_verification_policy" in draft) {
    merged.memory_verification_policy = draft.memory_verification_policy as AgentSetting["memory_verification_policy"];
  }
  return merged;
}

export const makeDefaultNewAgent = (ownerEmail = ""): AgentSettingCreate => ({
  ...DEFAULT_NEW_AGENT,
  created_by: ownerEmail,
});

export function hasDraftChanges(agent: AgentSetting | null): boolean {
  if (!agent) return false;
  if (!agent.is_published) return false;
  return agent.draft_config !== null && Object.keys(agent.draft_config).length > 0;
}

function editableAgentFields(agent: AgentSetting): Record<string, unknown> {
  const {
    id, slug, created_at, updated_at, updated_by, is_published, published_at, draft_config,
    visibility, allowed_users, beta_users, ...rest
  } = agent;
  return rest;
}

export function mergeUnsavedAgentEdits(current: AgentSetting, baseline: AgentSetting, refreshed: AgentSetting): AgentSetting {
  const currentFields = editableAgentFields(current);
  const baselineFields = editableAgentFields(baseline);
  const changed = Object.fromEntries(Object.entries(currentFields).filter(([key, value]) => key !== "published_version_id" && key !== "sovereignty_status" && JSON.stringify(value) !== JSON.stringify(baselineFields[key])));
  return { ...refreshed, ...changed };
}

export function hasUnsavedEdits(current: AgentSetting | null, baseline: AgentSetting | null): boolean {
  if (!current || !baseline) return false;
  return JSON.stringify(editableAgentFields(current)) !== JSON.stringify(editableAgentFields(baseline));
}
