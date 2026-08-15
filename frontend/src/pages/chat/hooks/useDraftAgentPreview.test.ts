import { describe, expect, it, vi } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";
import { useDraftAgentPreview } from "./useDraftAgentPreview";
import { api } from "@/lib/api";
import type { AgentSetting } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getAgentSetting: vi.fn(),
  },
}));

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: null,
    llm_model: null,
    system_prompt: null,
    retrieval_top_k: 5,
    retrieval_enabled: false,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: ["live_tool"],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: ["live chip"],
    mode_profile: null,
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

const mockGetAgentSetting = vi.mocked(api.getAgentSetting);

describe("useDraftAgentPreview", () => {
  it("returns null and never fetches when testDraft is false", () => {
    const { result } = renderHook(() => useDraftAgentPreview(false, "hr", true));
    expect(result.current).toBeNull();
    expect(mockGetAgentSetting).not.toHaveBeenCalled();
  });

  it("returns null and never fetches when selectedAgent is empty", () => {
    const { result } = renderHook(() => useDraftAgentPreview(true, "", true));
    expect(result.current).toBeNull();
    expect(mockGetAgentSetting).not.toHaveBeenCalled();
  });

  it("returns null and never fetches when canPreviewDraft is false", () => {
    const { result } = renderHook(() => useDraftAgentPreview(true, "hr", false));
    expect(result.current).toBeNull();
    expect(mockGetAgentSetting).not.toHaveBeenCalled();
  });

  it("fetches and returns the merged draft tools and suggested_prompts when all conditions are met", async () => {
    mockGetAgentSetting.mockResolvedValueOnce(
      makeAgent({
        tools: ["live_tool"],
        suggested_prompts: ["live chip"],
        draft_config: { tools: ["live_tool", "create_jira_ticket"], suggested_prompts: ["draft chip"] },
      })
    );
    const { result } = renderHook(() => useDraftAgentPreview(true, "hr", true));

    await waitFor(() =>
      expect(result.current).toEqual({
        tools: ["live_tool", "create_jira_ticket"],
        suggested_prompts: ["draft chip"],
      })
    );
    expect(mockGetAgentSetting).toHaveBeenCalledWith("hr");
  });

  it("resets to null instead of throwing when the fetch rejects", async () => {
    mockGetAgentSetting.mockResolvedValueOnce(
      makeAgent({ draft_config: { suggested_prompts: ["draft chip"] } })
    );
    const { result, rerender } = renderHook(
      ({ agent }: { agent: string }) => useDraftAgentPreview(true, agent, true),
      { initialProps: { agent: "hr" } }
    );
    await waitFor(() => expect(result.current).toEqual({ tools: ["live_tool"], suggested_prompts: ["draft chip"] }));

    mockGetAgentSetting.mockRejectedValueOnce(new Error("network error"));
    rerender({ agent: "finance" });

    await waitFor(() => expect(result.current).toBeNull());
  });
});
