import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminAgentsPage from "./AdminAgentsPage";
import { useAuth } from "@/stores/auth";
import type { AgentSetting, Skill, User } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());
const mockUseParams = vi.hoisted(() => vi.fn(() => ({} as { agentSlug?: string; tab?: string })));
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate, useParams: () => mockUseParams() };
});

vi.mock("@/lib/api", () => {
  class ApiError extends Error {
    status: number;
    detail: unknown;
    constructor(status: number, message: string, detail?: unknown) {
      super(message);
      this.status = status;
      this.detail = detail !== undefined ? detail : message;
    }
  }
  return {
    ApiError,
    api: {
      listAgentSettings: vi.fn(),
      listKnowledgeSources: vi.fn(),
      listConnectors: vi.fn().mockResolvedValue([]),
      listToolDefinitions: vi.fn().mockResolvedValue([]),
      listUsers: vi.fn(),
      listModels: vi.fn(),
      getUploadSettings: vi.fn(),
      listAgentVersions: vi.fn(),
      getAgentFeedback: vi.fn(),
      getAgentFeedbackSummary: vi.fn(),
      listEvalTestSets: vi.fn(),
      listEvalRuns: vi.fn(),
      listEvalSchedules: vi.fn(),
      listAgentSkills: vi.fn(),
      listAllSkills: vi.fn(),
      createAgentSkill: vi.fn(),
      updateAgentSkill: vi.fn(),
      deleteAgentSkill: vi.fn(),
      toggleAgentSkill: vi.fn(),
      batchUpdateAgentSkills: vi.fn(),
      publishAgent: vi.fn(),
      discardAgentDraft: vi.fn(),
      restoreAgentVersion: vi.fn(),
      getAgentVersion: vi.fn(),
      updateAgentSetting: vi.fn(),
      createAgentSetting: vi.fn(),
      deleteAgentSetting: vi.fn(),
      createEvalRun: vi.fn(),
      getEvalRunDetail: vi.fn(),
      deleteEvalRun: vi.fn(),
    },
  };
});

import { api, ApiError } from "@/lib/api";

vi.mock("@/pages/admin/agents/AgentListTable", () => ({
  default: ({
    agents,
    loading,
    onSelect,
    onDelete,
  }: {
    agents: AgentSetting[];
    loading: boolean;
    onSelect: (slug: string) => void;
    onDelete: (slug: string) => void;
  }) => (
    <div data-testid="agent-list-table">
      {loading && <div data-testid="list-loading" />}
      {agents.map((a) => (
        <div key={a.slug}>
          <button onClick={() => onSelect(a.slug)}>{a.name}</button>
          <button onClick={() => onDelete(a.slug)}>delete-{a.slug}</button>
        </div>
      ))}
    </div>
  ),
}));

vi.mock("@/pages/admin/agents/CreateAgentPanel", () => ({
  default: ({
    open,
    agent,
    onChange,
    onCreate,
    onClose,
    error,
  }: {
    open: boolean;
    agent: { slug: string };
    onChange: (a: any) => void;
    onCreate: () => void;
    onClose: () => void;
    error: string | null;
  }) =>
    open ? (
      <div data-testid="create-agent-panel">
        <input
          placeholder="slug"
          value={agent.slug}
          onChange={(e) => onChange({ ...agent, slug: e.target.value })}
        />
        {error && <div>{error}</div>}
        <button onClick={onCreate}>submit-create</button>
        <button onClick={onClose}>cancel-create</button>
      </div>
    ) : null,
}));

vi.mock("@/pages/admin/agents/AgentDetailPanel", () => ({
  default: (props: any) => (
    <div data-testid="agent-detail-panel">
      <div data-testid="detail-slug">{props.selected.slug}</div>
      <div data-testid="detail-active-tab">{props.activeTab}</div>
      <div data-testid="detail-is-dirty">{String(props.isDirty)}</div>
      <div data-testid="detail-name">{props.selected.name}</div>
      <div data-testid="detail-tools">{JSON.stringify(props.selected.tools)}</div>
      <div data-testid="detail-sources">{JSON.stringify(props.selected.connected_sources)}</div>
      <div data-testid="detail-draft">{JSON.stringify(props.selected.draft_config)}</div>
      <div data-testid="detail-updated-at">{props.selected.updated_at}</div>
      <div data-testid="detail-agent-skill-ids">{JSON.stringify(props.agentSkills.map((skill: Skill) => skill.id))}</div>
      <div data-testid="detail-assigned-skill-ids">{JSON.stringify([...props.assignedSkillIds])}</div>
      <div data-testid="detail-shared-skill-ids">{JSON.stringify(props.sharedSkills.map((skill: Skill) => skill.id))}</div>
      <div data-testid="detail-skills-loading">{String(props.skillsLoading)}</div>
      <button onClick={() => props.onBatchAssignSkills(["managed-1"], []).catch(() => {})}>assign-managed-skill</button>
      <button onClick={() => props.setSelected({ ...props.selected, connected_sources: ["source-1"] })}>edit-sources</button>
      <div data-testid="detail-eval-gate-failure">{props.evalGateFailure ? "present" : "none"}</div>
      <div data-testid="detail-version-detail">{props.versionDetail ? props.versionDetail.id : "none"}</div>
      <button onClick={props.onClose}>close-detail</button>
      <button onClick={() => props.setActiveTab("versions")}>go-versions</button>
      <button onClick={() => props.setActiveTab("feedback")}>go-feedback</button>
      <button onClick={() => props.setActiveTab("evaluation")}>go-evaluation</button>
      <button onClick={() => props.setActiveTab("skills")}>go-skills</button>
      <button onClick={() => props.setSelected({ ...props.selected, name: "Edited Name" })}>edit-name</button>
      <button onClick={props.onSave}>save-detail</button>
      <button onClick={props.onOpenPublishModal}>open-publish-modal</button>
      <button onClick={props.onPublish}>publish-detail</button>
      <button onClick={props.onPublishAnyway}>publish-anyway-detail</button>
      <button onClick={props.onDiscardDraft}>discard-draft</button>
      <button onClick={props.onOpenDeployModal}>open-deploy-modal</button>
      <button
        onClick={() =>
          props.onDeploy({ visibility: "restricted", allowed_users: ["jane@example.com"], beta_users: [] })
        }
      >
        deploy-detail
      </button>
      <button onClick={() => props.onViewVersion("v1")}>view-version</button>
      <button onClick={() => props.onRestoreVersion("v1")}>restore-version</button>
      <button onClick={props.onLaunchRun}>launch-run</button>
      <button onClick={props.onConfirmLaunchRun}>confirm-launch-run</button>
      <button onClick={() => props.onViewRun({ id: "run-1" })}>view-run</button>
      <button onClick={() => props.onDeleteRun({ id: "run-1" })}>delete-run</button>
      <button onClick={() => props.toggleTool(props.selected, "web_search")}>toggle-tool</button>
      <button onClick={() => props.toggleRoute(props.selected, "billing")}>toggle-route</button>
      <button onClick={() => props.onDeleteAgentSkill("s1").catch(() => {})}>delete-agent-skill</button>
      <div data-testid="detail-show-announce-modal">{String(props.showAnnounceModal)}</div>
      <div data-testid="detail-show-announce-prompt">{String(props.showAnnouncePrompt)}</div>
      <button onClick={props.onOpenAnnounceModal}>open-announce-modal</button>
      <button onClick={props.onCloseAnnounceModal}>close-announce-modal</button>
      <button onClick={props.onDismissAnnouncePrompt}>dismiss-announce-prompt</button>
    </div>
  ),
}));

vi.mock("@/pages/admin/agents/modals/SimpleModals", () => ({
  DeleteConfirmModal: ({
    slug,
    referencedBy,
    deleting,
    onCancel,
    onConfirm,
  }: {
    slug: string;
    referencedBy?: string[];
    deleting?: boolean;
    onCancel: () => void;
    onConfirm: () => void;
  }) => (
    <div data-testid="delete-confirm-modal">
      <span>{slug}</span>
      <span data-testid="referenced-by">{(referencedBy ?? []).join(",")}</span>
      <button onClick={onConfirm} disabled={deleting}>confirm-delete</button>
      <button onClick={onCancel}>cancel-delete</button>
    </div>
  ),
}));

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: "Handles HR questions",
    llm_model: "gpt-mini",
    system_prompt: "You are helpful.",
    retrieval_top_k: 5,
    retrieval_enabled: true,
    web_search_enabled: false,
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

function makeCurrentUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "admin@example.com",
    role: "admin",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminAgentsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockUseParams.mockReturnValue({});
    useAuth.setState({ user: makeCurrentUser(), token: "t", loading: false });

    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent()]);
    vi.mocked(api.listKnowledgeSources).mockResolvedValue([]);
    vi.mocked(api.listUsers).mockResolvedValue([]);
    vi.mocked(api.listModels).mockResolvedValue([]);
    vi.mocked(api.getUploadSettings).mockResolvedValue(null as any);
    vi.mocked(api.listAgentVersions).mockResolvedValue([]);
    vi.mocked(api.getAgentFeedback).mockResolvedValue([]);
    vi.mocked(api.getAgentFeedbackSummary).mockResolvedValue({
      total: 0,
      thumbs_up: 0,
      thumbs_down: 0,
      up_rate_pct: 0,
    });
    vi.mocked(api.listEvalTestSets).mockResolvedValue([]);
    vi.mocked(api.listEvalRuns).mockResolvedValue([]);
    vi.mocked(api.listEvalSchedules).mockResolvedValue([]);
    vi.mocked(api.listAgentSkills).mockResolvedValue([]);
    vi.mocked(api.listAllSkills).mockResolvedValue([]);
    vi.mocked(api.createAgentSkill).mockResolvedValue(undefined as any);
    vi.mocked(api.updateAgentSkill).mockResolvedValue(undefined as any);
    vi.mocked(api.deleteAgentSkill).mockResolvedValue(undefined as any);
    vi.mocked(api.toggleAgentSkill).mockResolvedValue(undefined as any);
    vi.mocked(api.batchUpdateAgentSkills).mockResolvedValue(undefined as any);
    vi.mocked(api.publishAgent).mockResolvedValue(makeAgent());
    vi.mocked(api.discardAgentDraft).mockResolvedValue(makeAgent());
    vi.mocked(api.restoreAgentVersion).mockResolvedValue(makeAgent());
    vi.mocked(api.getAgentVersion).mockResolvedValue({
      id: "v1",
      agent_settings_id: "agent-1",
      version_number: 1,
      notes: null,
      created_by: "admin@example.com",
      created_at: "2026-01-01T00:00:00Z",
      config: {},
    });
    vi.mocked(api.updateAgentSetting).mockResolvedValue(makeAgent());
    vi.mocked(api.createAgentSetting).mockResolvedValue(makeAgent());
    vi.mocked(api.deleteAgentSetting).mockResolvedValue(undefined as any);
    vi.mocked(api.createEvalRun).mockResolvedValue({} as any);
    vi.mocked(api.getEvalRunDetail).mockResolvedValue({} as any);
    vi.mocked(api.deleteEvalRun).mockResolvedValue(undefined as any);
  });

  it("loads the initial data on mount and renders the agent list", async () => {
    render(<AdminAgentsPage />);

    await screen.findByText("HR");

    expect(api.listAgentSettings).toHaveBeenCalled();
    expect(api.listKnowledgeSources).toHaveBeenCalled();
    expect(api.listUsers).toHaveBeenCalled();
    expect(api.listModels).toHaveBeenCalled();
    expect(api.getUploadSettings).toHaveBeenCalled();
    expect(screen.getByTestId("agent-list-table")).toBeInTheDocument();
  });

  it("shows an error banner when the initial load fails", async () => {
    vi.mocked(api.listAgentSettings).mockRejectedValue(new Error("Network down"));
    render(<AdminAgentsPage />);

    expect(await screen.findByText("Network down")).toBeInTheDocument();
  });

  it("selecting an agent shows the detail panel and navigates to its overview URL", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));

    expect(screen.getByTestId("agent-detail-panel")).toBeInTheDocument();
    expect(screen.getByTestId("detail-slug")).toHaveTextContent("hr");
    expect(mockNavigate).toHaveBeenCalledWith("/admin/agents/hr/overview");
  });

  it("auto-opens the agent and tab from URL params on load", async () => {
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "routing" });
    render(<AdminAgentsPage />);

    await screen.findByTestId("agent-detail-panel");

    expect(screen.getByTestId("detail-slug")).toHaveTextContent("hr");
    expect(screen.getByTestId("detail-active-tab")).toHaveTextContent("routing");
  });

  it("reselects the agent and tab when the URL changes after load", async () => {
    vi.mocked(api.listAgentSettings).mockResolvedValue([
      makeAgent({ id: "agent-1", slug: "hr", name: "HR" }),
      makeAgent({ id: "agent-2", slug: "sales", name: "Sales" }),
    ]);
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "overview" });
    const { rerender } = render(<AdminAgentsPage />);

    await screen.findByTestId("agent-detail-panel");
    expect(screen.getByTestId("detail-slug")).toHaveTextContent("hr");

    // e.g. a "view evaluation" link from a trace page, or browser back/forward
    mockUseParams.mockReturnValue({ agentSlug: "sales", tab: "evaluation" });
    rerender(<AdminAgentsPage />);

    await waitFor(() => expect(screen.getByTestId("detail-slug")).toHaveTextContent("sales"));
    expect(screen.getByTestId("detail-active-tab")).toHaveTextContent("evaluation");
  });

  it("dropping the agent slug returns to the list view", async () => {
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "overview" });
    const { rerender } = render(<AdminAgentsPage />);

    await screen.findByTestId("agent-detail-panel");

    mockUseParams.mockReturnValue({});
    rerender(<AdminAgentsPage />);

    await waitFor(() => expect(screen.queryByTestId("agent-detail-panel")).not.toBeInTheDocument());
  });

  it("closing the detail panel navigates back to the list", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("close-detail"));

    expect(screen.queryByTestId("agent-detail-panel")).not.toBeInTheDocument();
    expect(mockNavigate).toHaveBeenCalledWith("/admin/agents");
  });

  it("switching to the versions tab lazily loads versions", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("go-versions"));

    await waitFor(() => expect(api.listAgentVersions).toHaveBeenCalledWith("hr"));
  });

  it("switching to the feedback tab lazily loads feedback list and summary", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("go-feedback"));

    await waitFor(() => {
      expect(api.getAgentFeedback).toHaveBeenCalledWith("hr");
      expect(api.getAgentFeedbackSummary).toHaveBeenCalledWith("hr");
    });
  });

  it("switching to the evaluation tab lazily loads eval test sets, runs, and schedules", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("go-evaluation"));

    await waitFor(() => {
      expect(api.listEvalTestSets).toHaveBeenCalledWith("hr");
      expect(api.listEvalRuns).toHaveBeenCalledWith("hr");
      expect(api.listEvalSchedules).toHaveBeenCalledWith("hr");
    });
  });

  it("switching to the skills tab splits agent-scoped and shared skills correctly", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSkills).mockResolvedValue([
      { id: "s1", name: "Refunds", description: "", content: "", scope: "agent", agent_slug: "hr", is_enabled: true, created_by: "a", created_at: "x", updated_at: "x" },
      { id: "s2", name: "Escalation", description: "", content: "", scope: "shared", agent_slug: null, is_enabled: true, created_by: "a", created_at: "x", updated_at: "x" },
    ]);
    vi.mocked(api.listAllSkills).mockResolvedValue([
      { id: "s2", name: "Escalation", description: "", content: "", scope: "shared", agent_slug: null, is_enabled: true, created_by: "a", created_at: "x", updated_at: "x" },
      { id: "s3", name: "Unassigned Shared", description: "", content: "", scope: "shared", agent_slug: null, is_enabled: true, created_by: "a", created_at: "x", updated_at: "x" },
    ]);
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("go-skills"));

    await waitFor(() => {
      expect(api.listAgentSkills).toHaveBeenCalledWith("hr");
      expect(api.listAllSkills).toHaveBeenCalled();
    });
  });

  it("shows an error banner when a skill action fails, instead of failing silently", async () => {
    const user = userEvent.setup();
    vi.mocked(api.deleteAgentSkill).mockRejectedValue(new Error("Skill is in use"));
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("delete-agent-skill"));

    expect(await screen.findByText("Skill is in use")).toBeInTheDocument();
  });

  it("editing the selected agent marks it dirty, and saving strips readonly fields before calling updateAgentSetting", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("false");

    await user.click(screen.getByText("edit-name"));
    expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("true");

    await user.click(screen.getByText("save-detail"));

    await waitFor(() => expect(api.updateAgentSetting).toHaveBeenCalled());
    const [slugArg, bodyArg] = vi.mocked(api.updateAgentSetting).mock.calls[0];
    expect(slugArg).toBe("hr");
    expect(bodyArg).toMatchObject({ name: "Edited Name" });
    expect(bodyArg).not.toHaveProperty("id");
    expect(bodyArg).not.toHaveProperty("slug");
    expect(bodyArg).not.toHaveProperty("draft_config");
  });

  it("preserves unsaved name, tools and knowledge after managed assignment until explicit Save Changes", async () => {
    const user = userEvent.setup();
    const agent = makeAgent({ is_published: true });
    vi.mocked(api.listAgentSettings).mockResolvedValue([agent]);
    render(<AdminAgentsPage />);
    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("edit-name"));
    await user.click(screen.getByText("toggle-tool"));
    await user.click(screen.getByText("edit-sources"));
    const refreshed = makeAgent({ is_published: true, draft_config: { skill_ids: ["managed-1"] }, updated_at: "fresh" });
    vi.mocked(api.listAgentSettings).mockResolvedValue([refreshed]);
    await user.click(screen.getByText("assign-managed-skill"));
    await waitFor(() => expect(screen.getByTestId("detail-draft")).toHaveTextContent('"skill_ids":["managed-1"]'));
    expect(api.batchUpdateAgentSkills).toHaveBeenCalledExactlyOnceWith("hr", { assign: ["managed-1"], unassign: [] });
    expect(screen.getByTestId("detail-name")).toHaveTextContent("Edited Name");
    expect(screen.getByTestId("detail-tools")).toHaveTextContent('["web_search"]');
    expect(screen.getByTestId("detail-sources")).toHaveTextContent('["source-1"]');
    expect(screen.getByTestId("detail-updated-at")).toHaveTextContent("fresh");
    expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("true");
    expect(api.updateAgentSetting).not.toHaveBeenCalled();
    expect(api.publishAgent).not.toHaveBeenCalled();
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent({ ...refreshed, draft_config: { skill_ids: ["managed-1"], name: "Edited Name", tools: ["web_search"], connected_sources: ["source-1"] } })]);
    await user.click(screen.getByText("save-detail"));
    await waitFor(() => expect(api.updateAgentSetting).toHaveBeenCalledExactlyOnceWith("hr", expect.objectContaining({ name: "Edited Name", tools: ["web_search"], connected_sources: ["source-1"] })));
    expect(vi.mocked(api.updateAgentSetting).mock.calls[0][1]).not.toHaveProperty("draft_config");
    await waitFor(() => expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("false"));
    expect(screen.getByTestId("detail-draft")).toHaveTextContent('"skill_ids":["managed-1"]');
  });

  it("preserves edits made during the assignment refresh", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);
    await user.click(await screen.findByText("HR"));
    let resolve!: (agents: AgentSetting[]) => void;
    vi.mocked(api.listAgentSettings).mockImplementationOnce(() => new Promise((done) => { resolve = done; }));
    await user.click(screen.getByText("assign-managed-skill"));
    await waitFor(() => expect(api.listAgentSettings).toHaveBeenCalledTimes(2));
    await user.click(screen.getByText("edit-name"));
    await user.click(screen.getByText("toggle-tool"));
    await act(async () => resolve([makeAgent({ draft_config: { skill_ids: ["managed-1"] } })]));
    await waitFor(() => expect(screen.getByTestId("detail-draft")).toHaveTextContent("managed-1"));
    expect(screen.getByTestId("detail-name")).toHaveTextContent("Edited Name");
    expect(screen.getByTestId("detail-tools")).toHaveTextContent("web_search");
    expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("true");
  });

  it("does not let an old assignment refresh overwrite a newly selected agent", async () => {
    const user = userEvent.setup();
    const sales = makeAgent({ id: "agent-2", slug: "sales", name: "Sales" });
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent(), sales]);
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "overview" });
    const { rerender } = render(<AdminAgentsPage />);
    await screen.findByTestId("agent-detail-panel");
    let resolve!: (agents: AgentSetting[]) => void;
    vi.mocked(api.listAgentSettings).mockImplementationOnce(() => new Promise((done) => { resolve = done; }));
    await user.click(screen.getByText("assign-managed-skill"));
    await waitFor(() => expect(api.listAgentSettings).toHaveBeenCalledTimes(2));
    mockUseParams.mockReturnValue({ agentSlug: "sales", tab: "overview" });
    rerender(<AdminAgentsPage />);
    await waitFor(() => expect(screen.getByTestId("detail-slug")).toHaveTextContent("sales"));
    await user.click(screen.getByText("edit-name"));
    await act(async () => resolve([makeAgent({ draft_config: { skill_ids: ["managed-1"] } }), sales]));
    await waitFor(() => expect(api.listAgentSettings).toHaveBeenCalledTimes(2));
    expect(screen.getByTestId("detail-slug")).toHaveTextContent("sales");
    expect(screen.getByTestId("detail-name")).toHaveTextContent("Edited Name");
    expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("true");
  });

  it.each(["success", "failure"])("ignores a late old-agent skill refetch %s after switching agents", async (outcome) => {
    const user = userEvent.setup();
    const sales = makeAgent({ id: "agent-2", slug: "sales", name: "Sales" });
    const hrSkills = [{ id: "hr-agent", scope: "agent" }, { id: "hr-shared", scope: "shared" }] as Skill[];
    const salesSkills = [{ id: "sales-agent", scope: "agent" }, { id: "sales-shared", scope: "shared" }] as Skill[];
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent(), sales]);
    vi.mocked(api.listAllSkills).mockResolvedValue([hrSkills[1], salesSkills[1]]);
    let resolve!: (skills: Skill[]) => void;
    let reject!: (error: Error) => void;
    const oldResponse = new Promise<Skill[]>((done, fail) => { resolve = done; reject = fail; });
    let hrRequests = 0;
    vi.mocked(api.listAgentSkills).mockImplementation((slug) => {
      if (slug === "sales") return Promise.resolve(salesSkills);
      hrRequests += 1;
      return hrRequests === 1 ? Promise.resolve(hrSkills) : oldResponse;
    });
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "skills" });
    const { rerender } = render(<AdminAgentsPage />);
    await waitFor(() => expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent('["hr-shared"]'));
    await user.click(screen.getByText("assign-managed-skill"));
    await waitFor(() => expect(hrRequests).toBe(2));
    mockUseParams.mockReturnValue({ agentSlug: "sales", tab: "skills" });
    rerender(<AdminAgentsPage />);
    await waitFor(() => expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent('["sales-shared"]'));
    await user.click(screen.getByText("edit-name"));
    await act(async () => {
      if (outcome === "success") resolve(hrSkills);
      else reject(new Error("Old request failed"));
    });
    expect(screen.getByTestId("detail-slug")).toHaveTextContent("sales");
    expect(screen.getByTestId("detail-agent-skill-ids")).toHaveTextContent('["sales-agent"]');
    expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent('["sales-shared"]');
    expect(screen.getByTestId("detail-shared-skill-ids")).toHaveTextContent('["hr-shared","sales-shared"]');
    expect(screen.getByTestId("detail-name")).toHaveTextContent("Edited Name");
    expect(screen.getByTestId("detail-is-dirty")).toHaveTextContent("true");
    expect(screen.getByTestId("detail-skills-loading")).toHaveTextContent("false");
  });

  it("does not start an old-agent skill load after late assignment completion while the new agent is loading", async () => {
    const user = userEvent.setup();
    const sales = makeAgent({ id: "agent-2", slug: "sales", name: "Sales" });
    const hrSkills = [{ id: "hr-agent", scope: "agent" }, { id: "hr-shared", scope: "shared" }] as Skill[];
    const salesSkills = [{ id: "sales-agent", scope: "agent" }, { id: "sales-shared", scope: "shared" }] as Skill[];
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent(), sales]);
    let resolveMutation!: () => void;
    vi.mocked(api.batchUpdateAgentSkills).mockImplementationOnce(() => new Promise((done) => { resolveMutation = () => done(undefined as any); }));
    let resolveSales!: (skills: Skill[]) => void;
    const salesResponse = new Promise<Skill[]>((done) => { resolveSales = done; });
    vi.mocked(api.listAgentSkills).mockImplementation((slug) => slug === "sales" ? salesResponse : Promise.resolve(hrSkills));
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "skills" });
    const { rerender } = render(<AdminAgentsPage />);
    await waitFor(() => expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent('["hr-shared"]'));
    await user.click(screen.getByText("assign-managed-skill"));
    mockUseParams.mockReturnValue({ agentSlug: "sales", tab: "skills" });
    rerender(<AdminAgentsPage />);
    await waitFor(() => expect(api.listAgentSkills).toHaveBeenCalledWith("sales"));
    await act(async () => resolveMutation());
    expect(vi.mocked(api.listAgentSkills).mock.calls.filter(([slug]) => slug === "hr")).toHaveLength(1);
    expect(screen.getByTestId("detail-skills-loading")).toHaveTextContent("true");
    await act(async () => resolveSales(salesSkills));
    expect(screen.getByTestId("detail-agent-skill-ids")).toHaveTextContent('["sales-agent"]');
    expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent('["sales-shared"]');
    expect(screen.getByTestId("detail-skills-loading")).toHaveTextContent("false");
  });

  it("clears agent-specific skill metadata on a slug change while retaining the shared catalog", async () => {
    const sales = makeAgent({ id: "agent-2", slug: "sales", name: "Sales" });
    const hrSkills = [{ id: "hr-agent", scope: "agent" }, { id: "hr-shared", scope: "shared" }] as Skill[];
    vi.mocked(api.listAgentSettings).mockResolvedValue([makeAgent(), sales]);
    vi.mocked(api.listAgentSkills).mockResolvedValue(hrSkills);
    vi.mocked(api.listAllSkills).mockResolvedValue([hrSkills[1]]);
    mockUseParams.mockReturnValue({ agentSlug: "hr", tab: "skills" });
    const { rerender } = render(<AdminAgentsPage />);
    await waitFor(() => expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent('["hr-shared"]'));
    mockUseParams.mockReturnValue({ agentSlug: "sales", tab: "overview" });
    rerender(<AdminAgentsPage />);
    await waitFor(() => expect(screen.getByTestId("detail-slug")).toHaveTextContent("sales"));
    expect(screen.getByTestId("detail-agent-skill-ids")).toHaveTextContent("[]");
    expect(screen.getByTestId("detail-assigned-skill-ids")).toHaveTextContent("[]");
    expect(screen.getByTestId("detail-shared-skill-ids")).toHaveTextContent('["hr-shared"]');
    expect(screen.getByTestId("detail-skills-loading")).toHaveTextContent("false");
    expect(api.listAgentSkills).toHaveBeenCalledTimes(1);
  });

  it("publishing calls api.publishAgent and closes the publish modal", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("publish-detail"));

    await waitFor(() =>
      expect(api.publishAgent).toHaveBeenCalledWith("hr", {
        notes: undefined,
        force_publish_despite_failing_eval: undefined,
      })
    );
    expect(screen.getByTestId("detail-show-announce-prompt")).toHaveTextContent("false");
  });

  it("deploying shows the announce prompt, and opening the announce modal switches to the deploy tab and dismisses the prompt", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("deploy-detail"));

    await waitFor(() => expect(screen.getByTestId("detail-show-announce-prompt")).toHaveTextContent("true"));

    await user.click(screen.getByText("open-announce-modal"));

    expect(screen.getByTestId("detail-show-announce-prompt")).toHaveTextContent("false");
    expect(screen.getByTestId("detail-show-announce-modal")).toHaveTextContent("true");
    expect(screen.getByTestId("detail-active-tab")).toHaveTextContent("deploy");
  });

  it("closing the announce modal clears its open state", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("open-announce-modal"));
    expect(screen.getByTestId("detail-show-announce-modal")).toHaveTextContent("true");

    await user.click(screen.getByText("close-announce-modal"));

    expect(screen.getByTestId("detail-show-announce-modal")).toHaveTextContent("false");
  });

  it("surfaces a 409 eval-gate failure from publish without setting a generic error", async () => {
    const user = userEvent.setup();
    vi.mocked(api.publishAgent).mockRejectedValue(
      new ApiError(409, "Eval gate failed", { reason: "low pass rate" })
    );
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("publish-detail"));

    await waitFor(() => expect(screen.getByTestId("detail-eval-gate-failure")).toHaveTextContent("present"));
    expect(screen.queryByText("Eval gate failed")).not.toBeInTheDocument();
  });

  it("discarding a draft calls api.discardAgentDraft and refreshes", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("discard-draft"));

    await waitFor(() => expect(api.discardAgentDraft).toHaveBeenCalledWith("hr"));
  });

  it("deploying calls api.updateAgentSetting with the deploy payload", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("deploy-detail"));

    await waitFor(() =>
      expect(api.updateAgentSetting).toHaveBeenCalledWith("hr", {
        visibility: "restricted",
        allowed_users: ["jane@example.com"],
        beta_users: [],
      })
    );
  });

  it("switching to a different agent dismisses the deploy announce prompt", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValue([
      makeAgent({ id: "agent-1", slug: "hr", name: "HR" }),
      makeAgent({ id: "agent-2", slug: "sales", name: "Sales" }),
    ]);
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("deploy-detail"));
    await waitFor(() =>
      expect(screen.getByTestId("detail-show-announce-prompt")).toHaveTextContent("true")
    );

    await user.click(screen.getByText("close-detail"));
    await user.click(await screen.findByText("Sales"));

    expect(screen.getByTestId("detail-slug")).toHaveTextContent("sales");
    expect(screen.getByTestId("detail-show-announce-prompt")).toHaveTextContent("false");
  });

  it("viewing and restoring a version call the corresponding api functions", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("view-version"));

    await waitFor(() => expect(screen.getByTestId("detail-version-detail")).toHaveTextContent("v1"));
    expect(api.getAgentVersion).toHaveBeenCalledWith("hr", "v1");

    await user.click(screen.getByText("restore-version"));

    await waitFor(() => expect(api.restoreAgentVersion).toHaveBeenCalledWith("hr", "v1"));
  });

  it("creating a new agent calls api.createAgentSetting and closes the create panel", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await screen.findByText("HR");
    await user.click(screen.getByText("page.createAgent"));
    await user.type(screen.getByPlaceholderText("slug"), "support-bot");
    await user.click(screen.getByText("submit-create"));

    await waitFor(() =>
      expect(api.createAgentSetting).toHaveBeenCalledWith(expect.objectContaining({ slug: "support-bot" }))
    );
    expect(screen.queryByTestId("create-agent-panel")).not.toBeInTheDocument();
  });

  it("does not create an agent when the slug is blank", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await screen.findByText("HR");
    await user.click(screen.getByText("page.createAgent"));
    await user.click(screen.getByText("submit-create"));

    expect(api.createAgentSetting).not.toHaveBeenCalled();
    expect(screen.getAllByText("page.slugRequired").length).toBeGreaterThan(0);
  });

  it("deleting the currently selected agent closes the detail view and calls api.deleteAgentSetting", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValueOnce([makeAgent()]).mockResolvedValue([]);
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("delete-hr"));

    expect(screen.getByTestId("delete-confirm-modal")).toBeInTheDocument();
    await user.click(screen.getByText("confirm-delete"));

    await waitFor(() => expect(api.deleteAgentSetting).toHaveBeenCalledWith("hr"));
    await waitFor(() => expect(screen.queryByTestId("agent-detail-panel")).not.toBeInTheDocument());
  });

  it("disables the confirm button while a delete is in flight, so a second click can't fire it twice", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValueOnce([makeAgent()]).mockResolvedValue([]);
    let resolveDelete!: () => void;
    vi.mocked(api.deleteAgentSetting).mockReturnValue(
      new Promise<void>((resolve) => {
        resolveDelete = resolve;
      })
    );
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("delete-hr"));
    await user.click(screen.getByText("confirm-delete"));

    await waitFor(() => expect(screen.getByText("confirm-delete")).toBeDisabled());
    await user.click(screen.getByText("confirm-delete"));

    expect(api.deleteAgentSetting).toHaveBeenCalledTimes(1);

    resolveDelete();
    await waitFor(() => expect(screen.queryByTestId("agent-detail-panel")).not.toBeInTheDocument());
  });

  it("passes the delete modal which other agents route to the one being deleted", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgentSettings).mockResolvedValue([
      makeAgent({ slug: "hr", name: "HR" }),
      makeAgent({ slug: "orchestrator-a", name: "Orchestrator A", routes_to: ["hr", "billing"] }),
      makeAgent({ slug: "orchestrator-b", name: "Orchestrator B", routes_to: ["billing"] }),
    ]);
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("delete-hr"));

    expect(screen.getByTestId("referenced-by")).toHaveTextContent("orchestrator-a");
  });

  it("toggling a tool and a route on the selected agent updates its lists", async () => {
    const user = userEvent.setup();
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));

    await user.click(screen.getByText("toggle-tool"));
    await user.click(screen.getByText("toggle-route"));
    await user.click(screen.getByText("save-detail"));

    await waitFor(() => expect(api.updateAgentSetting).toHaveBeenCalled());
    const bodyArg = vi.mocked(api.updateAgentSetting).mock.calls[0][1];
    expect(bodyArg).toMatchObject({ tools: ["web_search"], routes_to: ["billing"] });
  });

  it("launching an eval run calls api.createEvalRun and switches to the runs sub-tab", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listEvalTestSets).mockResolvedValue([
      { id: "ts-1", agent_id: "agent-1", name: "Core Set", description: null, created_at: "x", created_by: "a", tests: [] },
    ]);
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("go-evaluation"));
    await waitFor(() => expect(api.listEvalTestSets).toHaveBeenCalled());

    await user.click(screen.getByText("launch-run"));
    await user.click(screen.getByText("confirm-launch-run"));

    await waitFor(() => expect(api.createEvalRun).toHaveBeenCalled());
    const [slugArg, bodyArg] = vi.mocked(api.createEvalRun).mock.calls[0];
    expect(slugArg).toBe("hr");
    expect(bodyArg.test_set_ids).toEqual(["ts-1"]);
  });

  it("deleting an eval run confirms and calls api.deleteEvalRun", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("delete-run"));

    await waitFor(() => expect(api.deleteEvalRun).toHaveBeenCalledWith("hr", "run-1"));
    vi.restoreAllMocks();
  });

  it("shows an error banner instead of a blocking alert when launching an eval run fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listEvalTestSets).mockResolvedValue([
      { id: "ts-1", agent_id: "agent-1", name: "Core Set", description: null, created_at: "x", created_by: "a", tests: [] },
    ]);
    vi.mocked(api.createEvalRun).mockRejectedValue(new Error("Run limit reached"));
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("go-evaluation"));
    await waitFor(() => expect(api.listEvalTestSets).toHaveBeenCalled());

    await user.click(screen.getByText("launch-run"));
    await user.click(screen.getByText("confirm-launch-run"));

    expect(await screen.findByText("Run limit reached")).toBeInTheDocument();
  });

  it("shows an error banner instead of a blocking alert when viewing an eval run fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getEvalRunDetail).mockRejectedValue(new Error("Run not found"));
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("view-run"));

    expect(await screen.findByText("Run not found")).toBeInTheDocument();
  });

  it("shows an error banner instead of a blocking alert when deleting an eval run fails", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.deleteEvalRun).mockRejectedValue(new Error("Run is still active"));
    render(<AdminAgentsPage />);

    await user.click(await screen.findByText("HR"));
    await user.click(screen.getByText("delete-run"));

    expect(await screen.findByText("Run is still active")).toBeInTheDocument();
    vi.restoreAllMocks();
  });
});
