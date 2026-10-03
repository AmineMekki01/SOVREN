import { describe, expect, it } from "vitest";
import {
  diffWords,
  formatDateTime,
  formatElapsedDuration,
  hasUnsavedEdits,
  mergeAgentDraft,
  mergeUnsavedAgentEdits,
  resolveSourceNames,
} from "./agentUtils";
import type { AgentSetting } from "@/lib/api";

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: null,
    llm_model: null,
    system_prompt: "old prompt",
    retrieval_top_k: 5,
    retrieval_enabled: false,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: [],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: [],
    visibility: "all",
    created_by: null,
    allow_uploads: true,
    allowed_users: [],
    beta_users: [],
    agent_type: "standard",
    research_config: null,
    legal_config: null,
    memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    draft_config: null,
    is_published: true,
    published_at: "2026-01-01T00:00:00Z",
    published_version_id: null,
    ...overrides,
  };
}

describe("diffWords", () => {
  it("marks unchanged words as same and changed words as del/ins", () => {
    // The underlying LCS-based diff prefers "ins" over "del" on a tie in
    // the DP table -- for this input that means "slow" (ins) is emitted
    // before "quick" (del) at the point of divergence, not the reverse.
    const result = diffWords("the quick fox", "the slow fox");
    expect(result).toEqual([
      { type: "same", text: "the" },
      { type: "same", text: " " },
      { type: "ins", text: "slow" },
      { type: "del", text: "quick" },
      { type: "same", text: " " },
      { type: "same", text: "fox" },
    ]);
  });
});

describe("formatDateTime", () => {
  it("returns '-' for null/undefined", () => {
    expect(formatDateTime(null)).toBe("-");
    expect(formatDateTime(undefined)).toBe("-");
  });

  it("returns the raw string for an unparseable date", () => {
    expect(formatDateTime("not-a-date")).toBe("not-a-date");
  });

  it("formats a valid ISO string to a non-empty date+time string", () => {
    const formatted = formatDateTime("2026-07-30T14:15:00Z");
    expect(formatted).not.toBe("-");
    expect(formatted.length).toBeGreaterThan(0);
  });
});

describe("formatElapsedDuration", () => {
  it("returns null when either timestamp is missing or invalid", () => {
    expect(formatElapsedDuration(null, "2026-01-01T00:00:00Z")).toBeNull();
    expect(formatElapsedDuration("invalid", "2026-01-01T00:00:00Z")).toBeNull();
  });

  it("formats elapsed seconds, minutes, and hours", () => {
    expect(formatElapsedDuration("2026-01-01T00:00:00Z", "2026-01-01T00:00:05.400Z")).toBe("5.4s");
    expect(formatElapsedDuration("2026-01-01T00:00:00Z", "2026-01-01T00:01:05Z")).toBe("1m 5s");
    expect(formatElapsedDuration("2026-01-01T00:00:00Z", "2026-01-01T01:02:03Z")).toBe("1h 2m 3s");
  });
});

describe("resolveSourceNames", () => {
  it("returns '-' for null/empty ids", () => {
    expect(resolveSourceNames(null, [])).toBe("-");
    expect(resolveSourceNames([], [])).toBe("-");
  });

  it("resolves ids to names, falling back to the id when not found", () => {
    const sources = [{ id: "s1", name: "Handbook" } as any];
    expect(resolveSourceNames(["s1", "s2"], sources)).toBe("Handbook, s2");
  });
});

describe("mergeAgentDraft", () => {
  it("returns the agent unchanged when there is no draft_config", () => {
    const agent = makeAgent({ draft_config: null });
    expect(mergeAgentDraft(agent)).toBe(agent);
  });

  it("merges draft_config fields over the live values, including suggested_prompts", () => {
    const agent = makeAgent({
      system_prompt: "live prompt",
      suggested_prompts: ["live prompt chip"],
      draft_config: { system_prompt: "draft prompt", suggested_prompts: ["draft chip"] },
    });
    const merged = mergeAgentDraft(agent);
    expect(merged.system_prompt).toBe("draft prompt");
    expect(merged.suggested_prompts).toEqual(["draft chip"]);
  });
});

describe("mergeUnsavedAgentEdits", () => {
  it("preserves only locally changed editable fields while retaining server skill drafts and metadata", () => {
    const baseline = makeAgent();
    const current = makeAgent({ name: "Local name", tools: ["web_search"], connected_sources: ["source-1"], visibility: "restricted", allowed_users: ["local@example.com"], updated_at: "local", draft_config: { skill_ids: ["old"] }, published_version_id: "local-version", sovereignty_status: "frontier_only" });
    const refreshed = makeAgent({ name: "Server name", description: "Server description", tools: ["server-tool"], connected_sources: ["server-source"], visibility: "admin_only", allowed_users: ["server@example.com"], updated_at: "fresh", draft_config: { skill_ids: ["managed-1"] }, published_at: "fresh-published", published_version_id: "fresh-version", sovereignty_status: "sovereign_only" });
    const snapshots = [baseline, current, refreshed].map((value) => JSON.stringify(value));
    const merged = mergeUnsavedAgentEdits(current, baseline, refreshed);
    expect(merged).toMatchObject({ name: "Local name", tools: ["web_search"], connected_sources: ["source-1"], description: "Server description", visibility: "admin_only", allowed_users: ["server@example.com"], updated_at: "fresh", published_at: "fresh-published", draft_config: { skill_ids: ["managed-1"] } });
    expect(merged.published_version_id).toBe("fresh-version");
    expect(merged.sovereignty_status).toBe("sovereign_only");
    expect(merged).not.toBe(refreshed);
    expect([baseline, current, refreshed].map((value) => JSON.stringify(value))).toEqual(snapshots);
    expect(hasUnsavedEdits(merged, refreshed)).toBe(true);
  });

  it("respects all refreshed fields when the editor has no local changes", () => {
    const baseline = makeAgent();
    const refreshed = makeAgent({ name: "Updated name", tools: ["server-tool"], connected_sources: ["server-source"], description: "Updated description", draft_config: { skill_ids: ["managed-1"] } });
    const merged = mergeUnsavedAgentEdits(makeAgent(), baseline, refreshed);
    expect(merged).toEqual(refreshed);
    expect(hasUnsavedEdits(merged, refreshed)).toBe(false);
  });

  it("preserves locally cleared and null fields using value comparisons", () => {
    const baseline = makeAgent({ tools: ["web_search"], name: "Name", connected_sources: ["source-1"] });
    const current = makeAgent({ tools: [], name: null, connected_sources: null });
    const refreshed = makeAgent({ tools: ["other"], name: "Server", connected_sources: ["other"] });
    expect(mergeUnsavedAgentEdits(current, baseline, refreshed)).toMatchObject({ tools: [], name: null, connected_sources: null });
  });
});

describe("hasUnsavedEdits", () => {
  it("returns false when current or baseline is null", () => {
    expect(hasUnsavedEdits(null, makeAgent())).toBe(false);
    expect(hasUnsavedEdits(makeAgent(), null)).toBe(false);
  });

  it("returns false when nothing editable changed", () => {
    const baseline = makeAgent();
    const current = makeAgent();
    expect(hasUnsavedEdits(current, baseline)).toBe(false);
  });

  it("returns true when an editable field changed", () => {
    const baseline = makeAgent({ system_prompt: "old" });
    const current = makeAgent({ system_prompt: "new" });
    expect(hasUnsavedEdits(current, baseline)).toBe(true);
  });
});
