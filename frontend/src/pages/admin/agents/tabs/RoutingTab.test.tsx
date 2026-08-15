import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RoutingTab from "./RoutingTab";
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

describe("RoutingTab", () => {
  it("toggling 'Enable Routing' calls setSelected with is_router true and is_orchestrator false", async () => {
    const user = userEvent.setup();
    const selected = makeAgent({ is_router: false, is_orchestrator: true });
    const setSelected = vi.fn();
    render(
      <RoutingTab selected={selected} setSelected={setSelected} agents={[selected]} toggleRoute={vi.fn()} />
    );

    const radio = screen.getByRole("radio", { name: /enableRouting/i });
    await user.click(radio);

    expect(setSelected).toHaveBeenCalledWith({ ...selected, is_router: true, is_orchestrator: false });
  });

  it("renders one routes-to row per other agent and calls toggleRoute on click", async () => {
    const user = userEvent.setup();
    const selected = makeAgent({ slug: "hr", is_router: true, routes_to: [] });
    const other = makeAgent({ slug: "finance", name: "Finance" });
    const toggleRoute = vi.fn();
    render(
      <RoutingTab selected={selected} setSelected={vi.fn()} agents={[selected, other]} toggleRoute={toggleRoute} />
    );

    const row = screen.getByRole("checkbox", { name: /Finance/i });
    await user.click(row);

    expect(toggleRoute).toHaveBeenCalledWith(selected, "finance");
  });

  it("does not render the routes-to checklist when routing is disabled", () => {
    const selected = makeAgent({ is_router: false });
    render(
      <RoutingTab selected={selected} setSelected={vi.fn()} agents={[selected]} toggleRoute={vi.fn()} />
    );
    expect(screen.queryByText(/routesTo/i)).not.toBeInTheDocument();
  });
});
