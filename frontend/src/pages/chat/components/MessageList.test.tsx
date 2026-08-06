import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import MessageList, { type DisplayMessage } from "./MessageList";
import type { Agent } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/api", () => ({
  api: {
    submitMessageFeedback: vi.fn(),
    uploadFeedbackScreenshot: vi.fn(),
  },
}));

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

function renderList(props: Partial<React.ComponentProps<typeof MessageList>> = {}) {
  return render(
    <MemoryRouter>
      <MessageList
        messages={[]}
        agents={[makeAgent()]}
        emptyState={<div>nothing here yet</div>}
        {...props}
      />
    </MemoryRouter>
  );
}

describe("MessageList", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // jsdom doesn't implement scrollIntoView; MessageList calls it on every render.
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
  });

  it("renders the emptyState when there are no messages", () => {
    renderList();

    expect(screen.getByText("nothing here yet")).toBeInTheDocument();
  });

  it("renders a user message's content and attachments", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        role: "user",
        content: "What is our PTO policy?",
        agent_id: null,
        attachments: [{ filename: "handbook.pdf" }],
      },
    ];
    renderList({ messages });

    expect(screen.getByText("What is our PTO policy?")).toBeInTheDocument();
    expect(screen.getByText("handbook.pdf")).toBeInTheDocument();
  });

  it("renders an assistant message's content under the agent's name", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "You get 25 days per year.", agent_id: "hr" },
    ];
    renderList({ messages });

    expect(screen.getByText("HR")).toBeInTheDocument();
    expect(screen.getByText("You get 25 days per year.")).toBeInTheDocument();
  });

  it("shows a handoff banner when consecutive assistant messages come from different agents", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "Ask finance about that.", agent_id: "hr" },
      { id: "m2", role: "assistant", content: "Here is the budget.", agent_id: "finance" },
    ];
    renderList({
      messages,
      agents: [makeAgent({ slug: "hr", name: "HR" }), makeAgent({ slug: "finance", name: "Finance" })],
    });

    expect(screen.getByText("chat.messages.handedOffTo")).toBeInTheDocument();
  });

  it("shows the routing step indicator while a message is streaming", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "", agent_id: null, streaming: true, step: "routing" },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepRouting")).toBeInTheDocument();
  });

  it("expanding sources reveals the list, and clicking a citation link expands and highlights it", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        role: "assistant",
        content: "See the source [1] for details.",
        agent_id: "hr",
        sources: [{ rank: 1, title: "HR Handbook", id: "src-1", url: "https://example.com/handbook" }],
      },
    ];
    renderList({ messages });

    expect(screen.queryByText("HR Handbook")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "[1]" }));

    expect(screen.getByText("HR Handbook")).toBeInTheDocument();
  });

  it("clicking thumbs up opens the feedback modal for that message", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "server-1", role: "assistant", content: "Answer text", agent_id: "hr" },
    ];
    renderList({ messages, conversationId: "conv-1" });

    await user.click(screen.getByTitle("chat.messages.thumbsUp"));

    expect(screen.getByText("chat.feedbackModal.title")).toBeInTheDocument();
  });

  it("shows the regenerate button only for the last assistant message when canRegenerate", async () => {
    const user = userEvent.setup();
    const onRegenerate = vi.fn();
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "First answer", agent_id: "hr" },
      { id: "m2", role: "assistant", content: "Second answer", agent_id: "hr" },
    ];
    renderList({ messages, conversationId: "conv-1", onRegenerate, canRegenerate: true });

    const regenerateButtons = screen.getAllByTitle("chat.messages.regenerateResponse");
    expect(regenerateButtons).toHaveLength(1);
    await user.click(regenerateButtons[0]);

    expect(onRegenerate).toHaveBeenCalled();
  });

  it("clicking the trace link navigates to the trace page for admins", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "server-1", role: "assistant", content: "Answer", agent_id: "hr", has_trace: true },
    ];
    renderList({ messages, conversationId: "conv-1", isAdmin: true });

    await user.click(screen.getByTitle("chat.messages.viewTrace"));

    expect(mockNavigate).toHaveBeenCalledWith("/admin/traces/server-1");
  });

  it("shows an admin-only 'ran workflow' disclosure with step detail when a message has workflow_runs", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      {
        id: "m1", serverId: "server-1", role: "assistant", content: "Answer", agent_id: "hr",
        workflow_runs: [{
          workflow_slug: "offboarding", workflow_name: "Employee Offboarding", output: "Done.",
          steps: [{ node_id: "step_1", label: "Step 1", status: "ok", prompt: "p", output: "Done.", reason: null, duration_ms: 5 }],
        }],
      },
    ];

    renderList({ messages, conversationId: "conv-1", isAdmin: true });
    await user.click(screen.getByText("chat.messages.ranWorkflow"));

    expect(screen.getByText("Step 1")).toBeInTheDocument();
  });

  it("does not show the 'ran workflow' disclosure for a non-admin user", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", serverId: "server-1", role: "assistant", content: "Answer", agent_id: "hr",
        workflow_runs: [{
          workflow_slug: "offboarding", workflow_name: "Employee Offboarding", output: "Done.",
          steps: [{ node_id: "step_1", label: "Step 1", status: "ok", prompt: "p", output: "Done.", reason: null, duration_ms: 5 }],
        }],
      },
    ];

    renderList({ messages, conversationId: "conv-1", isAdmin: false });

    expect(screen.queryByText("chat.messages.ranWorkflow")).not.toBeInTheDocument();
  });

  it("clicking edit on a user message reveals a textarea, and Enter submits the edit", async () => {
    const user = userEvent.setup();
    const onEditMessage = vi.fn();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "server-1", role: "user", content: "Original question", agent_id: null },
    ];
    renderList({ messages, onEditMessage });

    await user.click(screen.getByTitle("chat.messages.editMessage"));
    const textarea = screen.getByDisplayValue("Original question");
    await user.clear(textarea);
    await user.type(textarea, "Edited question{Enter}");

    expect(onEditMessage).toHaveBeenCalledWith("server-1", "Edited question");
  });

  it("renderAction renders extra content under non-streaming assistant messages", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "Done", agent_id: "hr" },
    ];
    renderList({ messages, renderAction: () => <button>Create ticket</button> });

    expect(screen.getByRole("button", { name: "Create ticket" })).toBeInTheDocument();
  });
});
