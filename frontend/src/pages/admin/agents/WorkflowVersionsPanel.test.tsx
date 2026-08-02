import { describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import WorkflowVersionsPanel from "./WorkflowVersionsPanel";
import type { AgentWorkflowVersion } from "@/lib/api";

function makeVersion(overrides: Partial<AgentWorkflowVersion> = {}): AgentWorkflowVersion {
  return {
    id: "v1",
    agent_workflow_id: "wf-1",
    version_number: 1,
    notes: "first publish",
    created_by: "admin@example.com",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("WorkflowVersionsPanel", () => {
  it("shows an empty state when there are no versions", () => {
    render(<WorkflowVersionsPanel versions={[]} restoring={false} onClose={() => {}} onRestore={() => {}} onView={vi.fn()} />);
    expect(screen.getByText("workflowVersionsPanel.noVersions")).toBeInTheDocument();
  });

  it("lists versions (newest first, as the backend already orders them) and calls onRestore with the version id", () => {
    const onRestore = vi.fn();
    render(
      <WorkflowVersionsPanel
        versions={[makeVersion({ id: "v2", version_number: 2, notes: "renamed" }), makeVersion()]}
        restoring={false}
        onClose={() => {}}
        onRestore={onRestore}
        onView={vi.fn()}
      />,
    );
    expect(screen.getByText("v2")).toBeInTheDocument();
    expect(screen.getByText("v1")).toBeInTheDocument();

    fireEvent.click(screen.getAllByText("workflowVersionsPanel.restore")[0]);
    expect(onRestore).toHaveBeenCalledWith("v2");
  });

  it("disables restore buttons while restoring", () => {
    render(
      <WorkflowVersionsPanel versions={[makeVersion()]} restoring={true} onClose={() => {}} onRestore={() => {}} onView={vi.fn()} />,
    );
    expect(screen.getByText("workflowVersionsPanel.restore").closest("button")).toBeDisabled();
  });

  it("expands a version's raw definition inline when View is clicked", async () => {
    const onView = vi.fn().mockResolvedValue({
      id: "v1", agent_workflow_id: "wf-1", version_number: 1, notes: null, created_by: null,
      created_at: "2026-01-01T00:00:00Z", definition: { name: "Onboarding", enabled: true },
    });
    render(
      <WorkflowVersionsPanel versions={[makeVersion()]} restoring={false} onClose={() => {}} onRestore={() => {}} onView={onView} />,
    );

    fireEvent.click(screen.getByText("workflowVersionsPanel.view"));
    expect(onView).toHaveBeenCalledWith("v1");
    expect(await screen.findByText(/"name": "Onboarding"/)).toBeInTheDocument();
  });
});
