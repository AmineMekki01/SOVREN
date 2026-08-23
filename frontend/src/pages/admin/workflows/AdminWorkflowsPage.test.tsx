import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AdminWorkflowsPage from "./AdminWorkflowsPage";
import type { AgentWorkflowSummary } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listWorkflowCatalog: vi.fn(),
    deleteAgentWorkflow: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeWorkflow(overrides: Partial<AgentWorkflowSummary> = {}): AgentWorkflowSummary {
  return {
    id: "wf-1",
    owner_agent_slug: null as unknown as string,
    slug: "offboarding",
    name: "Employee Offboarding",
    enabled: true,
    assigned_agent_slugs: [],
    is_published: true,
    last_run_at: null,
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <AdminWorkflowsPage />
    </MemoryRouter>
  );
}

describe("AdminWorkflowsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("deletes an unattached workflow directly", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listWorkflowCatalog).mockResolvedValue([makeWorkflow()]);
    vi.mocked(api.deleteAgentWorkflow).mockResolvedValue(undefined);
    renderPage();

    await user.click(await screen.findByTitle("workflows.delete"));
    expect(screen.queryByText("workflows.deleteAttachedWarning", { exact: false })).not.toBeInTheDocument();

    await user.click(screen.getByText("workflows.delete"));

    expect(api.deleteAgentWorkflow).toHaveBeenCalledWith("__workspace__", "offboarding");
  });

  it("warns and requires a force delete when a workflow is attached to agents", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listWorkflowCatalog).mockResolvedValue([makeWorkflow({ assigned_agent_slugs: ["hr", "finance"] })]);
    vi.mocked(api.deleteAgentWorkflow).mockResolvedValue(undefined);
    renderPage();

    await user.click(await screen.findByTitle("workflows.delete"));

    expect(screen.getByText("workflows.deleteAttachedWarning")).toBeInTheDocument();
    expect(screen.queryByText("workflows.delete", { selector: "button" })).not.toBeInTheDocument();

    await user.click(screen.getByText("workflows.forceDelete"));

    expect(api.deleteAgentWorkflow).toHaveBeenCalledWith("__workspace__", "offboarding");
  });

  it("shows an error and keeps the modal open when deletion fails", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listWorkflowCatalog).mockResolvedValue([makeWorkflow()]);
    vi.mocked(api.deleteAgentWorkflow).mockRejectedValue(new Error("Delete failed"));
    renderPage();

    await user.click(await screen.findByTitle("workflows.delete"));
    await user.click(screen.getByText("workflows.delete", { selector: "button" }));

    expect(await screen.findByText("Delete failed")).toBeInTheDocument();
  });
});
