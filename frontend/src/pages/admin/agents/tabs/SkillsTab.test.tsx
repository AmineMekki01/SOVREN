import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import SkillsTab from "./SkillsTab";
import type { Skill } from "@/lib/api";

function makeSkill(overrides: Partial<Skill> = {}): Skill {
  return {
    id: "skill-1",
    name: "Refund policy",
    description: "Explains the refund policy",
    content: "# refund-policy\n\n## Instructions\n1. State the policy.",
    scope: "agent",
    agent_slug: "hr",
    is_enabled: true,
    created_by: "admin@example.com",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function baseProps() {
  return {
    agentSlug: "hr",
    agentSkills: [] as Skill[],
    sharedSkills: [] as Skill[],
    assignedSkillIds: new Set<string>(),
    loading: false,
    onCreateSkill: vi.fn().mockResolvedValue(undefined),
    onUpdateSkill: vi.fn().mockResolvedValue(undefined),
    onDeleteSkill: vi.fn().mockResolvedValue(undefined),
    onToggleSkill: vi.fn().mockResolvedValue(undefined),
    onBatchAssign: vi.fn().mockResolvedValue(undefined),
  };
}

describe("SkillsTab", () => {
  beforeEach(() => {
    vi.spyOn(window, "confirm").mockReturnValue(true);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a loading spinner and no content while loading", () => {
    const { container } = render(<SkillsTab {...baseProps()} loading={true} />);

    expect(container.querySelector(".animate-spin")).toBeInTheDocument();
    expect(screen.queryByText("skillsTab.agentSkills")).not.toBeInTheDocument();
  });

  it("shows empty states for both agent and shared skills", () => {
    render(<SkillsTab {...baseProps()} />);

    expect(screen.getByText("skillsTab.noAgentSkills")).toBeInTheDocument();
    expect(screen.getByText("skillsTab.noSharedSkills")).toBeInTheDocument();
  });

  it("creating a skill fills the form and calls onCreateSkill with agent scope", async () => {
    const user = userEvent.setup();
    const onCreateSkill = vi.fn().mockResolvedValue(undefined);
    render(<SkillsTab {...baseProps()} onCreateSkill={onCreateSkill} />);

    await user.click(screen.getByText("skillsTab.createSkill"));
    await user.type(screen.getByPlaceholderText("skillsTab.namePlaceholder"), "Onboarding");
    await user.type(screen.getByPlaceholderText("skillsTab.descriptionPlaceholder"), "Helps new hires");
    await user.click(screen.getByText("skillsTab.saveSkill"));

    expect(onCreateSkill).toHaveBeenCalledWith({
      name: "Onboarding",
      description: "Helps new hires",
      content: "",
      scope: "agent",
      agent_slug: "hr",
    });
  });

  it("the save button is disabled until both name and description are filled", async () => {
    const user = userEvent.setup();
    render(<SkillsTab {...baseProps()} />);

    await user.click(screen.getByText("skillsTab.createSkill"));

    expect(screen.getByText("skillsTab.saveSkill").closest("button")).toBeDisabled();
  });

  it("clicking an agent skill opens the view popup with its description and content", async () => {
    const user = userEvent.setup();
    const skill = makeSkill();
    render(<SkillsTab {...baseProps()} agentSkills={[skill]} />);

    await user.click(screen.getByText("Refund policy"));

    expect(screen.getByText("skillsTab.description")).toBeInTheDocument();
    expect(screen.getByText(/# refund-policy/)).toBeInTheDocument();
  });

  it("toggling an agent skill's enabled dot calls onToggleSkill without opening the popup", async () => {
    const user = userEvent.setup();
    const onToggleSkill = vi.fn().mockResolvedValue(undefined);
    const skill = makeSkill();
    render(<SkillsTab {...baseProps()} agentSkills={[skill]} onToggleSkill={onToggleSkill} />);

    const card = screen.getByText("Refund policy").closest("div.group")!;
    await user.click(card.querySelector("button")!);

    expect(onToggleSkill).toHaveBeenCalledWith("skill-1");
    expect(screen.queryByText("skillsTab.description")).not.toBeInTheDocument();
  });

  it("deleting an agent skill from the popup confirms and calls onDeleteSkill", async () => {
    const user = userEvent.setup();
    const onDeleteSkill = vi.fn().mockResolvedValue(undefined);
    const skill = makeSkill();
    render(<SkillsTab {...baseProps()} agentSkills={[skill]} onDeleteSkill={onDeleteSkill} />);

    await user.click(screen.getByText("Refund policy"));
    await user.click(screen.getByText("skillsTab.delete"));

    expect(window.confirm).toHaveBeenCalled();
    expect(onDeleteSkill).toHaveBeenCalledWith("skill-1");
  });

  it("keeps the popup open when deleting an agent skill fails, instead of closing it as if it worked", async () => {
    const user = userEvent.setup();
    const onDeleteSkill = vi.fn().mockRejectedValue(new Error("network error"));
    const skill = makeSkill();
    render(<SkillsTab {...baseProps()} agentSkills={[skill]} onDeleteSkill={onDeleteSkill} />);

    await user.click(screen.getByText("Refund policy"));
    await user.click(screen.getByText("skillsTab.delete"));

    expect(onDeleteSkill).toHaveBeenCalledWith("skill-1");
    expect(await screen.findByText("skillsTab.description")).toBeInTheDocument();
  });

  it("checking a shared skill marks it pending and shows the save/discard bar", async () => {
    const user = userEvent.setup();
    const skill = makeSkill({ id: "shared-1", name: "Escalation steps", scope: "shared", agent_slug: null });
    render(<SkillsTab {...baseProps()} sharedSkills={[skill]} />);

    expect(screen.queryByText("skillsTab.saveChanges")).not.toBeInTheDocument();

    await user.click(screen.getByRole("checkbox"));

    expect(screen.getByText("skillsTab.pending")).toBeInTheDocument();
    expect(screen.getByText("skillsTab.saveChanges")).toBeInTheDocument();
  });

  it("saving pending changes calls onBatchAssign with the checked skill id", async () => {
    const user = userEvent.setup();
    const onBatchAssign = vi.fn().mockResolvedValue(undefined);
    const skill = makeSkill({ id: "shared-1", name: "Escalation steps", scope: "shared", agent_slug: null });
    render(<SkillsTab {...baseProps()} sharedSkills={[skill]} onBatchAssign={onBatchAssign} />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("skillsTab.saveChanges"));

    expect(onBatchAssign).toHaveBeenCalledWith(["shared-1"], []);
  });

  it("discarding pending changes clears the save/discard bar without calling onBatchAssign", async () => {
    const user = userEvent.setup();
    const onBatchAssign = vi.fn();
    const skill = makeSkill({ id: "shared-1", name: "Escalation steps", scope: "shared", agent_slug: null });
    render(<SkillsTab {...baseProps()} sharedSkills={[skill]} onBatchAssign={onBatchAssign} />);

    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("skillsTab.discard"));

    expect(screen.queryByText("skillsTab.saveChanges")).not.toBeInTheDocument();
    expect(onBatchAssign).not.toHaveBeenCalled();
  });
});
