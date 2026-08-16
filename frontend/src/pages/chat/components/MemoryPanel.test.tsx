import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MemoryPanel from "./MemoryPanel";
import { api } from "@/lib/api";
import type { AgentMemoryOut } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    getAgentMemories: vi.fn(),
    deleteAgentMemory: vi.fn(),
  },
}));

function makeMemory(overrides: Partial<AgentMemoryOut> = {}): AgentMemoryOut {
  return {
    id: "mem-1",
    category: "preference",
    content: "Prefers concise answers",
    status: "active",
    importance_score: 0.8,
    tags: ["style"],
    access_count: 3,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("MemoryPanel", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the empty state when the agent has no memories", async () => {
    vi.mocked(api.getAgentMemories).mockResolvedValue([]);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    expect(await screen.findByText("chat.memoryPanel.nothingRemembered")).toBeInTheDocument();
  });

  it("renders each memory's content, category, and tags", async () => {
    vi.mocked(api.getAgentMemories).mockResolvedValue([makeMemory()]);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    expect(await screen.findByText("Prefers concise answers")).toBeInTheDocument();
    expect(screen.getByText("preference")).toBeInTheDocument();
    expect(screen.getByText("style")).toBeInTheDocument();
  });

  it("shows an error message when loading fails", async () => {
    vi.mocked(api.getAgentMemories).mockRejectedValue(new Error("network down"));
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    expect(await screen.findByText("chat.memoryPanel.loadFailed")).toBeInTheDocument();
  });

  it("searching filters memories by content, category, or tag", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentMemories).mockResolvedValue([
      makeMemory({ id: "mem-1", content: "Likes concise answers" }),
      makeMemory({ id: "mem-2", content: "Works in finance", category: "context", tags: ["role"] }),
    ]);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    await screen.findByText("Likes concise answers");
    await user.type(screen.getByPlaceholderText("chat.memoryPanel.searchPlaceholder"), "finance");

    expect(screen.queryByText("Likes concise answers")).not.toBeInTheDocument();
    expect(screen.getByText("Works in finance")).toBeInTheDocument();
  });

  it("deleting a memory calls the API and removes it from the list", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getAgentMemories).mockResolvedValue([makeMemory()]);
    vi.mocked(api.deleteAgentMemory).mockResolvedValue(undefined);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    await screen.findByText("Prefers concise answers");
    await user.click(screen.getByRole("button", { name: "chat.memoryPanel.forgetThis" }));

    expect(api.deleteAgentMemory).toHaveBeenCalledWith("hr", "mem-1");
    expect(await screen.findByText("chat.memoryPanel.nothingRemembered")).toBeInTheDocument();
  });

  it("forgetting everything asks for confirmation first, and does nothing if declined", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(false);
    vi.mocked(api.getAgentMemories).mockResolvedValue([makeMemory()]);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    await screen.findByText("Prefers concise answers");
    await user.click(screen.getByText("chat.memoryPanel.forgetEverything"));

    expect(window.confirm).toHaveBeenCalledWith("chat.memoryPanel.forgetEverythingConfirm");
    expect(api.deleteAgentMemory).not.toHaveBeenCalled();
    expect(screen.getByText("Prefers concise answers")).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("confirming forget-everything deletes and clears every memory", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.getAgentMemories).mockResolvedValue([
      makeMemory({ id: "mem-1", content: "First" }),
      makeMemory({ id: "mem-2", content: "Second" }),
    ]);
    vi.mocked(api.deleteAgentMemory).mockResolvedValue(undefined);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    await screen.findByText("First");
    await user.click(screen.getByText("chat.memoryPanel.forgetEverything"));

    expect(api.deleteAgentMemory).toHaveBeenCalledWith("hr", "mem-1");
    expect(api.deleteAgentMemory).toHaveBeenCalledWith("hr", "mem-2");
    expect(await screen.findByText("chat.memoryPanel.nothingRemembered")).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("a failure partway through forget-everything leaves the UI matching real server state, not the stale full list", async () => {
    const user = userEvent.setup();
    vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.getAgentMemories).mockResolvedValue([
      makeMemory({ id: "mem-1", content: "First" }),
      makeMemory({ id: "mem-2", content: "Second" }),
      makeMemory({ id: "mem-3", content: "Third" }),
    ]);
    vi.mocked(api.deleteAgentMemory).mockImplementation(async (_slug, id) => {
      if (id === "mem-2") throw new Error("network error");
    });
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={vi.fn()} />);

    await screen.findByText("First");
    await user.click(screen.getByText("chat.memoryPanel.forgetEverything"));

    await screen.findByText("chat.memoryPanel.deleteFailed");
    // mem-1 was actually deleted server-side before the failure -- must not
    // still be shown, unlike the previous all-or-nothing implementation.
    expect(screen.queryByText("First")).not.toBeInTheDocument();
    // mem-2 and mem-3 were never deleted -- must still be shown.
    expect(screen.getByText("Second")).toBeInTheDocument();
    expect(screen.getByText("Third")).toBeInTheDocument();

    vi.restoreAllMocks();
  });

  it("clicking close calls onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    vi.mocked(api.getAgentMemories).mockResolvedValue([]);
    render(<MemoryPanel agentSlug="hr" agentName="HR" onClose={onClose} />);

    await screen.findByText("chat.memoryPanel.nothingRemembered");
    await user.click(screen.getByRole("button", { name: "Close" }));

    expect(onClose).toHaveBeenCalled();
  });
});
