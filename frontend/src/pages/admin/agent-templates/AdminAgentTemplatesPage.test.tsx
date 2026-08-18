import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminAgentTemplates from "./AdminAgentTemplatesPage";
import type { AgentSetting, AgentTemplate, AgentTemplateDetail, Connector } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/api", () => ({
  api: {
    listAgentTemplates: vi.fn(),
    listConnectors: vi.fn(),
    listAgentSettings: vi.fn(),
    getAgentTemplate: vi.fn(),
    deployAgentTemplate: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeTemplate(overrides: Partial<AgentTemplate> = {}): AgentTemplate {
  return {
    id: "hr-onboarding",
    name: "HR Onboarding",
    description: "Helps new hires get set up",
    tags: ["hr", "starter"],
    ...overrides,
  };
}

function makeDetail(overrides: Partial<AgentTemplateDetail> = {}): AgentTemplateDetail {
  return {
    id: "hr-onboarding",
    name: "HR Onboarding",
    description: "Helps new hires get set up",
    tags: ["hr", "starter"],
    agent_config: { llm_model: "gpt-mini", tools: [], connected_sources: [] },
    workflows: [],
    ...overrides,
  };
}

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1", slug: "existing-agent", name: "Existing", description: "", llm_model: null,
    system_prompt: "", retrieval_top_k: 5, retrieval_enabled: true, web_search_enabled: false,
    web_search_max_results: 5, jira_tickets_limit: 20, connected_sources: [], tools: [],
    is_orchestrator: false, is_router: false, routes_to: [], suggested_prompts: [],
    visibility: "all", created_by: null, allow_uploads: true, allowed_users: [], beta_users: [],
    agent_type: "standard", research_config: null,
    legal_config: null, memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z", draft_config: null,
    is_published: false, published_at: null, published_version_id: null,
    ...overrides,
  };
}

function makeConnector(overrides: Partial<Connector> = {}): Connector {
  return {
    id: "conn-1", slug: "jira-main", name: "Jira Main", connector_type: "jira",
    secret_id: "sec-1", secret_name: "Jira Token", config: null, created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminAgentTemplatesPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listAgentTemplates).mockResolvedValue([makeTemplate()]);
    vi.mocked(api.listConnectors).mockResolvedValue([]);
    vi.mocked(api.listAgentSettings).mockResolvedValue([]);
    vi.mocked(api.getAgentTemplate).mockResolvedValue(makeDetail());
  });

  it("loads and renders template cards with their tags", async () => {
    render(<AdminAgentTemplates />);

    expect(await screen.findByText("HR Onboarding")).toBeInTheDocument();
    expect(screen.getByText("hr")).toBeInTheDocument();
    expect(screen.getByText("starter")).toBeInTheDocument();
  });

  it("shows a loading state before templates resolve", () => {
    vi.mocked(api.listAgentTemplates).mockReturnValue(new Promise(() => {}));
    render(<AdminAgentTemplates />);

    expect(screen.getByText("agentTemplates.loadingTemplates")).toBeInTheDocument();
  });

  it("shows an error banner when loading fails", async () => {
    vi.mocked(api.listAgentTemplates).mockRejectedValue(new Error("Load failed"));
    render(<AdminAgentTemplates />);

    expect(await screen.findByText("Load failed")).toBeInTheDocument();
  });

  it("clicking a template opens the preview modal with its model and tool details", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentTemplate).mockResolvedValue(
      makeDetail({ agent_config: { llm_model: "gpt-mini", tools: ["web_search"], connected_sources: [] } })
    );
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));

    expect(await screen.findByText("gpt-mini")).toBeInTheDocument();
    expect(screen.getByText("web_search")).toBeInTheDocument();
  });

  it("shows a jira-dependency warning when the template needs a jira connector and none exists", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentTemplate).mockResolvedValue(
      makeDetail({ agent_config: { llm_model: "gpt-mini", tools: ["create_jira_ticket"] } })
    );
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));

    expect(await screen.findByText(/jiraConnectorMissingPrefix/)).toBeInTheDocument();
  });

  it("shows the jira-connector-configured message when a jira connector exists", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConnectors).mockResolvedValue([makeConnector()]);
    vi.mocked(api.getAgentTemplate).mockResolvedValue(
      makeDetail({ agent_config: { llm_model: "gpt-mini", tools: ["create_jira_ticket"] } })
    );
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));

    expect(await screen.findByText("agentTemplates.jiraConnectorConfigured")).toBeInTheDocument();
  });

  it("shows a slug-exists warning and disables deploy when the typed slug matches an existing agent", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent({ slug: "hr-onboarding-1" })]);
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));
    await screen.findByDisplayValue("hr-onboarding-1");

    expect(screen.getByText(/slugExistsPrefix/)).toBeInTheDocument();
    expect(screen.getByText("agentTemplates.addAgent").closest("button")).toBeDisabled();
  });

  it("deploying calls deployAgentTemplate and shows the deployed notice", async () => {
    const user = userEvent.setup();
    vi.mocked(api.deployAgentTemplate).mockResolvedValue(makeAgent({ slug: "hr-onboarding-1" }));
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));
    await screen.findByDisplayValue("hr-onboarding-1");
    await user.click(screen.getByText("agentTemplates.addAgent"));

    await waitFor(() =>
      expect(api.deployAgentTemplate).toHaveBeenCalledWith(
        "hr-onboarding",
        expect.objectContaining({ slug: "hr-onboarding-1" })
      )
    );
    expect(await screen.findByText("agentTemplates.deployedNotice")).toBeInTheDocument();
  });

  it("shows a deploy error message when deployment fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.deployAgentTemplate).mockRejectedValue(new Error("Slug taken"));
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));
    await screen.findByDisplayValue("hr-onboarding-1");
    await user.click(screen.getByText("agentTemplates.addAgent"));

    expect(await screen.findByText("Slug taken")).toBeInTheDocument();
  });

  it("locks the slug to the canonical value for a singleton agent type", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentTemplate).mockResolvedValue(
      makeDetail({
        id: "deep_research",
        name: "Deep Research Agent",
        agent_config: { llm_model: "gpt-mini", tools: [], agent_type: "deep_research" },
      })
    );
    vi.mocked(api.listAgentTemplates).mockResolvedValue([makeTemplate({ id: "deep_research", name: "Deep Research Agent" })]);
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("Deep Research Agent"));

    const slugInput = await screen.findByDisplayValue("deep_research");
    expect(slugInput).toBeDisabled();
    expect(screen.getByText("agentTemplates.singletonNotice")).toBeInTheDocument();
  });

  it("shows an already-deployed notice and disables deploy when a singleton agent already exists", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValue([
      makeAgent({ slug: "deep_research", agent_type: "deep_research" }),
    ]);
    vi.mocked(api.getAgentTemplate).mockResolvedValue(
      makeDetail({
        id: "deep_research",
        name: "Deep Research Agent",
        agent_config: { llm_model: "gpt-mini", tools: [], agent_type: "deep_research" },
      })
    );
    vi.mocked(api.listAgentTemplates).mockResolvedValue([makeTemplate({ id: "deep_research", name: "Deep Research Agent" })]);
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("Deep Research Agent"));
    await screen.findByDisplayValue("deep_research");

    expect(screen.getByText("agentTemplates.singletonAlreadyDeployed")).toBeInTheDocument();
    expect(screen.getByText("agentTemplates.addAgent").closest("button")).toBeDisabled();
  });

  it("closing the preview modal removes it from the document", async () => {
    const user = userEvent.setup();
    render(<AdminAgentTemplates />);

    await user.click(await screen.findByText("HR Onboarding"));
    await screen.findByDisplayValue("hr-onboarding-1");
    await user.click(screen.getByText("agentTemplates.cancel"));

    expect(screen.queryByText("agentTemplates.slug")).not.toBeInTheDocument();
  });
});
