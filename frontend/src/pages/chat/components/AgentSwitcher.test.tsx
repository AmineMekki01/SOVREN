import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AgentSwitcher from "./AgentSwitcher";
import type { Agent } from "@/lib/api-client";

function makeAgent(overrides: Partial<Agent> = {}): Agent {
  return {
    slug: "hr",
    name: "HR",
    description: "Handles HR questions",
    tools: [],
    allow_uploads: true,
    agent_type: "standard",
    is_router: false,
    is_orchestrator: false,
    memory_enabled: false,
    suggested_prompts: [],
    ...overrides,
  };
}

describe("AgentSwitcher", () => {
  it("renders the current agent's name on the closed trigger button", () => {
    const agents = [makeAgent({ slug: "hr", name: "HR" })];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={vi.fn()} />);

    expect(screen.getByText("HR")).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("falls back to the raw selected slug when it isn't found in agents", () => {
    render(<AgentSwitcher agents={[]} selected="unknown-slug" onSelect={vi.fn()} />);
    expect(screen.getByText("unknown-slug")).toBeInTheDocument();
  });

  it("clicking the trigger reveals the other agents", async () => {
    const user = userEvent.setup();
    const agents = [
      makeAgent({ slug: "hr", name: "HR" }),
      makeAgent({ slug: "finance", name: "Finance" }),
    ];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={vi.fn()} />);

    await user.click(screen.getByRole("button"));

    expect(screen.getByText("Finance")).toBeInTheDocument();
    expect(screen.getByText("@finance")).toBeInTheDocument();
  });

  it("selecting an agent calls onSelect with its slug and closes the dropdown", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const agents = [
      makeAgent({ slug: "hr", name: "HR" }),
      makeAgent({ slug: "finance", name: "Finance" }),
    ];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={onSelect} />);

    await user.click(screen.getByRole("button"));
    await user.click(screen.getByRole("option", { name: /Finance/i }));

    expect(onSelect).toHaveBeenCalledWith("finance");
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("clicking outside the component closes the dropdown without calling onSelect", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const agents = [
      makeAgent({ slug: "hr", name: "HR" }),
      makeAgent({ slug: "finance", name: "Finance" }),
    ];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={onSelect} />);

    await user.click(screen.getByRole("button"));
    expect(screen.getAllByRole("option")).toHaveLength(2);

    await user.click(document.body);

    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(onSelect).not.toHaveBeenCalled();
  });

  it("exposes aria-haspopup and toggles aria-expanded on the trigger", async () => {
    const user = userEvent.setup();
    const agents = [makeAgent({ slug: "hr", name: "HR" }), makeAgent({ slug: "finance", name: "Finance" })];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={vi.fn()} />);

    const trigger = screen.getByRole("button");
    expect(trigger).toHaveAttribute("aria-haspopup", "listbox");
    expect(trigger).toHaveAttribute("aria-expanded", "false");

    await user.click(trigger);

    expect(trigger).toHaveAttribute("aria-expanded", "true");
  });

  it("pressing ArrowDown on the closed trigger opens the dropdown", async () => {
    const user = userEvent.setup();
    const agents = [makeAgent({ slug: "hr", name: "HR" }), makeAgent({ slug: "finance", name: "Finance" })];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={vi.fn()} />);

    screen.getByRole("button").focus();
    await user.keyboard("{ArrowDown}");

    expect(screen.getByRole("listbox")).toBeInTheDocument();
  });

  it("arrow keys move the highlight and Enter selects the highlighted agent, mirroring the composer's @mention keyboard handling", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const agents = [
      makeAgent({ slug: "hr", name: "HR" }),
      makeAgent({ slug: "finance", name: "Finance" }),
      makeAgent({ slug: "legal", name: "Legal" }),
    ];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={onSelect} />);

    screen.getByRole("button").focus();
    await user.keyboard("{ArrowDown}"); // opens, highlight starts on the current selection (hr)
    await user.keyboard("{ArrowDown}"); // moves highlight to finance
    await user.keyboard("{Enter}");

    expect(onSelect).toHaveBeenCalledWith("finance");
  });

  it("Escape closes the dropdown and returns focus to the trigger, without calling onSelect", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    const agents = [makeAgent({ slug: "hr", name: "HR" }), makeAgent({ slug: "finance", name: "Finance" })];
    render(<AgentSwitcher agents={agents} selected="hr" onSelect={onSelect} />);

    const trigger = screen.getByRole("button");
    await user.click(trigger);
    expect(screen.getByRole("listbox")).toBeInTheDocument();

    await user.keyboard("{Escape}");

    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    expect(onSelect).not.toHaveBeenCalled();
  });
});
