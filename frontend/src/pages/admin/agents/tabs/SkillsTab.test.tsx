import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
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
    expect(screen.getByText("skillsTab.noManagedAttached")).toBeInTheDocument();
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

  it("shows only assigned managed skills, including disabled and unavailable entries, with a read-only view", async () => {
    const user = userEvent.setup();
    const assigned = makeSkill({ scope: "shared", is_enabled: false });
    render(<SkillsTab {...baseProps()} sharedSkills={[assigned, makeSkill({ id: "other", name: "Other", scope: "shared" })]} assignedSkillIds={new Set([assigned.id, "missing"])} />);
    expect(screen.getByText("skillsTab.sharedLibrarySkills · 2")).toBeInTheDocument();
    expect(screen.getByText("missing")).toBeInTheDocument();
    expect(screen.getByText("attachmentPicker.unavailable")).toBeInTheDocument();
    expect(screen.getByText("skillsTab.disabled")).toBeInTheDocument();
    expect(screen.queryByText("Other")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "skillsTab.addManagedSkills" })).toBeEnabled();
    expect(screen.getByRole("link", { name: "skillsTab.manageLibrary" })).toHaveAttribute("href", "/admin/skills");
    await user.click(screen.getByText(assigned.name));
    expect(screen.getByRole("dialog")).toHaveTextContent(assigned.description);
    expect(screen.queryByText("skillsTab.edit")).not.toBeInTheDocument();
    expect(screen.queryByText("skillsTab.delete")).not.toBeInTheDocument();
  });

  it("keeps Add visible for an empty catalog and disables Add selected", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    render(<SkillsTab {...props} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    expect(screen.getByText("skillsTab.noSharedSkills")).toBeInTheDocument();
    expect(screen.getByText("attachmentPicker.addSelected").closest("button")).toBeDisabled();
    expect(props.onBatchAssign).not.toHaveBeenCalled();
  });

  it("selects across metadata filters, reviews the target and instructions, and calls no callbacks before confirmation", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    const first = makeSkill({ scope: "shared" });
    const second = makeSkill({ id: "second", name: "Onboarding", description: "New hires", scope: "shared" });
    render(<SkillsTab {...props} agentName="Human Resources" isPublished sharedSkills={[first, second]} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    const search = screen.getByRole("textbox", { name: "skillsTab.searchPlaceholder" });
    expect(search).toHaveFocus();
    await user.type(search, "refund");
    await user.click(screen.getByRole("checkbox", { name: first.name }));
    await user.clear(search);
    await user.type(search, "new hires");
    await user.click(screen.getByRole("checkbox", { name: second.name }));
    await user.clear(search);
    await user.type(search, "no match");
    expect(screen.getByText("skillsTab.noMatches")).toBeInTheDocument();
    await user.click(screen.getByText("attachmentPicker.addSelected"));
    const dialog = screen.getByRole("dialog", { name: "skillsTab.reviewTitle" });
    expect(dialog).toHaveTextContent("Human Resources");
    expect(dialog).toHaveTextContent("hr");
    expect(dialog).toHaveTextContent(first.description);
    expect(dialog).toHaveTextContent(second.description);
    expect(dialog).toHaveTextContent("skillsTab.proceduralInstructionsNote");
    expect(dialog).toHaveTextContent("skillsTab.publishedSaveNote");
    expect(dialog).not.toHaveTextContent("attachmentPicker.editorSavePublishNote");
    await user.click(within(dialog).getAllByText("skillsTab.content")[0]);
    expect(dialog.querySelector("pre")).toHaveTextContent("# refund-policy");
    for (const callback of [props.onBatchAssign, props.onCreateSkill, props.onUpdateSkill, props.onDeleteSkill, props.onToggleSkill]) expect(callback).not.toHaveBeenCalled();
    await user.click(screen.getByText("attachmentPicker.back"));
    expect(screen.getByRole("textbox")).toHaveValue("no match");
    await user.clear(screen.getByRole("textbox"));
    expect(screen.getByRole("checkbox", { name: first.name })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: second.name })).toBeChecked();
    await user.click(screen.getByText("attachmentPicker.addSelected"));
    await user.click(screen.getByText("attachmentPicker.confirmAdd"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(props.onBatchAssign).toHaveBeenCalledExactlyOnceWith([first.id, second.id], []);
  });

  it.each([
    [false, "cancel"], [false, "close"], [false, "escape"], [false, "overlay"],
    [true, "cancel"], [true, "close"], [true, "escape"], [true, "overlay"],
  ] as const)("discards pending selection when review=%s closes by %s", async (review, method) => {
    const user = userEvent.setup();
    const props = baseProps();
    render(<SkillsTab {...props} sharedSkills={[makeSkill({ scope: "shared" })]} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    await user.type(screen.getByRole("textbox"), "refund");
    await user.click(screen.getByRole("checkbox"));
    if (review) await user.click(screen.getByText("attachmentPicker.addSelected"));
    if (method === "cancel") await user.click(screen.getByText("attachmentPicker.cancel"));
    if (method === "close") await user.click(screen.getByRole("button", { name: "skillsTab.closePicker" }));
    if (method === "escape") await user.keyboard("{Escape}");
    if (method === "overlay") await user.click(screen.getByRole("dialog").parentElement!);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(screen.getByRole("checkbox")).not.toBeChecked();
    expect(screen.getByText("attachmentPicker.addSelected").closest("button")).toBeDisabled();
    expect(props.onBatchAssign).not.toHaveBeenCalled();
  });

  it("shows already assigned checked and disabled skills nonselectable, and excludes agent-scoped entries", async () => {
    const user = userEvent.setup();
    render(<SkillsTab {...baseProps()} sharedSkills={[
      makeSkill({ scope: "shared" }),
      makeSkill({ id: "disabled", name: "Disabled", scope: "shared", is_enabled: false }),
      makeSkill({ id: "private", name: "Private" }),
    ]} assignedSkillIds={new Set(["skill-1"])} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    const assigned = screen.getByRole("checkbox", { name: "Refund policy" });
    expect(assigned).toBeChecked();
    expect(assigned).toBeDisabled();
    expect(screen.getByText("attachmentPicker.alreadyAdded")).toBeInTheDocument();
    const disabled = screen.getByRole("checkbox", { name: "Disabled" });
    expect(disabled).toBeDisabled();
    expect(disabled).not.toBeChecked();
    await user.click(disabled);
    expect(disabled).not.toBeChecked();
    expect(screen.queryByRole("checkbox", { name: "Private" })).not.toBeInTheDocument();
  });

  it.each(["deleted", "disabled", "scope", "assigned"])("rejects stale %s selections without an empty request", async (change) => {
    const user = userEvent.setup();
    const props = baseProps();
    const skill = makeSkill({ scope: "shared" });
    const { rerender } = render(<SkillsTab {...props} sharedSkills={[skill]} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("attachmentPicker.addSelected"));
    rerender(<SkillsTab {...props} sharedSkills={change === "deleted" ? [] : [{ ...skill, is_enabled: change !== "disabled", scope: change === "scope" ? "agent" : "shared" }]} assignedSkillIds={new Set(change === "assigned" ? [skill.id] : [])} />);
    expect(screen.getByText("attachmentPicker.selectionChanged")).toBeInTheDocument();
    expect(within(screen.getByRole("dialog")).queryByText(skill.name)).not.toBeInTheDocument();
    const confirm = screen.getByText("attachmentPicker.confirmAdd").closest("button")!;
    expect(confirm).toBeDisabled();
    await user.click(confirm);
    expect(props.onBatchAssign).not.toHaveBeenCalled();
  });

  it("revalidates a partial external assignment and deduplicates ids at final confirmation", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    const first = makeSkill({ scope: "shared" });
    const second = makeSkill({ id: "second", name: "Second", scope: "shared" });
    const { rerender } = render(<SkillsTab {...props} sharedSkills={[first, second]} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    await user.click(screen.getByRole("checkbox", { name: first.name }));
    await user.click(screen.getByRole("checkbox", { name: second.name }));
    await user.click(screen.getByRole("checkbox", { name: second.name }));
    await user.click(screen.getByRole("checkbox", { name: second.name }));
    await user.click(screen.getByText("attachmentPicker.addSelected"));
    rerender(<SkillsTab {...props} sharedSkills={[first, second]} assignedSkillIds={new Set([first.id])} />);
    await user.click(screen.getByText("attachmentPicker.confirmAdd"));
    expect(props.onBatchAssign).toHaveBeenCalledExactlyOnceWith([second.id], []);
  });

  it("awaits success, blocks duplicate confirmation and dismissal while loading, and keeps an immutable target", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    let resolve!: () => void;
    props.onBatchAssign.mockImplementation(() => new Promise<void>((done) => { resolve = done; }));
    const skill = makeSkill({ scope: "shared" });
    const { rerender } = render(<SkillsTab {...props} agentName="HR original" sharedSkills={[skill]} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("attachmentPicker.addSelected"));
    expect(screen.getByText("skillsTab.unpublishedSaveNote")).toBeInTheDocument();
    await user.dblClick(screen.getByText("attachmentPicker.confirmAdd"));
    rerender(<SkillsTab {...props} agentName="HR changed" isPublished loading sharedSkills={[skill]} />);
    expect(screen.getByRole("dialog")).toHaveTextContent("HR original");
    expect(screen.getByRole("status")).toHaveTextContent("skillsTab.saving");
    for (const key of ["attachmentPicker.back", "attachmentPicker.cancel", "attachmentPicker.confirmAdd"]) {
      const button = screen.getByText(key).closest("button")!;
      expect(button).toBeDisabled();
      await user.click(button);
    }
    expect(screen.getByRole("button", { name: "skillsTab.closePicker" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "skillsTab.closePicker" }));
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("dialog").parentElement!);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(props.onBatchAssign).toHaveBeenCalledExactlyOnceWith([skill.id], []);
    await act(async () => resolve());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("keeps review and pending selections on failure and supports explicit retry", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    props.onBatchAssign.mockRejectedValueOnce(new Error("network"));
    render(<SkillsTab {...props} sharedSkills={[makeSkill({ scope: "shared" })]} />);
    await user.click(screen.getByText("skillsTab.addManagedSkills"));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByText("attachmentPicker.addSelected"));
    await user.click(screen.getByText("attachmentPicker.confirmAdd"));
    expect(await screen.findByRole("alert")).toHaveTextContent("skillsTab.saveFailed");
    expect(screen.getByRole("dialog")).toHaveTextContent("Refund policy");
    expect(screen.getByText("attachmentPicker.confirmAdd").closest("button")).toBeEnabled();
    await user.click(screen.getByText("attachmentPicker.confirmAdd"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(props.onBatchAssign).toHaveBeenCalledTimes(2);
    expect(props.onBatchAssign).toHaveBeenLastCalledWith(["skill-1"], []);
  });

  it("unassigns without deleting the library definition and respects confirmation cancellation", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    render(<SkillsTab {...props} sharedSkills={[makeSkill({ scope: "shared" })]} assignedSkillIds={new Set(["skill-1", "missing"])} />);
    vi.mocked(window.confirm).mockReturnValueOnce(false);
    await user.click(screen.getByRole("button", { name: "skillsTab.removeManaged Refund policy" }));
    expect(window.confirm).toHaveBeenCalledWith("skillsTab.removeManagedConfirmation");
    expect(props.onBatchAssign).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "skillsTab.removeManaged Refund policy" }));
    expect(props.onBatchAssign).toHaveBeenCalledWith([], ["skill-1"]);
    await user.click(screen.getByRole("button", { name: "skillsTab.removeManaged missing" }));
    expect(props.onBatchAssign).toHaveBeenLastCalledWith([], ["missing"]);
    expect(props.onDeleteSkill).not.toHaveBeenCalled();
  });

  it("shows unassignment busy state and failure without an unhandled rejection", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    let reject!: (error: Error) => void;
    props.onBatchAssign.mockImplementation(() => new Promise<void>((_, fail) => { reject = fail; }));
    render(<SkillsTab {...props} sharedSkills={[makeSkill({ scope: "shared" })]} assignedSkillIds={new Set(["skill-1"])} />);
    await user.click(screen.getByRole("button", { name: "skillsTab.removeManaged Refund policy" }));
    expect(screen.getByRole("status")).toHaveTextContent("skillsTab.saving");
    expect(screen.getByRole("button", { name: "skillsTab.removeManaged Refund policy" })).toBeDisabled();
    await act(async () => reject(new Error("network")));
    expect(screen.getByRole("alert")).toHaveTextContent("skillsTab.saveFailed");
    expect(screen.getByText("Refund policy")).toBeInTheDocument();
    expect(props.onDeleteSkill).not.toHaveBeenCalled();
  });
});
