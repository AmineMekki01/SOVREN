import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import WorkflowTab from "./WorkflowTab";
import type { AgentSetting, AgentWorkflowSummary } from "@/lib/api";
import { api } from "@/lib/api";

function renderTab(selected: AgentSetting) {
  return render(
    <MemoryRouter>
      <WorkflowTab selected={selected} agents={[]} />
    </MemoryRouter>
  );
}

vi.mock("@/lib/api", () => ({
  api: {
    listWorkflowCatalog: vi.fn(),
    updateWorkflowAssignments: vi.fn(),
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

const workflow: AgentWorkflowSummary = {
  id: "workflow-1",
  owner_agent_slug: "hr",
  slug: "offboarding",
  name: "Employee Offboarding",
  enabled: true,
  assigned_agent_slugs: [],
  is_published: true,
  last_run_at: null,
  updated_at: "2026-01-01T00:00:00Z",
};

describe("WorkflowTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listWorkflowCatalog).mockResolvedValue([workflow]);
    vi.mocked(api.updateWorkflowAssignments).mockResolvedValue(workflow);
  });

  it("renders attached workflows and the attach action", async () => {
    renderTab(makeAgent({ slug: "finance" }));

    expect(await screen.findByText("workflowTab.attach")).toBeInTheDocument();
    expect(screen.getByText("workflowTab.empty")).toBeInTheDocument();
  });

  it("searches and attaches a workflow", async () => {
    const user = userEvent.setup();
    renderTab(makeAgent({ slug: "finance" }));

    await user.click(await screen.findByText("workflowTab.attach"));
    await user.type(screen.getByPlaceholderText("workflowTab.searchPlaceholder"), "offboarding");
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("workflowTab.save"));

    expect(api.updateWorkflowAssignments).toHaveBeenCalledWith("offboarding", ["finance"]);
  });
});
