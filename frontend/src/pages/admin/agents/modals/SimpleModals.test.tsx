import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { DeleteConfirmModal, DeployModal, PublishModal } from "./SimpleModals";
import type { AgentEvalRun, DbUser } from "@/lib/api";

function makeEvalRun(overrides: Partial<AgentEvalRun> = {}): AgentEvalRun {
  return {
    id: "run-1",
    agent_id: "hr",
    name: "Nightly",
    status: "completed",
    thresholds: { score: 0.8 },
    config_source: "published",
    started_at: "2026-01-01T00:00:00Z",
    completed_at: "2026-01-01T00:05:00Z",
    created_at: "2026-01-01T00:00:00Z",
    created_by: "admin@example.com",
    pass_count: 1,
    fail_count: 0,
    total_tests: 1,
    ...overrides,
  };
}

function makeUser(overrides: Partial<DbUser> = {}): DbUser {
  return {
    id: "user-1",
    email: "jane@example.com",
    first_name: "Jane",
    last_name: "Doe",
    occupation: null,
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("DeleteConfirmModal", () => {
  it("shows the agent slug in the confirmation text", () => {
    render(<DeleteConfirmModal slug="hr" onCancel={vi.fn()} onConfirm={vi.fn()} />);

    expect(screen.getByText("hr")).toBeInTheDocument();
  });

  it("clicking cancel calls onCancel and clicking delete calls onConfirm", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    render(<DeleteConfirmModal slug="hr" onCancel={onCancel} onConfirm={onConfirm} />);

    await user.click(screen.getByText("simpleModals.cancel"));
    expect(onCancel).toHaveBeenCalled();

    await user.click(screen.getByText("simpleModals.delete"));
    expect(onConfirm).toHaveBeenCalled();
  });

  it("shows no reference warning when nothing routes to this agent", () => {
    render(<DeleteConfirmModal slug="hr" onCancel={vi.fn()} onConfirm={vi.fn()} />);

    expect(screen.queryByText("simpleModals.deleteAgentReferencedBy")).not.toBeInTheDocument();
  });

  it("warns which agents route to this one when referencedBy is non-empty", () => {
    render(
      <DeleteConfirmModal
        slug="hr"
        referencedBy={["orchestrator-a", "orchestrator-b"]}
        onCancel={vi.fn()}
        onConfirm={vi.fn()}
      />
    );

    expect(screen.getByText("simpleModals.deleteAgentReferencedBy")).toBeInTheDocument();
  });

  it("disables the delete button and shows a spinner while deleting, so a double click can't fire twice", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(<DeleteConfirmModal slug="hr" deleting onCancel={vi.fn()} onConfirm={onConfirm} />);

    const deleteButton = screen.getByText("simpleModals.deleting").closest("button");
    expect(deleteButton).toBeDisabled();

    await user.click(deleteButton!);
    expect(onConfirm).not.toHaveBeenCalled();
  });

  it("the delete button is enabled and reads 'delete' when not deleting", () => {
    render(<DeleteConfirmModal slug="hr" deleting={false} onCancel={vi.fn()} onConfirm={vi.fn()} />);

    expect(screen.getByText("simpleModals.delete").closest("button")).not.toBeDisabled();
  });

  it("closes on Escape", () => {
    const onCancel = vi.fn();
    render(<DeleteConfirmModal slug="hr" onCancel={onCancel} onConfirm={vi.fn()} />);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});

describe("PublishModal", () => {
  function baseProps() {
    return {
      isPublished: false,
      publishNotes: "",
      setPublishNotes: vi.fn(),
      publishing: false,
      onCancel: vi.fn(),
      onPublish: vi.fn(),
      evalRuns: [] as AgentEvalRun[],
      hasDraft: true,
      evalGateFailure: null,
      onPublishAnyway: vi.fn(),
    };
  }

  it("shows 'publish agent' copy when not yet published", () => {
    render(<PublishModal {...baseProps()} isPublished={false} />);

    expect(screen.getByText("simpleModals.publishAgent")).toBeInTheDocument();
  });

  it("shows 'publish changes' copy when already published", () => {
    render(<PublishModal {...baseProps()} isPublished={true} />);

    expect(screen.getByText("simpleModals.publishChanges")).toBeInTheDocument();
  });

  it("shows the passed eval status for the latest matching completed run", () => {
    render(
      <PublishModal
        {...baseProps()}
        hasDraft={true}
        evalRuns={[makeEvalRun({ config_source: "draft", fail_count: 0, total_tests: 5 })]}
      />
    );

    expect(screen.getByText("simpleModals.evalStatusPassed")).toBeInTheDocument();
  });

  it("shows the failed eval status when the latest run has failures", () => {
    render(
      <PublishModal
        {...baseProps()}
        hasDraft={true}
        evalRuns={[makeEvalRun({ config_source: "draft", fail_count: 2, total_tests: 5 })]}
      />
    );

    expect(screen.getByText("simpleModals.evalStatusFailed")).toBeInTheDocument();
  });

  it("shows the eval-gate-blocked warning and a publish-anyway button when blocked", async () => {
    const user = userEvent.setup();
    const onPublishAnyway = vi.fn();
    render(
      <PublishModal
        {...baseProps()}
        evalGateFailure={{
          message: "Eval gate failed",
          run_id: "run-1",
          completed_at: "2026-01-01T00:00:00Z",
          failing_metrics: null,
        }}
        onPublishAnyway={onPublishAnyway}
      />
    );

    expect(screen.getByText("simpleModals.evalGateBlockedTitle")).toBeInTheDocument();
    await user.click(screen.getByText("simpleModals.publishAnyway"));

    expect(onPublishAnyway).toHaveBeenCalled();
  });

  it("typing notes calls setPublishNotes, and clicking publish calls onPublish", async () => {
    const user = userEvent.setup();
    const setPublishNotes = vi.fn();
    const onPublish = vi.fn();
    render(<PublishModal {...baseProps()} setPublishNotes={setPublishNotes} onPublish={onPublish} />);

    await user.type(screen.getByRole("textbox"), "R");
    expect(setPublishNotes).toHaveBeenCalled();

    await user.click(screen.getByText("simpleModals.publish"));
    expect(onPublish).toHaveBeenCalled();
  });

  it("closes on Escape", () => {
    const onCancel = vi.fn();
    render(<PublishModal {...baseProps()} onCancel={onCancel} />);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});

describe("DeployModal", () => {
  function baseProps() {
    return {
      initialVisibility: "all",
      initialAllowedUsers: [] as string[],
      initialBetaUsers: [] as string[],
      users: [makeUser()],
      deploying: false,
      onCancel: vi.fn(),
      onDeploy: vi.fn(),
    };
  }

  it("shows the allowed-users list only when visibility is restricted", async () => {
    const user = userEvent.setup();
    render(<DeployModal {...baseProps()} />);

    expect(screen.queryByText("deployTab.allowedUsers")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByRole("combobox"), "restricted");

    expect(screen.getByText("deployTab.allowedUsers")).toBeInTheDocument();
    expect(screen.getAllByText("Jane Doe").length).toBeGreaterThan(0);
  });

  it("clicking deploy submits the current visibility, allowed users, and beta users", async () => {
    const user = userEvent.setup();
    const onDeploy = vi.fn();
    render(<DeployModal {...baseProps()} onDeploy={onDeploy} />);

    await user.click(screen.getByText("deployModal.deploy"));

    expect(onDeploy).toHaveBeenCalledWith({ visibility: "all", allowed_users: [], beta_users: [] });
  });

  it("checking a beta tester adds them to the beta_users payload on deploy", async () => {
    const user = userEvent.setup();
    const onDeploy = vi.fn();
    render(<DeployModal {...baseProps()} onDeploy={onDeploy} />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("deployModal.deploy"));

    expect(onDeploy).toHaveBeenCalledWith(
      expect.objectContaining({ beta_users: ["jane@example.com"] })
    );
  });

  it("clicking cancel calls onCancel", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(<DeployModal {...baseProps()} onCancel={onCancel} />);

    await user.click(screen.getByText("simpleModals.cancel"));

    expect(onCancel).toHaveBeenCalled();
  });

  it("closes on Escape", () => {
    const onCancel = vi.fn();
    render(<DeployModal {...baseProps()} onCancel={onCancel} />);

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onCancel).toHaveBeenCalledTimes(1);
  });
});
