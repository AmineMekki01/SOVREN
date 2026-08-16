import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("@/lib/api", () => ({
  api: { listAgentWorkflows: vi.fn() },
}));

import AgentWorkflowsListPage from "./AgentWorkflowsListPage";
import { api } from "@/lib/api";

describe("AgentWorkflowsListPage", () => {
  it("renders a row per workflow and calls onSelect when clicked", async () => {
    (api.listAgentWorkflows as ReturnType<typeof vi.fn>).mockResolvedValue([
      { id: "1", slug: "offboarding", name: "Employee Offboarding", enabled: true, is_published: true, last_run_at: null, updated_at: "2026-01-01T00:00:00Z" },
    ]);
    const onSelect = vi.fn();
    render(<AgentWorkflowsListPage agentSlug="hr_specialist-1" onSelect={onSelect} onCreateNew={vi.fn()} />);

    const row = await screen.findByText("Employee Offboarding");
    await userEvent.click(row);

    expect(onSelect).toHaveBeenCalledWith("offboarding");
  });

  it("shows an empty state, and creating a workflow collects a slug before calling onCreateNew", async () => {
    (api.listAgentWorkflows as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    const onCreateNew = vi.fn();
    render(<AgentWorkflowsListPage agentSlug="hr_specialist-1" onSelect={vi.fn()} onCreateNew={onCreateNew} />);

    await screen.findByText("workflowsList.empty");
    await userEvent.click(screen.getByText("workflowsList.newWorkflow"));
    await userEvent.type(screen.getByPlaceholderText("workflowsList.newWorkflowSlugPlaceholder"), "onboarding");
    await userEvent.click(screen.getByText("workflowsList.create"));

    expect(onCreateNew).toHaveBeenCalledWith("onboarding");
  });

  it("disables Create until the slug matches the required pattern", async () => {
    (api.listAgentWorkflows as ReturnType<typeof vi.fn>).mockResolvedValue([]);
    render(<AgentWorkflowsListPage agentSlug="hr_specialist-1" onSelect={vi.fn()} onCreateNew={vi.fn()} />);

    await screen.findByText("workflowsList.empty");
    await userEvent.click(screen.getByText("workflowsList.newWorkflow"));
    await userEvent.type(screen.getByPlaceholderText("workflowsList.newWorkflowSlugPlaceholder"), "Not Valid!");

    expect(screen.getByText("workflowsList.create").closest("button")).toBeDisabled();
  });

  it("shows a distinct error state (not the empty state) when the fetch fails, and Retry recovers", async () => {
    (api.listAgentWorkflows as ReturnType<typeof vi.fn>)
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValueOnce([
        { id: "1", slug: "offboarding", name: "Employee Offboarding", enabled: true, is_published: true, last_run_at: null, updated_at: "2026-01-01T00:00:00Z" },
      ]);
    render(<AgentWorkflowsListPage agentSlug="hr_specialist-1" onSelect={vi.fn()} onCreateNew={vi.fn()} />);

    await screen.findByText("workflowsList.loadFailed");
    expect(screen.queryByText("workflowsList.empty")).not.toBeInTheDocument();

    await userEvent.click(screen.getByText("workflowsList.retry"));

    await screen.findByText("Employee Offboarding");
    expect(screen.queryByText("workflowsList.loadFailed")).not.toBeInTheDocument();
  });
});
