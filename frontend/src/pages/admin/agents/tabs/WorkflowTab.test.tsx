import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import WorkflowTab from "./WorkflowTab";
import type { AgentSetting } from "@/lib/api";

vi.mock("@/pages/admin/agents/AgentWorkflowEditor", () => ({
  default: ({ agentSlug }: { agentSlug: string }) => <div>workflow editor for {agentSlug}</div>,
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

describe("WorkflowTab", () => {
  it("renders the header text and passes the selected agent's slug to the editor", () => {
    render(<WorkflowTab selected={makeAgent({ slug: "finance" })} agents={[]} />);

    expect(screen.getByText("workflowTab.title")).toBeInTheDocument();
    expect(screen.getByText("workflow editor for finance")).toBeInTheDocument();
  });
});
