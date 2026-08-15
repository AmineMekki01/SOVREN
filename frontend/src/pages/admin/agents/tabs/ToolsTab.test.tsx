import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ToolsTab from "./ToolsTab";
import type { AgentSetting } from "@/lib/api";

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: null,
    llm_model: null,
    system_prompt: null,
    retrieval_top_k: 5,
    retrieval_enabled: true,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: [],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: [],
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
    is_published: false,
    published_at: null,
    published_version_id: null,
    ...overrides,
  };
}

describe("ToolsTab", () => {
  it("passes the agent's tools and config values through to ToolsGrid", () => {
    render(
      <ToolsTab
        selected={makeAgent({ tools: ["web_search"], web_search_max_results: 7 })}
        setSelected={vi.fn()}
        toggleTool={vi.fn()}
      />
    );

    expect(screen.getAllByRole("switch")[0]).toHaveAttribute("aria-checked", "true");
    expect(screen.getByDisplayValue("7")).toBeInTheDocument();
  });

  it("toggling a tool calls toggleTool with the agent and the tool key", async () => {
    const user = userEvent.setup();
    const toggleTool = vi.fn();
    const agent = makeAgent();
    render(<ToolsTab selected={agent} setSelected={vi.fn()} toggleTool={toggleTool} />);

    await user.click(screen.getAllByRole("switch")[0]);

    expect(toggleTool).toHaveBeenCalledWith(agent, "web_search");
  });

  it("changing a config value calls setSelected with the updated field", () => {
    const setSelected = vi.fn();
    render(
      <ToolsTab
        selected={makeAgent({ tools: ["web_search"], web_search_max_results: 5 })}
        setSelected={setSelected}
        toggleTool={vi.fn()}
      />
    );

    fireEvent.change(screen.getByDisplayValue("5"), { target: { value: "3" } });

    expect(setSelected).toHaveBeenLastCalledWith(
      expect.objectContaining({ web_search_max_results: 3 })
    );
  });
});
