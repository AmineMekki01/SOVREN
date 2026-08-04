import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AgentWorkflowEditor from "./AgentWorkflowEditor";
import type { AgentSetting, AgentWorkflow } from "@/lib/api";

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
      getAgentWorkflow: vi.fn(),
      saveAgentWorkflowDraft: vi.fn(),
      publishAgentWorkflow: vi.fn(),
      discardAgentWorkflowDraft: vi.fn(),
      listAgentWorkflowVersions: vi.fn(),
      getAgentWorkflowVersion: vi.fn(),
      restoreAgentWorkflowVersion: vi.fn(),
      testRunAgentWorkflow: vi.fn(),
      deleteAgentWorkflow: vi.fn(),
    },
  };
});

vi.mock("@/pages/admin/agents/WorkflowDiagramEditor", () => ({
  default: ({ workflow, onChange, onTestRun }: { workflow: AgentWorkflow; onChange: (w: AgentWorkflow) => void; onTestRun: (input: Record<string, string>) => Promise<unknown> }) => (
    <div data-testid="workflow-diagram-editor">
      <button onClick={() => onChange({ ...workflow, name: "Changed By Diagram" })}>mock-change</button>
      <button onClick={() => onTestRun({ query: "hi" })}>mock-test-run</button>
    </div>
  ),
}));

import { api, ApiError } from "@/lib/api";

function makeWorkflow(overrides: Partial<AgentWorkflow> = {}): AgentWorkflow {
  return {
    id: "wf-1",
    owner_agent_slug: "hr",
    slug: "offboarding",
    name: "Onboarding Flow",
    description: "Guides new hires",
    trigger_description: "Use this when a new hire needs onboarding.",
    enabled: false,
    draft_definition: null,
    is_published: true,
    published_at: "2026-01-01T00:00:00Z",
    published_version_id: "v1",
    last_run_at: null,
    last_run_skipped_steps: null,
    definition: {
      input_schema: [{ name: "query", description: "" }],
      nodes: [
        {
          id: "step_1",
          agent_slug: "hr",
          label: "Step 1",
          instructions: "Answer the question",
          inputs: [{ name: "query", source: "input.query", description: "" }],
          outputs: [{ name: "result", description: "" }],
          prompt_template: null,
          output_var: "result",
          position: { x: 120, y: 120 },
        },
      ],
      edges: [],
      output: "{{step_1.output}}",
    },
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

const agents: AgentSetting[] = [];

describe("AgentWorkflowEditor", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getAgentWorkflow).mockRejectedValue(new ApiError(404, "Workflow not found"));
  });

  it("shows a loading spinner while fetching, then goes straight into the empty draft form for a workflow that doesn't exist yet", async () => {
    const { container } = render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
    expect(await screen.findByDisplayValue("workflowEditor.newWorkflow")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("a non-404 failure shows the error state instead of the empty draft form", async () => {
    vi.mocked(api.getAgentWorkflow).mockRejectedValue(new Error("network down"));
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    expect(await screen.findByText("network down")).toBeInTheDocument();
    expect(screen.queryByTestId("workflow-diagram-editor")).not.toBeInTheDocument();
  });

  it("displays an existing workflow's name, description, and active status", async () => {
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow({ enabled: true }));
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    expect(await screen.findByText("Onboarding Flow")).toBeInTheDocument();
    expect(screen.getByText("Guides new hires")).toBeInTheDocument();
    expect(screen.getByText("workflowEditor.active")).toBeInTheDocument();
  });

  it("shows a draft-pending badge when there are unpublished changes", async () => {
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(
      makeWorkflow({ draft_definition: { name: "Renamed" } }),
    );
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    expect(await screen.findByText("workflowEditor.draftPending")).toBeInTheDocument();
  });

  it("shows 'never published' for a workflow that only has a draft", async () => {
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(
      makeWorkflow({ is_published: false, definition: null, name: null, draft_definition: { name: "Draft" } }),
    );
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await screen.findByText("workflowEditor.newWorkflow");
    expect(screen.getByText("workflowEditor.neverPublished")).toBeInTheDocument();
  });

  it("clicking the workflow row opens the editor pre-filled with its data", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow());
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await user.click(await screen.findByText("Onboarding Flow"));

    expect(screen.getByDisplayValue("Onboarding Flow")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Guides new hires")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("shows the Workflow tab by default and reveals Overview fields only when that tab is active, without unmounting either", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow());
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await user.click(await screen.findByText("Onboarding Flow"));

    // Workflow tab active by default: canvas visible, Overview fields present but hidden.
    expect(screen.getByTestId("workflow-diagram-editor")).toBeVisible();
    expect(screen.getByDisplayValue("Guides new hires")).not.toBeVisible();

    await user.click(screen.getByText("workflowEditor.overviewTabLabel"));

    // Overview tab active: fields visible, canvas hidden (but still mounted).
    expect(screen.getByDisplayValue("Guides new hires")).toBeVisible();
    expect(screen.getByTestId("workflow-diagram-editor")).not.toBeVisible();

    await user.click(screen.getByText("workflowEditor.workflowTabLabel"));
    expect(screen.getByTestId("workflow-diagram-editor")).toBeVisible();
  });

  it("deleting a workflow calls api.deleteAgentWorkflow and returns to the empty state", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow());
    vi.mocked(api.deleteAgentWorkflow).mockResolvedValue(undefined);
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await screen.findByText("Onboarding Flow");
    await user.click(screen.getByTitle("workflowEditor.deleteWorkflowTooltip"));

    expect(api.deleteAgentWorkflow).toHaveBeenCalledWith("hr", "offboarding");
    await screen.findByText("workflowEditor.noWorkflowYet");
  });

  it("toggling enabled in the editor flips the local enabled state", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow({ enabled: false }));
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await user.click(await screen.findByText("Onboarding Flow"));
    expect(screen.getByText("workflowEditor.disabled")).toBeInTheDocument();

    await user.click(screen.getByTitle("workflowEditor.toggleEnabledTooltip"));

    expect(screen.getByText("workflowEditor.enabled")).toBeInTheDocument();
  });

  it("editing the name and description fields updates the controlled inputs", async () => {
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    const nameInput = screen.getByPlaceholderText("workflowEditor.workflowNamePlaceholder");
    fireEvent.change(nameInput, { target: { value: "Support Triage" } });
    const descInput = screen.getByPlaceholderText("workflowEditor.descriptionPlaceholder");
    fireEvent.change(descInput, { target: { value: "Routes support tickets" } });

    expect(screen.getByDisplayValue("Support Triage")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Routes support tickets")).toBeInTheDocument();
  });

  it("saving a draft includes trigger_description", async () => {
    vi.mocked(api.saveAgentWorkflowDraft).mockResolvedValue(makeWorkflow());
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    fireEvent.change(screen.getByLabelText("workflowEditor.triggerDescriptionField"), {
      target: { value: "Use this when the user asks to offboard someone." },
    });
    await userEvent.click(screen.getByText("workflowEditor.saveDraft"));

    expect(api.saveAgentWorkflowDraft).toHaveBeenCalledWith(
      "hr", "offboarding",
      expect.objectContaining({ trigger_description: "Use this when the user asks to offboard someone." }),
    );
  });

  it("adding and editing an input_schema entry's name and description", async () => {
    const user = userEvent.setup();
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    const nameInputs = screen.getAllByPlaceholderText("workflowEditor.inputSchemaNamePlaceholder");
    fireEvent.change(nameInputs[0], { target: { value: "employee_id" } });
    const descInputs = screen.getAllByPlaceholderText("workflowEditor.inputSchemaDescriptionPlaceholder");
    fireEvent.change(descInputs[0], { target: { value: "the employee's numeric id" } });

    await user.click(screen.getByText("workflowEditor.saveDraft"));

    expect(api.saveAgentWorkflowDraft).toHaveBeenCalledWith(
      "hr", "offboarding",
      expect.objectContaining({
        definition: expect.objectContaining({
          input_schema: [{ name: "employee_id", description: "the employee's numeric id" }],
        }),
      }),
    );
  });

  it("clicking Save Draft calls api.saveAgentWorkflowDraft with the edited data and stays open", async () => {
    const user = userEvent.setup();
    vi.mocked(api.saveAgentWorkflowDraft).mockResolvedValue(
      makeWorkflow({ is_published: false, definition: null, name: null, draft_definition: { name: "Support Triage" } }),
    );
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    fireEvent.change(screen.getByPlaceholderText("workflowEditor.workflowNamePlaceholder"), {
      target: { value: "Support Triage" },
    });
    await user.click(screen.getByText("workflowEditor.saveDraft"));

    expect(api.saveAgentWorkflowDraft).toHaveBeenCalledWith(
      "hr", "offboarding",
      expect.objectContaining({ name: "Support Triage" }),
    );
    // Save Draft keeps the editor open, unlike the old single Save & Close button.
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("shows an error and keeps the editor open when saving a draft fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.saveAgentWorkflowDraft).mockRejectedValue(new Error("Save failed"));
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    await user.click(screen.getByText("workflowEditor.saveDraft"));

    expect(await screen.findByText("Save failed")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("clicking back closes the editor without saving", async () => {
    const user = userEvent.setup();
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    await user.click(screen.getByText("workflowEditor.backToAgent"));

    expect(screen.queryByTestId("workflow-diagram-editor")).not.toBeInTheDocument();
    expect(api.saveAgentWorkflowDraft).not.toHaveBeenCalled();
  });

  it("includes changes made through the diagram editor's onChange when saving a draft", async () => {
    const user = userEvent.setup();
    vi.mocked(api.saveAgentWorkflowDraft).mockResolvedValue(
      makeWorkflow({ is_published: false, definition: null, name: null, draft_definition: { name: "Changed By Diagram" } }),
    );
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    await user.click(screen.getByText("mock-change"));
    await user.click(screen.getByText("workflowEditor.saveDraft"));

    expect(api.saveAgentWorkflowDraft).toHaveBeenCalledWith(
      "hr", "offboarding",
      expect.objectContaining({ name: "Changed By Diagram" }),
    );
  });

  it("publishing saves the draft first, then opens the publish modal and calls api.publishAgentWorkflow", async () => {
    const user = userEvent.setup();
    vi.mocked(api.saveAgentWorkflowDraft).mockResolvedValue(
      makeWorkflow({ is_published: false, definition: null, name: null, draft_definition: { name: "workflowEditor.newWorkflow" } }),
    );
    vi.mocked(api.publishAgentWorkflow).mockResolvedValue(makeWorkflow({ is_published: true }));
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    await user.click(screen.getByText("workflowEditor.publish"));

    expect(api.saveAgentWorkflowDraft).toHaveBeenCalled();
    await screen.findByText("workflowEditor.publishModalTitle");

    // Two elements now read "workflowEditor.publish": the header button (still
    // mounted behind the modal) and the modal's own confirm button, which is
    // the second one in DOM order.
    const publishButtons = screen.getAllByText("workflowEditor.publish");
    await user.click(publishButtons[publishButtons.length - 1]);

    expect(api.publishAgentWorkflow).toHaveBeenCalledWith("hr", "offboarding", expect.objectContaining({ notes: null }));
    await screen.findByText("Onboarding Flow");
    expect(screen.queryByTestId("workflow-diagram-editor")).not.toBeInTheDocument();
  });

  it("discarding a draft calls api.discardAgentWorkflowDraft and closes the editor", async () => {
    const user = userEvent.setup();
    const published = makeWorkflow();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(
      makeWorkflow({
        draft_definition: {
          name: "Renamed",
          description: published.description,
          trigger_description: published.trigger_description,
          enabled: published.enabled,
          definition: published.definition,
        },
      }),
    );
    vi.mocked(api.discardAgentWorkflowDraft).mockResolvedValue(makeWorkflow({ draft_definition: null }));
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await user.click(await screen.findByText("Onboarding Flow"));
    await user.click(screen.getByText("workflowEditor.discardDraft"));

    expect(api.discardAgentWorkflowDraft).toHaveBeenCalledWith("hr", "offboarding");
    expect(screen.queryByTestId("workflow-diagram-editor")).not.toBeInTheDocument();
  });

  it("shows the last-run strip with skipped steps when the workflow has run", async () => {
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(
      makeWorkflow({
        last_run_at: "2026-01-02T10:00:00Z",
        last_run_skipped_steps: [{ node_id: "step_2", label: "Step 2", reason: "condition not met" }],
      }),
    );
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);

    await screen.findByText("Onboarding Flow");
    expect(screen.getByText("workflowEditor.lastRunLabel:", { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/Step 2: condition not met/)).toBeInTheDocument();
  });

  it("wires onTestRun through to api.testRunAgentWorkflow with the current editor definition", async () => {
    const user = userEvent.setup();
    vi.mocked(api.testRunAgentWorkflow).mockResolvedValue({ output: "final answer", steps: [] });
    render(<AgentWorkflowEditor agentSlug="hr" workflowSlug="offboarding" agents={agents} />);
    await screen.findByTestId("workflow-diagram-editor");

    await user.click(screen.getByText("mock-test-run"));

    expect(api.testRunAgentWorkflow).toHaveBeenCalledWith(
      "hr", "offboarding",
      expect.objectContaining({ definition: expect.any(Object), input: { query: "hi" } }),
    );
  });
});
