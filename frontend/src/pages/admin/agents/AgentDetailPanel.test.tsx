import { describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ComponentProps } from "react";
import AgentDetailPanel from "./AgentDetailPanel";
import type { AgentSetting } from "@/lib/api";

vi.mock("@/pages/admin/agents/AgentIcon", () => ({ default: () => <div data-testid="agent-icon" /> }));
vi.mock("./tabs/OverviewTab", () => ({ default: () => <div data-testid="overview-tab" /> }));
vi.mock("./tabs/ToolsTab", () => ({ default: () => {
  const [pending, setPending] = useState(false);
  return <button data-testid="tools-tab" onClick={() => setPending(true)}>{pending ? "pending" : "empty"}</button>;
} }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string, options?: { count?: number }) => key === "detailPanel.metaTools" ? `${options?.count} ${key}` : key }),
}));
vi.mock("./tabs/SkillsTab", () => ({ default: (props: { agentName?: string; agentSlug: string; isPublished?: boolean }) => {
  const [pending, setPending] = useState(false);
  return <button data-testid="skills-tab" data-agent-name={props.agentName} data-agent-slug={props.agentSlug} data-published={String(props.isPublished)} onClick={() => setPending(true)}>{pending ? "pending" : "empty"}</button>;
} }));
vi.mock("./tabs/KnowledgeTab", () => ({ default: () => {
  const [pending, setPending] = useState(false);
  return <button data-testid="knowledge-tab" onClick={() => setPending(true)}>{pending ? "pending" : "empty"}</button>;
} }));
vi.mock("./tabs/DeployTab", () => ({ default: () => <div data-testid="deploy-tab" /> }));
vi.mock("./tabs/RoutingTab", () => ({ default: () => <div data-testid="routing-tab" /> }));
vi.mock("./tabs/PromptsTab", () => ({ default: () => <div data-testid="prompts-tab" /> }));
vi.mock("./tabs/WorkflowTab", () => ({ default: () => <div data-testid="workflow-tab" /> }));
vi.mock("./tabs/VersionsTab", () => ({ default: () => <div data-testid="versions-tab" /> }));
vi.mock("./tabs/FeedbackTab", () => ({ default: () => <div data-testid="feedback-tab" /> }));
vi.mock("./tabs/EvalTab", () => ({ default: () => <div data-testid="evaluation-tab" /> }));
vi.mock("./modals/VersionDiffModal", () => ({ default: () => <div data-testid="version-diff-modal" /> }));
vi.mock("./modals/FeedbackDetailModal", () => ({ default: () => <div data-testid="feedback-detail-modal" /> }));
vi.mock("./modals/SimpleModals", () => ({
  DeployModal: () => <div data-testid="deploy-modal" />,
  PublishModal: () => <div data-testid="publish-modal" />,
}));
vi.mock("./modals/EvalModals", () => ({
  LaunchRunModal: () => <div data-testid="launch-run-modal" />,
  RunDetailModal: () => <div data-testid="run-detail-modal" />,
  ContextModal: () => <div data-testid="context-modal" />,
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

function baseProps(overrides: Partial<ComponentProps<typeof AgentDetailPanel>> = {}) {
  return {
    selected: makeAgent(),
    agents: [],
    sources: [],
    users: [],
    models: [],
    uploadSettings: null,
    activeTab: "overview" as const,
    setActiveTab: vi.fn(),
    setSelected: vi.fn(),
    onClose: vi.fn(),
    saving: false,
    isDirty: false,
    onSave: vi.fn(),

    toggleTool: vi.fn(),
    toggleRoute: vi.fn(),

    versions: [],
    restoring: false,
    onViewVersion: vi.fn(),
    onRestoreVersion: vi.fn(),
    versionDetail: null,
    onCloseVersionDetail: vi.fn(),

    feedbackSummary: null,
    feedbackList: [],
    feedbackLoading: false,
    selectedFeedback: null,
    onSelectFeedback: vi.fn(),
    onCloseFeedback: vi.fn(),

    showPublishModal: false,
    publishNotes: "",
    setPublishNotes: vi.fn(),
    publishing: false,
    onPublish: vi.fn(),
    onOpenPublishModal: vi.fn(),
    onDiscardDraft: vi.fn(),
    onClosePublishModal: vi.fn(),
    evalGateFailure: null,
    onPublishAnyway: vi.fn(),

    showDeployModal: false,
    deploying: false,
    onOpenDeployModal: vi.fn(),
    onCloseDeployModal: vi.fn(),
    onDeploy: vi.fn(),

    showAnnounceModal: false,
    onOpenAnnounceModal: vi.fn(),
    onCloseAnnounceModal: vi.fn(),
    showAnnouncePrompt: false,
    onDismissAnnouncePrompt: vi.fn(),

    onTestDraft: vi.fn(),

    evalTestSets: [],
    evalRuns: [],
    evalLoading: false,
    evalSubTab: "tests" as const,
    setEvalSubTab: vi.fn(),
    evalSchedules: [],
    onSchedulesChanged: vi.fn(),
    onTestDataChanged: vi.fn(),

    showLaunchRunModal: false,
    launchRunForm: { name: "", thresholds: {}, selectedTestSetIds: new Set<string>() },
    setLaunchRunForm: vi.fn(),
    onLaunchRun: vi.fn(),
    onConfirmLaunchRun: vi.fn(),
    onCloseLaunchRunModal: vi.fn(),

    selectedEvalRun: null,
    onViewRun: vi.fn(),
    onCloseRunDetail: vi.fn(),
    onDeleteRun: vi.fn(),

    selectedContext: null,
    onSelectContext: vi.fn(),
    onCloseContext: vi.fn(),

    agentSkills: [],
    sharedSkills: [],
    assignedSkillIds: new Set<string>(),
    skillsLoading: false,
    onCreateAgentSkill: vi.fn(),
    onUpdateAgentSkill: vi.fn(),
    onDeleteAgentSkill: vi.fn(),
    onToggleAgentSkill: vi.fn(),
    onBatchAssignSkills: vi.fn(),
    ...overrides,
  };
}

describe("AgentDetailPanel", () => {
  it("keeps the selected tab and in-progress tab state when switching to the mobile section picker", async () => {
    window.innerWidth = 1280;
    try {
      const user = userEvent.setup();
      const setActiveTab = vi.fn();
      render(<AgentDetailPanel {...baseProps({ activeTab: "tools", setActiveTab })} />);
      await user.click(screen.getByTestId("tools-tab"));
      expect(screen.getByTestId("tools-tab")).toHaveTextContent("pending");
      act(() => { window.innerWidth = 320; fireEvent(window, new Event("resize")); });
      const picker = screen.getByRole("combobox", { name: "detailPanel.section" });
      expect(picker).toHaveValue("tools");
      expect(screen.getByTestId("tools-tab")).toHaveTextContent("pending");
      await user.selectOptions(picker, "knowledge");
      expect(setActiveTab).toHaveBeenCalledWith("knowledge");
      act(() => { window.innerWidth = 1280; fireEvent(window, new Event("resize")); });
      expect(screen.getByTestId("tools-tab")).toHaveTextContent("pending");
    } finally { window.innerWidth = 1024; }
  });
  it("clicking the back button calls onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(<AgentDetailPanel {...baseProps({ onClose })} />);

    await user.click(screen.getByRole("button", { name: "detailPanel.backToList" }));

    expect(onClose).toHaveBeenCalled();
  });

  it("shows a draft badge and only the publish button for an unpublished agent", () => {
    render(<AgentDetailPanel {...baseProps({ selected: makeAgent({ is_published: false }) })} />);

    expect(screen.getByText("detailPanel.draft")).toBeInTheDocument();
    expect(screen.getByText("detailPanel.publish")).toBeInTheDocument();
    expect(screen.queryByText("detailPanel.testDraft")).not.toBeInTheDocument();
    expect(screen.queryByText("detailPanel.discard")).not.toBeInTheDocument();
  });

  it("shows a published badge for a published agent with no draft changes", () => {
    render(
      <AgentDetailPanel
        {...baseProps({ selected: makeAgent({ is_published: true, draft_config: null }) })}
      />
    );

    expect(screen.getByText("detailPanel.published")).toBeInTheDocument();
    expect(screen.queryByText("detailPanel.testDraft")).not.toBeInTheDocument();
  });

  it("shows a modified badge and test-draft/discard/publish buttons for a published agent with draft changes", async () => {
    const user = userEvent.setup();
    const onTestDraft = vi.fn();
    const onDiscardDraft = vi.fn();
    const onOpenPublishModal = vi.fn();
    render(
      <AgentDetailPanel
        {...baseProps({
          selected: makeAgent({ is_published: true, draft_config: { name: "New Name" } }),
          onTestDraft,
          onDiscardDraft,
          onOpenPublishModal,
        })}
      />
    );

    expect(screen.getByText("detailPanel.modified")).toBeInTheDocument();

    await user.click(screen.getByText("detailPanel.testDraft"));
    await user.click(screen.getByText("detailPanel.discard"));
    await user.click(screen.getByText("detailPanel.publish"));

    expect(onTestDraft).toHaveBeenCalled();
    expect(onDiscardDraft).toHaveBeenCalled();
    expect(onOpenPublishModal).toHaveBeenCalled();
  });

  it("clicking the deploy button calls onOpenDeployModal", async () => {
    const user = userEvent.setup();
    const onOpenDeployModal = vi.fn();
    render(<AgentDetailPanel {...baseProps({ onOpenDeployModal })} />);

    await user.click(screen.getByText("deployModal.title"));

    expect(onOpenDeployModal).toHaveBeenCalled();
  });

  it("disables the save button when there are no unsaved changes, and enables it when dirty", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn();
    const { rerender } = render(<AgentDetailPanel {...baseProps({ isDirty: false, onSave })} />);

    expect(screen.getByText("detailPanel.saveChanges").closest("button")).toBeDisabled();

    rerender(<AgentDetailPanel {...baseProps({ isDirty: true, onSave })} />);
    await user.click(screen.getByText("detailPanel.saveChanges"));

    expect(onSave).toHaveBeenCalled();
  });

  it("disables the save button while saving", () => {
    render(<AgentDetailPanel {...baseProps({ saving: true, isDirty: true })} />);

    expect(screen.getByText("detailPanel.saving").closest("button")).toBeDisabled();
  });

  it("renders all tabs in the sidebar for a standard agent and clicking one calls setActiveTab", async () => {
    const user = userEvent.setup();
    const setActiveTab = vi.fn();
    render(<AgentDetailPanel {...baseProps({ setActiveTab })} />);

    expect(screen.getByText("tabs.overview")).toBeInTheDocument();
    expect(screen.getByText("tabs.tools")).toBeInTheDocument();
    expect(screen.getByText("tabs.routing")).toBeInTheDocument();
    expect(screen.getByText("tabs.evaluation")).toBeInTheDocument();

    await user.click(screen.getByText("tabs.tools"));

    expect(setActiveTab).toHaveBeenCalledWith("tools");
  });

  it("filters the sidebar to a reduced tab set for a deep-research agent", () => {
    render(
      <AgentDetailPanel {...baseProps({ selected: makeAgent({ agent_type: "deep_research" }) })} />
    );

    expect(screen.getByText("tabs.overview")).toBeInTheDocument();
    expect(screen.getByText("tabs.knowledge")).toBeInTheDocument();
    expect(screen.getByText("tabs.deploy")).toBeInTheDocument();
    expect(screen.getByText("tabs.versions")).toBeInTheDocument();
    expect(screen.getByText("tabs.feedback")).toBeInTheDocument();
    expect(screen.queryByText("tabs.tools")).not.toBeInTheDocument();
    expect(screen.queryByText("tabs.routing")).not.toBeInTheDocument();
    expect(screen.queryByText("tabs.evaluation")).not.toBeInTheDocument();
  });

  it("renders the tab component matching activeTab", () => {
    const { rerender } = render(<AgentDetailPanel {...baseProps({ activeTab: "overview" })} />);
    expect(screen.getByTestId("overview-tab")).toBeInTheDocument();
    expect(screen.queryByTestId("evaluation-tab")).not.toBeInTheDocument();

    rerender(<AgentDetailPanel {...baseProps({ activeTab: "evaluation" })} />);
    expect(screen.getByTestId("evaluation-tab")).toBeInTheDocument();
    expect(screen.queryByTestId("overview-tab")).not.toBeInTheDocument();
  });

  it("shows the selected tool count instead of a static catalog total", () => {
    const selected = makeAgent({ tools: ["one", "two", "three", "four", "five", "six"] });
    render(<AgentDetailPanel {...baseProps({ selected })} />);
    expect(screen.getByRole("button", { name: /tabs.tools/ })).toHaveTextContent("6 detailPanel.metaTools");
    expect(screen.queryByText("detailPanel.metaOfTotal")).not.toBeInTheDocument();
  });

  it.each(["knowledge", "tools", "skills"] as const)("resets local %s tab state only when the agent changes", async (activeTab) => {
    const user = userEvent.setup();
    const props = baseProps({ activeTab });
    const { rerender } = render(<AgentDetailPanel {...props} />);
    const testId = `${activeTab}-tab`;
    expect(screen.getByTestId(testId)).toHaveTextContent("empty");
    await user.click(screen.getByTestId(testId));
    expect(screen.getByTestId(testId)).toHaveTextContent("pending");
    rerender(<AgentDetailPanel {...props} selected={makeAgent({ name: "HR edited" })} />);
    expect(screen.getByTestId(testId)).toHaveTextContent("pending");
    rerender(<AgentDetailPanel {...props} selected={makeAgent({ slug: "finance", name: "Finance" })} />);
    expect(screen.getByTestId(testId)).toHaveTextContent("empty");
  });

  it("counts agent and assigned managed skills together and passes the review target", () => {
    render(<AgentDetailPanel {...baseProps({ activeTab: "skills", selected: makeAgent({ name: "Human Resources", is_published: true }), agentSkills: [{ id: "agent-skill" } as any], assignedSkillIds: new Set(["shared-1", "missing"]) })} />);
    expect(screen.getByRole("button", { name: /tabs.skills/ })).toHaveTextContent("3");
    expect(screen.getByTestId("skills-tab")).toHaveAttribute("data-agent-name", "Human Resources");
    expect(screen.getByTestId("skills-tab")).toHaveAttribute("data-agent-slug", "hr");
    expect(screen.getByTestId("skills-tab")).toHaveAttribute("data-published", "true");
  });

  it("shows an assigned-only managed skills badge rather than empty", () => {
    render(<AgentDetailPanel {...baseProps({ assignedSkillIds: new Set(["shared-1"]) })} />);
    const badge = screen.getByRole("button", { name: /tabs.skills/ });
    expect(badge).toHaveTextContent("1");
    expect(badge).not.toHaveTextContent("detailPanel.metaEmpty");
  });

  it("renders no modal when every modal-trigger prop is falsy", () => {
    render(<AgentDetailPanel {...baseProps()} />);

    expect(screen.queryByTestId("deploy-modal")).not.toBeInTheDocument();
    expect(screen.queryByTestId("publish-modal")).not.toBeInTheDocument();
    expect(screen.queryByTestId("version-diff-modal")).not.toBeInTheDocument();
    expect(screen.queryByTestId("feedback-detail-modal")).not.toBeInTheDocument();
    expect(screen.queryByTestId("launch-run-modal")).not.toBeInTheDocument();
    expect(screen.queryByTestId("run-detail-modal")).not.toBeInTheDocument();
    expect(screen.queryByTestId("context-modal")).not.toBeInTheDocument();
  });

  it("renders the deploy and publish modals when their show flags are true", () => {
    render(<AgentDetailPanel {...baseProps({ showDeployModal: true, showPublishModal: true })} />);

    expect(screen.getByTestId("deploy-modal")).toBeInTheDocument();
    expect(screen.getByTestId("publish-modal")).toBeInTheDocument();
  });

  it("renders the version diff and feedback detail modals when their data props are set", () => {
    render(
      <AgentDetailPanel
        {...baseProps({
          versionDetail: {
            id: "v1",
            agent_settings_id: "agent-1",
            version_number: 1,
            notes: null,
            created_by: "admin@example.com",
            created_at: "2026-01-01T00:00:00Z",
            config: {},
          },
          selectedFeedback: {
            id: "fb-1",
            message_id: "m1",
            conversation_id: "c1",
            user_id: "u1",
            agent_id: "agent-1",
            thumbs_up: true,
            comment: null,
            screenshot_attachment_id: null,
            conversation_snapshot: null,
            tool_calls_log: null,
            retrieved_sources: null,
            conversation_actions: null,
            created_at: "2026-01-01T00:00:00Z",
          },
        })}
      />
    );

    expect(screen.getByTestId("version-diff-modal")).toBeInTheDocument();
    expect(screen.getByTestId("feedback-detail-modal")).toBeInTheDocument();
  });

  it("renders the launch-run, run-detail, and context modals when their trigger props are set", () => {
    render(
      <AgentDetailPanel
        {...baseProps({
          showLaunchRunModal: true,
          selectedEvalRun: {
            id: "run-1",
            agent_id: "agent-1",
            name: "Nightly Run",
            status: "completed",
            thresholds: {},
            config_source: "published",
            started_at: null,
            completed_at: null,
            created_at: "2026-01-01T00:00:00Z",
            created_by: "admin@example.com",
            pass_count: 0,
            fail_count: 0,
            total_tests: 0,
            results: [],
          },
          selectedContext: "some retrieved context",
        })}
      />
    );

    expect(screen.getByTestId("launch-run-modal")).toBeInTheDocument();
    expect(screen.getByTestId("run-detail-modal")).toBeInTheDocument();
    expect(screen.getByTestId("context-modal")).toBeInTheDocument();
  });

  it("shows the post-publish announce banner only when showAnnouncePrompt is true, and wires its buttons", async () => {
    const user = userEvent.setup();
    const onOpenAnnounceModal = vi.fn();
    const onDismissAnnouncePrompt = vi.fn();
    const { rerender } = render(<AgentDetailPanel {...baseProps()} />);
    expect(screen.queryByText("detailPanel.announcePromptAction")).not.toBeInTheDocument();

    rerender(
      <AgentDetailPanel
        {...baseProps({ showAnnouncePrompt: true, onOpenAnnounceModal, onDismissAnnouncePrompt })}
      />
    );
    expect(screen.getByText("detailPanel.announcePromptAction")).toBeInTheDocument();

    await user.click(screen.getByText("detailPanel.announcePromptAction"));
    expect(onOpenAnnounceModal).toHaveBeenCalled();

    await user.click(screen.getByText("detailPanel.announcePromptSkip"));
    expect(onDismissAnnouncePrompt).toHaveBeenCalled();
  });

  it("shows the compliance-breach banner when the published model is frontier-only", () => {
    render(
      <AgentDetailPanel
        {...baseProps({ selected: makeAgent({ sovereignty_status: "frontier_only" }) })}
      />
    );

    expect(screen.getByText("sovereignty.frontierOnlyTitle")).toBeInTheDocument();
    expect(screen.queryByText("sovereignty.sovereignOnlyTitle")).not.toBeInTheDocument();
  });

  it("shows the upgrade-available banner when the published model is sovereign-only", () => {
    render(
      <AgentDetailPanel
        {...baseProps({ selected: makeAgent({ sovereignty_status: "sovereign_only" }) })}
      />
    );

    expect(screen.getByText("sovereignty.sovereignOnlyTitle")).toBeInTheDocument();
    expect(screen.queryByText("sovereignty.frontierOnlyTitle")).not.toBeInTheDocument();
  });

  it("shows no sovereignty banner when the agent's model is compliant", () => {
    render(
      <AgentDetailPanel
        {...baseProps({ selected: makeAgent({ sovereignty_status: null }) })}
      />
    );

    expect(screen.queryByText("sovereignty.frontierOnlyTitle")).not.toBeInTheDocument();
    expect(screen.queryByText("sovereignty.sovereignOnlyTitle")).not.toBeInTheDocument();
  });
});
