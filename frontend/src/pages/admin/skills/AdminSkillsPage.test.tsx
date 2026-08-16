import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AdminSkills from "./AdminSkillsPage";
import type { Skill } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listAllSkills: vi.fn(),
    createSkill: vi.fn(),
    updateSkill: vi.fn(),
    deleteSkill: vi.fn(),
  },
}));

import { api } from "@/lib/api";

function makeSkill(overrides: Partial<Skill> = {}): Skill {
  return {
    id: "skill-1",
    name: "Refund policy",
    description: "Explains the refund policy",
    content: "# refund-policy",
    scope: "shared",
    agent_slug: null,
    is_enabled: true,
    created_by: "admin@example.com",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("AdminSkillsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.listAllSkills).mockResolvedValue([]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads and renders only shared-scope skills", async () => {
    vi.mocked(api.listAllSkills).mockResolvedValue([
      makeSkill({ scope: "shared" }),
      makeSkill({ id: "skill-2", name: "Agent-only skill", scope: "agent", agent_slug: "hr" }),
    ]);
    render(<AdminSkills />);

    expect(await screen.findByText("Refund policy")).toBeInTheDocument();
    expect(screen.queryByText("Agent-only skill")).not.toBeInTheDocument();
  });

  it("shows the empty state when there are no shared skills", async () => {
    render(<AdminSkills />);

    expect(await screen.findByText("skills.noSkillsYet")).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.listAllSkills).mockRejectedValue(new Error("boom"));
    render(<AdminSkills />);

    expect(await screen.findByText("skills.loadFailed")).toBeInTheDocument();
  });

  it("clicking a skill card opens the view popup with its content", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAllSkills).mockResolvedValue([makeSkill()]);
    render(<AdminSkills />);

    await user.click(await screen.findByText("Refund policy"));

    expect(screen.getByText("skills.descriptionLabel")).toBeInTheDocument();
    expect(screen.getByText(/# refund-policy/)).toBeInTheDocument();
  });

  it("the save button is disabled until name and description are filled", async () => {
    const user = userEvent.setup();
    render(<AdminSkills />);

    await screen.findByText("skills.noSkillsYet");
    await user.click(screen.getByText("skills.newSkill"));

    expect(screen.getByText("skills.saveSkill").closest("button")).toBeDisabled();
  });

  it("creating a skill fills the form and calls createSkill with shared scope", async () => {
    const user = userEvent.setup();
    vi.mocked(api.createSkill).mockResolvedValue(makeSkill());
    render(<AdminSkills />);

    await screen.findByText("skills.noSkillsYet");
    await user.click(screen.getByText("skills.newSkill"));
    await user.type(screen.getByPlaceholderText("skills.namePlaceholder"), "Escalation steps");
    await user.type(screen.getByPlaceholderText("skills.descriptionPlaceholder"), "How to escalate");
    await user.click(screen.getByText("skills.saveSkill"));

    await waitFor(() =>
      expect(api.createSkill).toHaveBeenCalledWith({
        name: "Escalation steps",
        description: "How to escalate",
        content: "",
        scope: "shared",
      })
    );
  });

  it("editing an existing skill pre-fills the form", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAllSkills).mockResolvedValue([makeSkill()]);
    render(<AdminSkills />);

    await user.click(await screen.findByText("Refund policy"));
    await user.click(screen.getByText("skills.edit"));

    expect(screen.getByDisplayValue("Refund policy")).toBeInTheDocument();
    expect(screen.getByText("skills.editSkill")).toBeInTheDocument();
  });

  it("deleting a skill from the popup confirms and calls deleteSkill", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAllSkills).mockResolvedValue([makeSkill()]);
    vi.mocked(api.deleteSkill).mockResolvedValue(undefined);
    render(<AdminSkills />);

    await user.click(await screen.findByText("Refund policy"));
    await user.click(screen.getByText("skills.delete"));

    expect(window.confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.deleteSkill).toHaveBeenCalledWith("skill-1"));
  });

  it("shows an error and keeps the skill when deleting fails, instead of closing the popup silently", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAllSkills).mockResolvedValue([makeSkill()]);
    vi.mocked(api.deleteSkill).mockRejectedValue(new Error("boom"));
    render(<AdminSkills />);

    await user.click(await screen.findByText("Refund policy"));
    await user.click(screen.getByText("skills.delete"));

    expect(await screen.findByText("skills.deleteFailed")).toBeInTheDocument();
    // The popup stays open on failure, unlike the previous unconditional close.
    expect(screen.getByText("skills.descriptionLabel")).toBeInTheDocument();
    // The skill is still in the list -- load() was never reached after the failed delete.
    // (Matches both the card behind the popup and the popup's own title.)
    expect(screen.getAllByText("Refund policy").length).toBeGreaterThan(0);
  });
});
