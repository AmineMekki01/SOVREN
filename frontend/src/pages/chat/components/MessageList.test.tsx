import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { EvidenceProvider } from "../evidence/EvidenceContext";
import MessageList, { type DisplayMessage } from "./MessageList";
import type { Agent } from "@/lib/api";
import { ApiError } from "@/lib/api-client";
import { ContentOpenError } from "@/pages/chat/externalContent";

const mockNavigate = vi.hoisted(() => vi.fn());
const mockOpenSourceDocument = vi.hoisted(() => vi.fn().mockResolvedValue(undefined));
const mockPrintWindow = vi.hoisted(() => ({ close: vi.fn() }));
const mockOpenContentWindow = vi.hoisted(() => vi.fn(() => mockPrintWindow));

vi.mock("@/pages/chat/citations", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/pages/chat/citations")>(),
  openSourceDocument: mockOpenSourceDocument,
}));

vi.mock("@/pages/chat/externalContent", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/pages/chat/externalContent")>(),
  openContentWindow: mockOpenContentWindow,
}));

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

const mockBuildExportMarkdown = vi.hoisted(() =>
  vi.fn((content: string) => ({ title: "Mock Title", markdown: content }))
);
const mockDownloadReportAsHtml = vi.hoisted(() => vi.fn());
const mockDownloadReportAsDocx = vi.hoisted(() => vi.fn().mockResolvedValue(undefined));
const mockOpenReportForPrint = vi.hoisted(() => vi.fn());
const mockRenderChartImages = vi.hoisted(() => vi.fn().mockResolvedValue({}));

vi.mock("@/pages/chat/reportExport", () => ({
  buildExportMarkdown: mockBuildExportMarkdown,
  downloadReportAsHtml: mockDownloadReportAsHtml,
  downloadReportAsDocx: mockDownloadReportAsDocx,
  openReportForPrint: mockOpenReportForPrint,
  renderChartImages: mockRenderChartImages,
  extractChartSrcs: () => [],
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
  it("keeps an analysis failure visible after the answer finishes without adding a permission gate", () => {
    render(<MemoryRouter><EvidenceProvider><MessageList emptyState={null} agents={[makeAgent({agent_type:'data_analysis'})]} messages={[{
      id:'analysis-failure', role:'assistant', agent_id:'hr', agent_type:'data_analysis', content:'The original input needs correction.',
      stepsHistory:[{step:'analysis_activity',id:'analysis:failed',detail:'Check record totals',status:'failed',output:'Execution failed: missing column'}],
    }]} /></EvidenceProvider></MemoryRouter>);
    expect(screen.getByText('chat.evidence.errors')).toBeInTheDocument();
    expect(screen.getByText('coding.activityStatus.failed')).toBeVisible();
    expect(screen.getByRole('button',{name:/Check record totals/})).toBeVisible();
    expect(screen.queryByText('coding.approvalTitle')).not.toBeInTheDocument();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    mockOpenSourceDocument.mockReset().mockResolvedValue(undefined);
    mockOpenContentWindow.mockReset().mockReturnValue(mockPrintWindow);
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

  it("presents each saved chart in a titled report card", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        role: "assistant",
        content: "### Revenue trend\n\n![Revenue trend](chart:monthly_revenue)",
        agent_id: "hr",
        chart_data: {
          monthly_revenue: {
            data: [],
            layout: { title: { text: "Monthly revenue" } },
          },
        },
      },
    ];

    renderList({ messages });

    expect(screen.getByTestId("chat-chart-monthly_revenue")).toBeInTheDocument();
    expect(screen.getByText("Monthly revenue")).toBeInTheDocument();
  });

  it("renders an error-status assistant message with a warning style", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "user", content: "What is the vacation policy?", agent_id: null },
      {
        id: "m2",
        role: "assistant",
        content: "The AI service is temporarily overloaded. Please try again in a moment.",
        agent_id: "hr",
        status: "error",
        error_category: "provider_unavailable",
        error_retryable: true,
      },
    ];
    renderList({ messages });

    expect(screen.getByTestId("assistant-error-message")).toBeInTheDocument();
  });

  it("renders a blocked-status assistant message with its own style, distinct from error", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "user", content: "Can you help?", agent_id: null },
      {
        id: "m2",
        role: "assistant",
        content: "Your organization has used all of its included Sovren credits for this billing period.",
        agent_id: "hr",
        status: "blocked",
      },
    ];
    renderList({ messages });

    expect(screen.getByTestId("assistant-blocked-message")).toBeInTheDocument();
    expect(screen.queryByTestId("assistant-error-message")).not.toBeInTheDocument();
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

    expect(screen.getByText("chat.messages.stepRouting…")).toBeInTheDocument();
  });

  it("scrolls to the top of a message once it finishes, not past its full text", () => {
    const scrollSpy = window.HTMLElement.prototype.scrollIntoView as ReturnType<typeof vi.fn>;
    const streamingMsg: DisplayMessage = {
      id: "m1", role: "assistant", content: "", agent_id: null, streaming: true, step: "thinking",
    };
    const { rerender } = render(
      <MemoryRouter>
        <MessageList messages={[streamingMsg]} agents={[makeAgent()]} emptyState={<div />} />
      </MemoryRouter>
    );
    scrollSpy.mockClear();

    rerender(
      <MemoryRouter>
        <MessageList
          messages={[{ ...streamingMsg, streaming: false, step: undefined, content: "A long final report." }]}
          agents={[makeAgent()]}
          emptyState={<div />}
        />
      </MemoryRouter>
    );

    expect(scrollSpy).toHaveBeenCalledWith(expect.objectContaining({ block: "start" }));
  });

  it("shows which specific tool is running, not a generic 'searching' label", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "", agent_id: null, streaming: true,
        step: "tool_call", stepTool: "web_search", stepDetail: "vendor liability caps",
      },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepToolWebSearch…")).toBeInTheDocument();
  });

  it("falls back to a generic 'using tool' label for a tool with no dedicated step key", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "", agent_id: null, streaming: true,
        step: "tool_call", stepTool: "run_offboarding_workflow", stepDetail: null,
      },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepToolGeneric…")).toBeInTheDocument();
  });

  it("shows the task description for a code execution step", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "", agent_id: null, streaming: true,
        step: "tool_call", stepTool: "execute_code", stepDetail: "Chart total revenue by month",
      },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepToolExecuteCode…")).toBeInTheDocument();
  });

  it("falls back to a generic label for a code execution step with no task description, instead of a dangling ': ...'", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "", agent_id: null, streaming: true,
        step: "tool_call", stepTool: "execute_code", stepDetail: null,
      },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepToolGeneric…")).toBeInTheDocument();
    expect(screen.queryByText("chat.messages.stepToolExecuteCode…")).not.toBeInTheDocument();
  });

  it("shows which agent is thinking when the backend sent an agent name", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "", agent_id: null, streaming: true, step: "thinking", stepDetail: "HR Specialist" },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepThinkingAgent…")).toBeInTheDocument();
  });

  it("falls back to the generic thinking label when no agent detail is present", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "", agent_id: null, streaming: true, step: "thinking" },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepThinking…")).toBeInTheDocument();
  });

  it("shows every step reached so far while streaming, not just the latest", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "", agent_id: null, streaming: true,
        stepsHistory: [
          { step: "routing" },
          { step: "tool_call", tool: "web_search", detail: "vendor liability caps" },
          { step: "verifying" },
        ],
      },
    ];
    renderList({ messages });

    // Only the last (still running) step carries the in-progress ellipsis.
    expect(screen.getByText("chat.messages.stepRouting")).toBeInTheDocument();
    expect(screen.getByText("chat.messages.stepToolWebSearch")).toBeInTheDocument();
    expect(screen.getByText("chat.messages.stepVerifying…")).toBeInTheDocument();
  });

  it("matches dynamic per-connector Snowflake tool names by suffix, not exact name", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "", agent_id: null, streaming: true,
        step: "tool_call", stepTool: "snowflake_acme_finance_describe_table", stepDetail: "public.invoices",
      },
    ];
    renderList({ messages });

    expect(screen.getByText("chat.messages.stepToolSnowflakeDescribeTable…")).toBeInTheDocument();
  });

  it("keeps the full reasoning trace visible once streaming ends", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "Done.", agent_id: null, streaming: false,
        stepsHistory: [
          { step: "routing" },
          { step: "tool_call", tool: "web_search", detail: "vendor liability caps" },
        ],
      },
    ];
    renderList({ messages });

    expect(screen.getByLabelText("chat.messages.reasoningTrace")).toBeInTheDocument();
    expect(screen.getByText("chat.messages.stepToolWebSearch")).toBeInTheDocument();
  });

  it("does not end a finished step in an ellipsis, which reads as cut-off text", async () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "Done.", agent_id: null, streaming: false,
        stepsHistory: [{ step: "tool_call", tool: "execute_code", detail: "Build a full diagnostic." }],
      },
    ];
    renderList({ messages });
    expect(screen.getByText("chat.messages.stepToolExecuteCode")).toBeInTheDocument();
    expect(screen.queryByText("chat.messages.stepToolExecuteCode…")).not.toBeInTheDocument();
  });

  it("shows the completed steps disclosure above the answer, not below it", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "The final answer.", agent_id: null, streaming: false,
        stepsHistory: [{ step: "routing" }],
      },
    ];
    const { container } = renderList({ messages });

    const disclosure = screen.getByLabelText("chat.messages.reasoningTrace");
    const answer = screen.getByText("The final answer.");
    expect(disclosure.compareDocumentPosition(answer) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(container).toBeTruthy();
  });

  it("keeps long completed step descriptions readable", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", role: "assistant", content: "Done.", agent_id: null, streaming: false,
        stepsHistory: [
          { step: "tool_call", tool: "execute_code", detail: "A very long task description that would otherwise be cut off" },
        ],
      },
    ];
    renderList({ messages });
    const label = screen.getByText("chat.messages.stepToolExecuteCode");
    expect(label.className).toContain("whitespace-normal");
  });

  it("shows no steps disclosure for a completed message with no recorded steps", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "Hi.", agent_id: null, streaming: false },
    ];
    renderList({ messages });

    expect(screen.queryByText("chat.messages.stepsCompleted")).not.toBeInTheDocument();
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

  it("renders duplicate citation ranks as buttons for the same source", async () => {
    const user = userEvent.setup();
    renderList({ messages: [{
      id: "duplicate", role: "assistant", agent_id: "hr", content: "First [1], again [3], unknown [9].",
      sources: [
        { rank: 1, title: "Policy", id: "policy", url: null },
        { rank: 3, title: "Policy", id: "policy", url: null },
      ],
    }] });
    const citations = screen.getAllByRole("button", { name: "[1]" });
    expect(citations).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "[9]" })).not.toBeInTheDocument();
    await user.click(citations[1]);
    expect(screen.getByText("Policy")).toBeInTheDocument();
  });

  it.each([
    [new TypeError("Failed to fetch"), "chat.messages.sourceOpenFailed"],
    [new ContentOpenError("popup-blocked"), "chat.messages.popupBlocked"],
    [new ApiError(401, "expired"), "chat.errors.authentication_required"],
    [new ApiError(403, "denied"), "chat.errors.permission_denied"],
    [new ApiError(404, "missing"), "chat.messages.sourceUnavailable"],
  ])("shows a source-opening error and permits retry: %s", async (error, message) => {
    const user = userEvent.setup();
    mockOpenSourceDocument.mockRejectedValueOnce(error);
    renderList({ messages: [{
      id: "offline", role: "assistant", agent_id: "hr", content: "Policy [1].",
      sources: [{ rank: 1, title: "Policy", id: "policy", url: null, download_url: "/api/knowledge/documents/policy/download" }],
    }] });
    await user.click(screen.getByRole("button", { name: "[1]" }));
    await user.click(screen.getByRole("link", { name: /Policy/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    await user.click(screen.getByRole("link", { name: /Policy/ }));
    expect(mockOpenSourceDocument).toHaveBeenCalledTimes(2);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows progress and prevents repeated source opens while resolving", async () => {
    const user = userEvent.setup();
    let finish!: () => void;
    mockOpenSourceDocument.mockReturnValueOnce(new Promise<void>((resolve) => { finish = resolve; }));
    renderList({ messages: [{
      id: "pending", role: "assistant", agent_id: "hr", content: "Policy [1].",
      sources: [{ rank: 1, title: "Policy", id: "policy", url: null, download_url: "/api/knowledge/documents/policy/download" }],
    }] });
    await user.click(screen.getByRole("button", { name: "[1]" }));
    const source = screen.getByRole("link", { name: /Policy/ });
    await user.click(source);
    expect(source).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("status")).toHaveTextContent("chat.messages.openingSource");
    await user.click(source);
    expect(mockOpenSourceDocument).toHaveBeenCalledTimes(1);
    finish();
    await screen.findByRole("link", { name: /Policy/, busy: false });
  });

  it("blocks remote Markdown images and preserves their alternative text", () => {
    const { container } = renderList({ messages: [{
      id: "image", role: "assistant", agent_id: "hr",
      content: "![Tracking image](https://remote.example/pixel.png)\n\n![Local image](/api/image.png)\n\n![Embedded](data:image/svg+xml,bad)",
    }] });
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("Tracking image")).toBeInTheDocument();
  });

  it("opens Markdown links with no opener or referrer", () => {
    renderList({ messages: [{ id: "external", role: "assistant", agent_id: "hr", content: "[Website](https://example.com/info)" }] });
    const link = screen.getByRole("link", { name: "Website" });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
  });

  it("strips a trailing prose 'Sources' list from the answer when structured sources are also present", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        role: "assistant",
        content: "The cap is $200 [1].\n\nSources\n[1] Policy doc, p.1.\n[1] Policy doc, p.3.",
        agent_id: "hr",
        sources: [{ rank: 1, title: "Policy doc", id: "src-1", url: null }],
      },
    ];
    renderList({ messages });

    expect(screen.getByText(/The cap is \$200/)).toBeInTheDocument();
    expect(screen.queryByText(/Policy doc, p\.1/)).not.toBeInTheDocument();
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("strips a trailing '### Sources' heading block (markdown heading + line breaks)", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        role: "assistant",
        content:
          "- **Tax ID:** 53987211 [1]  \n\n### Sources\n[1] *Financial Registry*, p. 1.  \n[2] *Financial Registry*, p. 3.",
        agent_id: "hr",
        sources: [
          { rank: 1, title: "Financial Registry", id: "src-1", url: null },
          { rank: 2, title: "Financial Registry p3", id: "src-2", url: null },
        ],
      },
    ];
    renderList({ messages });

    expect(screen.getByText(/Tax ID/)).toBeInTheDocument();
    expect(screen.queryByText(/Financial Registry/)).not.toBeInTheDocument();
  });

  it("leaves a trailing 'Sources' block alone when there is no structured source metadata", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        role: "assistant",
        content: "Some answer.\n\nSources\n[1] Manually written reference.",
        agent_id: "hr",
      },
    ];
    renderList({ messages });

    expect(screen.getByText(/Manually written reference/)).toBeInTheDocument();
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

  it("shows a pending_question card for a regular (non-admin) user, unlike the admin-gated workflow_runs disclosure", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", serverId: "server-1", role: "assistant", content: "Which office should we ship to?", agent_id: "hr",
        pending_question: {
          node_id: "ask_office", question: "Which office should we ship to?",
          answer_type: "options", options: ["Paris", "Berlin"], answer: null, answered_at: null,
        },
      },
    ];

    renderList({ messages, conversationId: "conv-1", isAdmin: false });

    expect(screen.getByText("Paris")).toBeInTheDocument();
    expect(screen.getByText("Berlin")).toBeInTheDocument();
  });

  it("calls onAnswerPendingQuestion with the message id and chosen answer", async () => {
    const user = userEvent.setup();
    const onAnswerPendingQuestion = vi.fn();
    const messages: DisplayMessage[] = [
      {
        id: "m1", serverId: "server-1", role: "assistant", content: "Which office should we ship to?", agent_id: "hr",
        pending_question: {
          node_id: "ask_office", question: "Which office should we ship to?",
          answer_type: "options", options: ["Paris", "Berlin"], answer: null, answered_at: null,
        },
      },
    ];

    renderList({ messages, conversationId: "conv-1", onAnswerPendingQuestion });
    await user.click(screen.getByText("Paris"));

    expect(onAnswerPendingQuestion).toHaveBeenCalledWith("server-1", "Paris");
  });

  it("shows the question and the given answer once the pending_question has been answered", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", serverId: "server-1", role: "assistant", content: "Which office should we ship to?", agent_id: "hr",
        pending_question: {
          node_id: "ask_office", question: "Which office should we ship to?",
          answer_type: "options", options: ["Paris", "Berlin"], answer: "Paris", answered_at: "2026-08-10T12:00:00Z",
        },
      },
    ];

    renderList({ messages, conversationId: "conv-1" });

    expect(screen.getAllByText("Which office should we ship to?").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Paris")).toBeInTheDocument();
  });

  it("renders ContractReviewReport instead of markdown when contract_review is present", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1", serverId: "server-1", role: "assistant",
        content: "Reviewed vendor.pdf: 1 critical, 0 moderate, 0 compliant clause(s). See the report below.",
        agent_id: "legal",
        contract_review: {
          critical_count: 1, moderate_count: 0, compliant_count: 0,
          findings: [
            {
              clause_id: "4.2", clause_title: "Limitation of Liability",
              contract_text_excerpt: "Liability capped at fees paid.",
              verdict: "critical", issue_explanation: "Cap too low.",
              citations: [{ source: "guidelines", locator: "Guidelines §3.1" }],
              suggested_text: "Liability shall not exceed 2x annual contract value.",
            },
          ],
        },
      },
    ];

    renderList({ messages, conversationId: "conv-1" });

    expect(screen.getByText("Limitation of Liability")).toBeInTheDocument();
    expect(screen.queryByText(/See the report below/)).not.toBeInTheDocument();
  });

  it("clicking edit on a user message reveals a textarea, and Enter submits the edit", async () => {
    const user = userEvent.setup();
    const onEditMessage = vi.fn();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "server-1", role: "user", content: "Original question", agent_id: null },
    ];
    renderList({ messages, onEditMessage, canEdit: true });

    await user.click(screen.getByTitle("chat.messages.editMessage"));
    const textarea = screen.getByDisplayValue("Original question");
    await user.clear(textarea);
    await user.type(textarea, "Edited question{Enter}");

    expect(onEditMessage).toHaveBeenCalledWith("server-1", "Edited question");
  });

  it("hides the edit button on a user message while a response is streaming elsewhere", () => {
    const onEditMessage = vi.fn();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "server-1", role: "user", content: "Original question", agent_id: null },
    ];
    renderList({ messages, onEditMessage, canEdit: false });

    expect(screen.queryByTitle("chat.messages.editMessage")).not.toBeInTheDocument();
  });

  it("renderAction renders extra content under non-streaming assistant messages", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", role: "assistant", content: "Done", agent_id: "hr" },
    ];
    renderList({ messages, renderAction: () => <button>Create ticket</button> });

    expect(screen.getByRole("button", { name: "Create ticket" })).toBeInTheDocument();
  });

  it("copies an assistant message and shows a copied state", async () => {
    const user = userEvent.setup();
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    renderList({
      messages: [{ id: "m1", serverId: "s1", role: "assistant", content: "Answer to copy", agent_id: "hr" }],
      conversationId: "conv-1",
    });

    await user.click(screen.getByTitle("chat.messages.copyMessage"));

    expect(writeText).toHaveBeenCalledWith("Answer to copy");
    expect(screen.getByTitle("chat.messages.copiedMessage")).toBeInTheDocument();
  });

  it("shows the download-report button only for a deep-research agent's message", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "s1", role: "assistant", content: "# Report\n\nBody.", agent_id: "deep-research-1" },
      { id: "m2", serverId: "s2", role: "assistant", content: "Just a normal reply.", agent_id: "hr" },
    ];
    renderList({
      messages,
      conversationId: "conv-1",
      agents: [makeAgent({ slug: "deep-research-1", agent_type: "deep_research" }), makeAgent({ slug: "hr" })],
    });

    expect(screen.getAllByTitle("chat.messages.downloadReport")).toHaveLength(1);
  });

  it("shows the download-report button using the message's own agent_type even when its agent no longer exists", () => {
    const messages: DisplayMessage[] = [
      {
        id: "m1",
        serverId: "s1",
        role: "assistant",
        content: "# Report\n\nBody.",
        agent_id: "deleted-agent",
        agent_type: "deep_research",
      },
    ];
    renderList({
      messages,
      conversationId: "conv-1",
      agents: [makeAgent({ slug: "hr" })],
    });

    expect(screen.getByTitle("chat.messages.downloadReport")).toBeInTheDocument();
  });

  it("downloading as HTML builds the export markdown and calls downloadReportAsHtml", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "s1", role: "assistant", content: "# Report\n\nBody.", agent_id: "deep-research-1" },
    ];
    renderList({
      messages,
      conversationId: "conv-1",
      agents: [makeAgent({ slug: "deep-research-1", agent_type: "deep_research" })],
    });

    await user.click(screen.getByTitle("chat.messages.downloadReport"));
    await user.click(screen.getByText("chat.messages.downloadAsHtml"));

    expect(mockBuildExportMarkdown).toHaveBeenCalledWith("# Report\n\nBody.", undefined);
    expect(mockDownloadReportAsHtml).toHaveBeenCalledWith("Mock Title", "# Report\n\nBody.", {});
    expect(mockDownloadReportAsDocx).not.toHaveBeenCalled();
  });

  it("downloading as Word calls downloadReportAsDocx", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "s1", role: "assistant", content: "# Report\n\nBody.", agent_id: "deep-research-1" },
    ];
    renderList({
      messages,
      conversationId: "conv-1",
      agents: [makeAgent({ slug: "deep-research-1", agent_type: "deep_research" })],
    });

    await user.click(screen.getByTitle("chat.messages.downloadReport"));
    await user.click(screen.getByText("chat.messages.downloadAsWord"));

    expect(mockDownloadReportAsDocx).toHaveBeenCalledWith("Mock Title", "# Report\n\nBody.", {});
  });

  it("shows the download-report button for a data_analysis assistant message", () => {
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "s1", role: "assistant", content: "Findings.", agent_id: "data_analyst" },
    ];
    renderList({
      messages,
      conversationId: "conv-1",
      agents: [makeAgent({ slug: "data_analyst", agent_type: "data_analysis" })],
    });

    expect(screen.getByTitle("chat.messages.downloadReport")).toBeInTheDocument();
  });

  it("downloading as PDF opens the print view", async () => {
    const user = userEvent.setup();
    const messages: DisplayMessage[] = [
      { id: "m1", serverId: "s1", role: "assistant", content: "# Report\n\nBody.", agent_id: "deep-research-1" },
    ];
    renderList({
      messages,
      conversationId: "conv-1",
      agents: [makeAgent({ slug: "deep-research-1", agent_type: "deep_research" })],
    });

    await user.click(screen.getByTitle("chat.messages.downloadReport"));
    await user.click(screen.getByText("chat.messages.downloadAsPdf"));

    expect(mockOpenContentWindow).toHaveBeenCalledWith("chat.messages.openingReport");
    expect(mockOpenReportForPrint).toHaveBeenCalledWith("Mock Title", "# Report\n\nBody.", {}, mockPrintWindow);
    expect(mockDownloadReportAsDocx).not.toHaveBeenCalled();
  });

  it("opens the print target before waiting for chart rasterization", async () => {
    const user = userEvent.setup();
    let finish!: (images: Record<string, string>) => void;
    mockRenderChartImages.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    renderList({ conversationId: "conv-1", messages: [{ id: "print", serverId: "server-print", role: "assistant", agent_id: "hr", agent_type: "data_analysis", content: "Report" }] });
    await user.click(screen.getByTitle("chat.messages.downloadReport"));
    await user.click(screen.getByText("chat.messages.downloadAsPdf"));
    expect(mockOpenContentWindow).toHaveBeenCalledOnce();
    expect(mockOpenReportForPrint).not.toHaveBeenCalled();
    finish({});
    await vi.waitFor(() => expect(mockOpenReportForPrint).toHaveBeenCalledOnce());
  });
});
