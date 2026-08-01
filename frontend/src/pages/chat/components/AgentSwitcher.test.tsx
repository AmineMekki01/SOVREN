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
    await user.click(screen.getByRole("button", { name: /Finance/i }));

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
    expect(screen.getAllByRole("button")).toHaveLength(3);

    await user.click(document.body);

    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(onSelect).not.toHaveBeenCalled();
  });
});
