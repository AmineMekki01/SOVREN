import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AgentWorkflowEditor from "./AgentWorkflowEditor";
import type { AgentSetting, AgentWorkflow } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getAgentWorkflow: vi.fn(),
    upsertAgentWorkflow: vi.fn(),
    deleteAgentWorkflow: vi.fn(),
  },
}));

vi.mock("@/pages/admin/agents/WorkflowDiagramEditor", () => ({
  default: ({ workflow, onChange }: { workflow: AgentWorkflow; onChange: (w: AgentWorkflow) => void }) => (
    <div data-testid="workflow-diagram-editor">
      <button onClick={() => onChange({ ...workflow, name: "Changed By Diagram" })}>mock-change</button>
    </div>
  ),
}));

import { api } from "@/lib/api";

function makeWorkflow(overrides: Partial<AgentWorkflow> = {}): AgentWorkflow {
  return {
    id: "wf-1",
    owner_agent_slug: "hr",
    name: "Onboarding Flow",
    description: "Guides new hires",
    enabled: false,
    definition: {
      input_schema: ["query"],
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
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(null);
  });

  it("shows a loading spinner while fetching, then the empty state once loaded", async () => {
    const { container } = render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
    await screen.findByText("workflowEditor.noWorkflowYet");
  });

  it("displays an existing workflow's name, description, and active status", async () => {
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow({ enabled: true }));
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    expect(await screen.findByText("Onboarding Flow")).toBeInTheDocument();
    expect(screen.getByText("Guides new hires")).toBeInTheDocument();
    expect(screen.getByText("workflowEditor.active")).toBeInTheDocument();
  });

  it("clicking the workflow row opens the editor pre-filled with its data", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow());
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("Onboarding Flow"));

    expect(screen.getByDisplayValue("Onboarding Flow")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Guides new hires")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("clicking 'build a workflow' opens the editor with a fresh empty workflow", async () => {
    const user = userEvent.setup();
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("workflowEditor.buildAWorkflow"));

    expect(screen.getByDisplayValue("workflowEditor.newWorkflow")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("deleting a workflow calls api.deleteAgentWorkflow and returns to the empty state", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow());
    vi.mocked(api.deleteAgentWorkflow).mockResolvedValue(undefined);
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await screen.findByText("Onboarding Flow");
    await user.click(screen.getByTitle("workflowEditor.deleteWorkflowTooltip"));

    expect(api.deleteAgentWorkflow).toHaveBeenCalledWith("hr");
    await screen.findByText("workflowEditor.noWorkflowYet");
  });

  it("toggling enabled in the editor flips the local enabled state", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentWorkflow).mockResolvedValue(makeWorkflow({ enabled: false }));
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("Onboarding Flow"));
    expect(screen.getByText("workflowEditor.disabled")).toBeInTheDocument();

    await user.click(screen.getByTitle("workflowEditor.toggleEnabledTooltip"));

    expect(screen.getByText("workflowEditor.enabled")).toBeInTheDocument();
  });

  it("editing the name and description fields updates the controlled inputs", async () => {
    const user = userEvent.setup();
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("workflowEditor.buildAWorkflow"));

    const nameInput = screen.getByPlaceholderText("workflowEditor.workflowNamePlaceholder");
    fireEvent.change(nameInput, { target: { value: "Support Triage" } });
    const descInput = screen.getByPlaceholderText("workflowEditor.descriptionPlaceholder");
    fireEvent.change(descInput, { target: { value: "Routes support tickets" } });

    expect(screen.getByDisplayValue("Support Triage")).toBeInTheDocument();
    expect(screen.getByDisplayValue("Routes support tickets")).toBeInTheDocument();
  });

  it("clicking save calls api.upsertAgentWorkflow with the edited data and closes the editor", async () => {
    const user = userEvent.setup();
    vi.mocked(api.upsertAgentWorkflow).mockResolvedValue(makeWorkflow({ name: "Support Triage" }));
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("workflowEditor.buildAWorkflow"));
    fireEvent.change(screen.getByPlaceholderText("workflowEditor.workflowNamePlaceholder"), {
      target: { value: "Support Triage" },
    });
    await user.click(screen.getByText("workflowEditor.saveAndClose"));

    expect(api.upsertAgentWorkflow).toHaveBeenCalledWith(
      "hr",
      expect.objectContaining({ name: "Support Triage" })
    );
    await screen.findByText("Support Triage");
    expect(screen.queryByTestId("workflow-diagram-editor")).not.toBeInTheDocument();
  });

  it("shows an error and keeps the editor open when save fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.upsertAgentWorkflow).mockRejectedValue(new Error("Save failed"));
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("workflowEditor.buildAWorkflow"));
    await user.click(screen.getByText("workflowEditor.saveAndClose"));

    expect(await screen.findByText("Save failed")).toBeInTheDocument();
    expect(screen.getByTestId("workflow-diagram-editor")).toBeInTheDocument();
  });

  it("clicking back closes the editor without saving", async () => {
    const user = userEvent.setup();
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("workflowEditor.buildAWorkflow"));
    await user.click(screen.getByText("workflowEditor.backToAgent"));

    expect(screen.queryByTestId("workflow-diagram-editor")).not.toBeInTheDocument();
    expect(api.upsertAgentWorkflow).not.toHaveBeenCalled();
  });

  it("includes changes made through the diagram editor's onChange when saving", async () => {
    const user = userEvent.setup();
    vi.mocked(api.upsertAgentWorkflow).mockResolvedValue(makeWorkflow({ name: "Changed By Diagram" }));
    render(<AgentWorkflowEditor agentSlug="hr" agents={agents} />);

    await user.click(await screen.findByText("workflowEditor.buildAWorkflow"));
    await user.click(screen.getByText("mock-change"));
    await user.click(screen.getByText("workflowEditor.saveAndClose"));

    expect(api.upsertAgentWorkflow).toHaveBeenCalledWith(
      "hr",
      expect.objectContaining({ name: "Changed By Diagram" })
    );
  });
});
