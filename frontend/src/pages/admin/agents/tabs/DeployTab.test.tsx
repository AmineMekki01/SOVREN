import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import DeployTab from "./DeployTab";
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

describe("DeployTab", () => {
  it("shows the 'all' visibility label when visibility is all", () => {
    render(<DeployTab selected={makeAgent({ visibility: "all" })} users={[]} />);

    expect(screen.getByText("deployTab.visibilityAll")).toBeInTheDocument();
  });

  it("lists allowed users by display name when visibility is restricted", () => {
    render(
      <DeployTab
        selected={makeAgent({ visibility: "restricted", allowed_users: ["jane@example.com"] })}
        users={[makeUser()]}
      />
    );

    expect(screen.getByText("deployTab.visibilityRestricted")).toBeInTheDocument();
    expect(screen.getByText("Jane Doe — jane@example.com")).toBeInTheDocument();
  });

  it("falls back to the raw email when the user isn't found", () => {
    render(
      <DeployTab
        selected={makeAgent({ visibility: "restricted", allowed_users: ["unknown@example.com"] })}
        users={[]}
      />
    );

    expect(screen.getByText("unknown@example.com")).toBeInTheDocument();
  });

  it("shows the beta testers section only when there are beta users", () => {
    const { rerender } = render(<DeployTab selected={makeAgent({ beta_users: [] })} users={[]} />);
    expect(screen.queryByText("deployTab.betaTesters")).not.toBeInTheDocument();

    rerender(
      <DeployTab selected={makeAgent({ beta_users: ["jane@example.com"] })} users={[makeUser()]} />
    );
    expect(screen.getByText("deployTab.betaTesters")).toBeInTheDocument();
    expect(screen.getByText("Jane Doe — jane@example.com")).toBeInTheDocument();
  });
});
