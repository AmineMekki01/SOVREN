import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AgentListTable from "./AgentListTable";
import { formatDateTime } from "./agentUtils";
import type { AgentSetting, DbUser } from "@/lib/api";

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
    visibility: "all",
    created_by: "jane@example.com",
    allow_uploads: true,
    allowed_users: [],
    beta_users: [],
    agent_type: "standard",
    research_config: null,
    legal_config: null,
    memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-02T00:00:00Z",
    draft_config: null,
    is_published: false,
    published_at: null,
    published_version_id: null,
    ...overrides,
  };
}

function makeUser(overrides: Partial<DbUser> = {}): DbUser {
  return {
    id: "user-1",
    email: "jane@example.com",
    first_name: "Jane",
    last_name: "Doe",
    occupation: null,
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AgentListTable", () => {
  it("renders the empty state when there are no agents and not loading", () => {
    render(
      <AgentListTable
        agents={[]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.getByText("listTable.noAgentsConfigured")).toBeInTheDocument();
  });

  it("does not show the empty state while loading", () => {
    render(
      <AgentListTable
        agents={[]}
        users={[]}
        loading={true}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.queryByText("listTable.noAgentsConfigured")).not.toBeInTheDocument();
  });

  it("resolves the owner's display name from the users list", () => {
    render(
      <AgentListTable
        agents={[makeAgent()]}
        users={[makeUser()]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(within(screen.getByRole("table")).getByText("Jane Doe")).toBeInTheDocument();
  });

  it("shows 'unassigned' when the agent has no owner", () => {
    render(
      <AgentListTable
        agents={[makeAgent({ created_by: null })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.getByText("listTable.unassigned")).toBeInTheDocument();
  });

  it("shows the created and modified dates for each agent", () => {
    render(
      <AgentListTable
        agents={[makeAgent({ created_at: "2026-01-01T00:00:00Z", updated_at: "2026-02-03T04:05:00Z" })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    const table = screen.getByRole("table");
    expect(within(table).getByText("listTable.colCreated")).toBeInTheDocument();
    expect(within(table).getByText("listTable.colModified")).toBeInTheDocument();
    expect(within(table).getByText(formatDateTime("2026-01-01T00:00:00Z"))).toBeInTheDocument();
    expect(within(table).getByText(formatDateTime("2026-02-03T04:05:00Z"))).toBeInTheDocument();
  });

  it("shows who last modified the agent and hides the byline when unknown", () => {
    render(
      <AgentListTable
        agents={[
          makeAgent({ slug: "hr", updated_by: "mark@example.com" }),
          makeAgent({ slug: "sales", name: "Sales", updated_by: null }),
        ]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.getByText("listTable.modifiedBy")).toBeInTheDocument();
    expect(screen.getAllByText("listTable.modifiedBy")).toHaveLength(1);
  });

  it("shows 'not published' when the agent has no published version", () => {
    render(
      <AgentListTable
        agents={[makeAgent({ is_published: false })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.getByText("listTable.notPublished")).toBeInTheDocument();
  });

  it("clicking a row calls onSelect with that agent's slug", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(
      <AgentListTable
        agents={[makeAgent({ slug: "finance" })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={onSelect}
        onDelete={vi.fn()}
      />
    );

    await user.click(screen.getByText("HR"));

    expect(onSelect).toHaveBeenCalledWith("finance");
  });

  it("clicking delete calls onDelete without triggering onSelect", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const onDelete = vi.fn();
    render(
      <AgentListTable
        agents={[makeAgent({ slug: "finance" })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={onSelect}
        onDelete={onDelete}
      />
    );

    await user.click(screen.getByTitle("listTable.deleteAgent"));

    expect(onDelete).toHaveBeenCalledWith("finance");
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("shows the sovereignty drift badge when the published model breaches the current profile", () => {
    render(
      <AgentListTable
        agents={[makeAgent({ sovereignty_status: "frontier_only" })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.getByText("listTable.sovereigntyFrontierOnlyTag")).toBeInTheDocument();
    expect(screen.queryByText("listTable.sovereigntySovereignOnlyTag")).not.toBeInTheDocument();
  });

  it("shows the frontier-available badge when the published model is stricter than needed", () => {
    render(
      <AgentListTable
        agents={[makeAgent({ sovereignty_status: "sovereign_only" })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.getByText("listTable.sovereigntySovereignOnlyTag")).toBeInTheDocument();
    expect(screen.queryByText("listTable.sovereigntyFrontierOnlyTag")).not.toBeInTheDocument();
  });

  it("shows no badge when the agent's model is compliant", () => {
    render(
      <AgentListTable
        agents={[makeAgent({ sovereignty_status: null })]}
        users={[]}
        loading={false}
        selectedSlug={null}
        onSelect={vi.fn()}
        onDelete={vi.fn()}
      />
    );

    expect(screen.queryByText("listTable.sovereigntyFrontierOnlyTag")).not.toBeInTheDocument();
    expect(screen.queryByText("listTable.sovereigntySovereignOnlyTag")).not.toBeInTheDocument();
  });
});
