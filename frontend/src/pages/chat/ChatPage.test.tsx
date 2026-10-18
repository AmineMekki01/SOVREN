import { expectAccessible } from "@/test/axe";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import ChatPage from "./ChatPage";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useLang } from "@/lib/i18n";
import { useChatStream, type StreamCallbacks } from "@/pages/chat/hooks/useChatStream";
import { useDeepResearchChat } from "@/pages/chat/hooks/useDeepResearchChat";
import { useDraftAgentPreview } from "@/pages/chat/hooks/useDraftAgentPreview";
import type { Agent, Conversation, ConversationDetail, User } from "@/lib/api";

const mockNavigate = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
  default: { t: (key: string) => key },
}));

vi.mock("@/pages/chat/hooks/useChatStream", () => ({
  useChatStream: vi.fn(),
}));

vi.mock("@/pages/chat/hooks/useDeepResearchChat", () => ({
  useDeepResearchChat: vi.fn(),
}));

vi.mock("@/pages/chat/hooks/useDraftAgentPreview", () => ({
  useDraftAgentPreview: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(status: number, message: string) {
      super(message);
      this.status = status;
    }
  },
  api: {
    listProjects: vi.fn().mockResolvedValue([]),
    listProjectFiles: vi.fn().mockResolvedValue([]),
    listProjectMemory: vi.fn().mockResolvedValue([]),
    listConversationFolders: vi.fn(),
    listConversations: vi.fn(),
    listAgents: vi.fn(),
    transferConversationProject: vi.fn(),
    updateConversationFolder: vi.fn(),
    getConversation: vi.fn(),
    createConversation: vi.fn(),
    deleteConversation: vi.fn(),
    createConversationFolder: vi.fn(),
    deleteConversationFolder: vi.fn(),
    moveConversationToFolder: vi.fn(),
    renameConversation: vi.fn(),
    searchConversations: vi.fn(),
    uploadChatFile: vi.fn(),
    getChatAttachment: vi.fn(),
    getChatUploadLimits: vi.fn().mockResolvedValue({
      enabled: true,
      max_file_size_mb: 25,
      max_files_per_message: 5,
    }),
  },
}));

function makeAgent(overrides: Partial<Agent> = {}): Agent {
  return {
    slug: "chat",
    name: "Chat",
    description: "General assistant",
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

function makeConversation(overrides: Partial<Conversation> = {}): Conversation {
  return {
    id: "conv-1",
    title: "Existing conversation",
    folder_id: null,
    entry_agent: "chat",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "amine@example.com",
    role: "user",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderAt(path: string, state?: unknown) {
  return render(
    <MemoryRouter initialEntries={[{ pathname: path, state }]}>
      <Routes>
        <Route path="/:conversationId?" element={<ChatPage />} />
      </Routes>
    </MemoryRouter>
  );
}

describe("ChatPage", () => {
  it("has no automated accessibility violations in the loaded page", async () => {
    const { container } = renderAt("/");
    await screen.findByPlaceholderText("chat.composer.messagePlaceholder");
    await expectAccessible(container);
  });
  it("preserves the composer and navigation search when a mobile drawer returns to desktop", async () => {
    window.innerWidth = 320;
    try {
      const user = userEvent.setup();
      renderAt("/");
      const composer = await screen.findByPlaceholderText("chat.composer.messagePlaceholder");
      await user.type(composer, "Keep my draft");
      await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
      expect(screen.getByRole("dialog", { name: "navigation.chat" })).toBeInTheDocument();
      const search = screen.getByPlaceholderText("chat.sidebar.searchPlaceholder");
      await user.type(search, "refund");
      act(() => { window.innerWidth = 1280; fireEvent(window, new Event("resize")); });
      expect(screen.queryByRole("dialog", { name: "navigation.chat" })).not.toBeInTheDocument();
      expect(screen.getByPlaceholderText("chat.composer.messagePlaceholder")).toBe(composer);
      expect(composer).toHaveValue("Keep my draft");
      expect(search).toHaveValue("refund");
    } finally { window.innerWidth = 1024; }
  });
  beforeEach(() => {
    vi.clearAllMocks();
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
    useAuth.setState({ user: makeUser(), token: "tok", loading: false });
    vi.mocked(useChatStream).mockReturnValue({
      send: vi.fn().mockResolvedValue(undefined),
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn().mockResolvedValue(undefined),
      editMessage: vi.fn().mockResolvedValue(undefined),
      answerPendingQuestion: vi.fn().mockResolvedValue(undefined),
    });
    vi.mocked(useDeepResearchChat).mockReturnValue({
      send: vi.fn().mockResolvedValue(undefined),
      stop: vi.fn(),
      sendClarificationResponse: vi.fn().mockResolvedValue(undefined),
      streaming: false,
      clarification: null,
      steps: [],
    });
    vi.mocked(useDraftAgentPreview).mockReturnValue(null);
    vi.mocked(api.listProjects).mockResolvedValue([]);
    vi.mocked(api.listConversationFolders).mockResolvedValue([]);
    vi.mocked(api.listConversations).mockResolvedValue([]);
    vi.mocked(api.listAgents).mockResolvedValue([makeAgent()]);
    vi.mocked(api.searchConversations).mockResolvedValue([]);
  });

  it("creates new chats in the selected project", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listProjects).mockResolvedValue([{ id: "p1", name: "Launch", instructions: "Use euros", context: "", memory_enabled: true, color: null, created_at: "2026-01-01", updated_at: "2026-01-01" }]);
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "project-chat", project_id: "p1", folder_id: null }));
    render(<MemoryRouter initialEntries={["/?project=p1&chat=1"]}><Routes><Route path="/:conversationId?" element={<ChatPage />} /></Routes></MemoryRouter>);
    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Summarise our launch");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));
    expect(api.createConversation).toHaveBeenCalledWith("p1", null);
  });

  it("shows project navigation instead of chat controls on a project overview", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listProjects).mockResolvedValue([{ id: "p1", name: "Launch", instructions: "Use euros", context: "Paris", memory_enabled: true, color: null, created_at: "2026-01-01", updated_at: "2026-01-01" }]);
    render(<MemoryRouter initialEntries={["/?project=p1"]}><Routes><Route path="/:conversationId?" element={<ChatPage />} /></Routes></MemoryRouter>);
    await screen.findByRole("heading", { name: "Launch" });
    expect(screen.queryByRole("button", { name: "Chat" })).not.toBeInTheDocument();
    expect(screen.queryByText("chat.page.newChat")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "projects.newChat" }));
    expect(mockNavigate).toHaveBeenCalledWith("/?project=p1&chat=1");
  });

  it("creates a chat inside its selected project folder", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listProjects).mockResolvedValue([{ id: "p1", name: "Finance", instructions: "Use euros", context: "", memory_enabled: true, color: null, created_at: "2026-01-01", updated_at: "2026-01-01" }]);
    vi.mocked(api.listConversationFolders).mockResolvedValue([{ id: "audit", project_id: "p1", name: "Audit", color: null, created_at: "2026-01-01", updated_at: "2026-01-01" }]);
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "project-chat", project_id: "p1", folder_id: "audit" }));
    render(<MemoryRouter initialEntries={["/?project=p1&folder=audit&chat=1"]}><Routes><Route path="/:conversationId?" element={<ChatPage />} /></Routes></MemoryRouter>);
    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Audit sales");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));
    expect(api.createConversation).toHaveBeenCalledWith("p1", "audit");
  });

  it("shows a loading state before conversations/agents finish loading", () => {
    vi.mocked(api.listAgents).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.listConversations).mockReturnValue(new Promise(() => {}));
    vi.mocked(api.listConversationFolders).mockReturnValue(new Promise(() => {}));
    renderAt("/");

    expect(screen.getByText("chat.page.loading")).toBeInTheDocument();
  });

  it("shows the no-access message when the user has no agents", async () => {
    vi.mocked(api.listAgents).mockResolvedValue([]);
    renderAt("/");

    expect(await screen.findByText("chat.page.noAccessTitle")).toBeInTheDocument();
  });

  it("auto-selects the 'chat' agent by default once agents load", async () => {
    vi.mocked(api.listAgents).mockResolvedValue([
      makeAgent({ slug: "hr", name: "HR" }),
      makeAgent({ slug: "chat", name: "Chat" }),
    ]);
    renderAt("/");

    expect(await screen.findByRole("button", { name: "Chat" })).toBeInTheDocument();
  });

  it("selects the preset agent from router state and enables test draft when requested", async () => {
    useAuth.setState({ user: makeUser({ role: "admin" }) });
    vi.mocked(api.listAgents).mockResolvedValue([
      makeAgent({ slug: "chat", name: "Chat" }),
      makeAgent({ slug: "hr", name: "HR" }),
    ]);
    renderAt("/", { presetAgentSlug: "hr", presetTestDraft: true });

    expect(await screen.findByRole("button", { name: "HR" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "chat.page.testDraft" })).toHaveAttribute("aria-pressed", "true");
  });

  it("selecting a different agent via the switcher starts a new chat", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgents).mockResolvedValue([
      makeAgent({ slug: "chat", name: "Chat" }),
      makeAgent({ slug: "hr", name: "HR" }),
    ]);
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(),
      messages: [],
    } as ConversationDetail);
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByText("Existing conversation"));
    await waitFor(() => expect(api.getConversation).toHaveBeenCalledWith("conv-1"));

    await user.click(screen.getByRole("button", { name: "Chat" }));
    await user.click(screen.getByText("HR"));

    expect(screen.getByText("chat.page.newChat")).toBeInTheDocument();
  });

  it("a direct conversation URL loads that conversation without needing it in the list", async () => {
    vi.mocked(api.listConversations).mockResolvedValue([]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation({ id: "conv-9", title: "Deep linked" }),
      messages: [
        {
          id: "m1",
          role: "assistant",
          content: "Deep link content",
          agent_id: "chat",
          citations: null,
          has_trace: false,
          attachments: [],
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    } as ConversationDetail);

    renderAt("/conv-9");

    expect(await screen.findByText("Deep link content")).toBeInTheDocument();
    expect(api.getConversation).toHaveBeenCalledWith("conv-9");
    expect(mockNavigate).not.toHaveBeenCalledWith("/", { replace: true });
  });

  it("a URL change reloads the newly addressed conversation", async () => {
    const user = userEvent.setup();
    vi.mocked(api.getConversation).mockImplementation(
      async (id: string) =>
        ({
          ...makeConversation({ id, title: id }),
          messages: [
            {
              id: `m-${id}`,
              role: "assistant",
              content: `content of ${id}`,
              agent_id: "chat",
              citations: null,
              has_trace: false,
              attachments: [],
              created_at: "2026-01-01T00:00:00Z",
            },
          ],
        }) as ConversationDetail
    );

    render(
      <MemoryRouter initialEntries={["/conv-1"]}>
        <Link to="/conv-2">to conv-2</Link>
        <Routes>
          <Route path="/:conversationId?" element={<ChatPage />} />
        </Routes>
      </MemoryRouter>
    );

    expect(await screen.findByText("content of conv-1")).toBeInTheDocument();

    await user.click(screen.getByText("to conv-2"));

    expect(await screen.findByText("content of conv-2")).toBeInTheDocument();
    expect(api.getConversation).toHaveBeenCalledWith("conv-2");
  });

  it("a missing conversation shows a not-found state instead of redirecting", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.getConversation).mockRejectedValue(new ApiError(404, "not found"));

    renderAt("/missing-id");

    expect(await screen.findByText("chat.page.conversationNotFound")).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalledWith("/", { replace: true });
  });

  it("a forbidden conversation shows an unauthorized state", async () => {
    const { ApiError } = await import("@/lib/api");
    vi.mocked(api.getConversation).mockRejectedValue(new ApiError(403, "forbidden"));

    renderAt("/other-tenants-conversation");

    expect(await screen.findByText("chat.page.conversationUnauthorized")).toBeInTheDocument();
  });

  it("selecting a conversation loads its messages", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(),
      messages: [
        {
          id: "msg-1",
          role: "assistant",
          content: "Welcome back",
          agent_id: "chat",
          citations: null,
          has_trace: false,
          attachments: [],
          created_at: "2026-01-01T00:00:00Z",
        },
      ],
    } as ConversationDetail);
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByText("Existing conversation"));

    expect(await screen.findByText("Welcome back")).toBeInTheDocument();
  });

  it("opening a conversation switches to the agent it was entered with, even after agents load post-mount", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listAgents).mockResolvedValue([
      makeAgent({ slug: "chat", name: "Chat" }),
      makeAgent({ slug: "hr", name: "HR" }),
    ]);
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation({ entry_agent: "hr" })]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation({ entry_agent: "hr" }),
      messages: [],
    } as ConversationDetail);
    renderAt("/");

    // Defaults to "Chat" before the conversation (entered with "hr") is opened.
    expect(await screen.findByRole("button", { name: "Chat" })).toBeInTheDocument();

    await user.click(await screen.findByText("Existing conversation"));

    expect(await screen.findByRole("button", { name: "HR" })).toBeInTheDocument();
  });

  it("deleting the active conversation starts a new chat", async () => {
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(),
      messages: [],
    } as ConversationDetail);
    vi.mocked(api.deleteConversation).mockResolvedValue(undefined);
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByText("Existing conversation"));
    await waitFor(() => expect(api.getConversation).toHaveBeenCalled());

    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByText("chat.sidebar.delete"));

    expect(api.deleteConversation).toHaveBeenCalledWith("conv-1");
    await waitFor(() => expect(screen.queryByText("Existing conversation")).not.toBeInTheDocument());
    confirmSpy.mockRestore();
  });

  it("shows an alert and keeps the rename input open when renaming a conversation fails", async () => {
    const user = userEvent.setup();
    const alertSpy = vi.spyOn(window, "alert").mockImplementation(() => {});
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.renameConversation).mockRejectedValue(new Error("Conversation not found"));
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByText("chat.sidebar.rename"));

    const input = screen.getByPlaceholderText("chat.sidebar.conversationTitlePlaceholder");
    await user.clear(input);
    await user.type(input, "New title{Enter}");

    await waitFor(() => expect(api.renameConversation).toHaveBeenCalledWith("conv-1", "New title"));
    expect(alertSpy).toHaveBeenCalledWith("Conversation not found");
    expect(screen.getByPlaceholderText("chat.sidebar.conversationTitlePlaceholder")).toBeInTheDocument();
    alertSpy.mockRestore();
  });

  it("sending a message with no active conversation creates one and streams via useChatStream", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockResolvedValue(undefined);
    vi.mocked(useChatStream).mockReturnValue({
      send,
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn(),
      editMessage: vi.fn(),
      answerPendingQuestion: vi.fn(),
    });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");

    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Hello there");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    expect(api.createConversation).toHaveBeenCalled();
    await waitFor(() =>
      expect(send).toHaveBeenCalledWith(
        "new-conv",
        "Hello there",
        "chat",
        true,
        "auto",
        expect.any(Object),
        [],
        false
      )
    );
    expect(screen.getByText("Hello there")).toBeInTheDocument();
  });

  it("finishes the live reasoning card when the user stops generation", async () => {
    const user = userEvent.setup();
    const stopTransport = vi.fn();
    vi.mocked(useChatStream).mockImplementation(() => {
      const [streaming, setStreaming] = useState(false);
      return {
        send: async (
          _conversationId: string,
          _content: string,
          _agent: string | null,
          _forceAgent: boolean,
          _mode: string,
          callbacks: StreamCallbacks,
        ) => {
          setStreaming(true);
          callbacks.onStep?.({ step: "thinking", detail: "Chat" });
          callbacks.onToken("Partial answer");
        },
        stop: () => {
          stopTransport();
          setStreaming(false);
        },
        streaming,
        regenerate: vi.fn(),
        editMessage: vi.fn(),
        answerPendingQuestion: vi.fn(),
      };
    });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");

    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Hello there");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    expect(await screen.findByText("chat.messages.thinking")).toBeInTheDocument();
    expect(screen.getByText(/^\d+\.\d+s$/)).toBeInTheDocument();
    expect(screen.queryByText("chat.messages.generationStopped")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "chat.composer.stopStreaming" }));

    expect(stopTransport).toHaveBeenCalledOnce();
    expect(await screen.findByText("chat.messages.thoughtFor")).toBeInTheDocument();
    expect(screen.getByText("chat.messages.generationStopped")).toBeInTheDocument();
    expect(screen.getByText("Partial answer")).toBeInTheDocument();
    expect(screen.queryByText("chat.messages.thinking")).not.toBeInTheDocument();
    expect(screen.queryByText(/^\d+\.\d+s$/)).not.toBeInTheDocument();
  });

  it("double-clicking a suggested prompt before createConversation resolves only creates one conversation", async () => {
    // Suggested-prompt buttons call handleSend directly with a fixed string and
    // have no disabled state of their own -- unlike the composer's own send
    // button, nothing about their content changes between clicks, so this is
    // the most direct way to exercise handleSend's own re-entrancy guard
    // without it being masked by Composer clearing its input after the first click.
    vi.mocked(api.listAgents).mockResolvedValue([
      makeAgent({ slug: "chat", name: "Chat", suggested_prompts: ["Summarize this quarter"] }),
    ]);
    const send = vi.fn().mockResolvedValue(undefined);
    vi.mocked(useChatStream).mockReturnValue({
      send,
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn(),
      editMessage: vi.fn(),
      answerPendingQuestion: vi.fn(),
    });
    let resolveCreate!: (c: Conversation) => void;
    vi.mocked(api.createConversation).mockReturnValue(
      new Promise<Conversation>((resolve) => {
        resolveCreate = resolve;
      })
    );
    renderAt("/");

    const promptButton = await screen.findByText("Summarize this quarter");

    // Two clicks dispatched without awaiting between them, before createConversation
    // resolves -- reproduces a fast double-click landing inside the async gap
    // where nothing (streaming is still false) marks the UI as busy yet.
    fireEvent.click(promptButton);
    fireEvent.click(promptButton);

    resolveCreate(makeConversation({ id: "new-conv" }));
    await waitFor(() => expect(send).toHaveBeenCalled());

    expect(api.createConversation).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("marks a message as an error live, without needing a reload, when the stream reports onError", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockImplementation(async (_conversationId, _content, _agent, _isNew, _mode, callbacks) => {
      callbacks.onError({
        detail: "The AI service is temporarily overloaded.",
        code: "provider_unavailable",
        retryable: true,
      });
    });
    vi.mocked(useChatStream).mockReturnValue({
      send,
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn(),
      editMessage: vi.fn(),
      answerPendingQuestion: vi.fn(),
    });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");

    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Hello there");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await waitFor(() => expect(send).toHaveBeenCalled());
    expect(await screen.findByTestId("assistant-error-message")).toHaveTextContent(
      "chat.errors.provider_unavailable"
    );
    expect(screen.getByTestId("assistant-error-state")).toHaveAttribute(
      "data-error-code",
      "provider_unavailable",
    );
    expect(screen.getByTestId("assistant-error-state")).toHaveAttribute("data-retryable", "true");
  });

  it("preserves partial analysis when a later synthesis error arrives", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockImplementation(async (_id, _content, _agent, _forced, _mode, callbacks) => {
      callbacks.onToken("Partial analysis: verified net sales are 1200.");
      callbacks.onError({ detail: "Execution limit reached", code: "run_limit_reached", retryable: true });
    });
    vi.mocked(useChatStream).mockReturnValue({
      send, stop: vi.fn(), streaming: false, regenerate: vi.fn(), editMessage: vi.fn(), answerPendingQuestion: vi.fn(),
    });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");
    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Analyse my data");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));
    const message = await screen.findByTestId("assistant-error-message");
    expect(message).toHaveTextContent("verified net sales are 1200");
    expect(message).toHaveTextContent("chat.errors.run_limit_reached");
  });

  it("wires every shared stream handler onto the placeholder message", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockImplementation(async (_conversationId, _content, _agent, _isNew, _mode, callbacks) => {
      // All six handlers the shared factory provides must stay wired, and each
      // must land on the placeholder message rather than some other row.
      for (const name of ["onAgent", "onToken", "onStep", "onSources", "onChart", "onError"]) {
        expect(typeof callbacks[name]).toBe("function");
      }
      callbacks.onToken("partial answer");
      callbacks.onStep({ step: "tool_call", tool: "web_search", detail: "vendor liability caps" });
    });
    vi.mocked(useChatStream).mockReturnValue({
      send,
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn(),
      editMessage: vi.fn(),
      answerPendingQuestion: vi.fn(),
    });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");

    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Hello there");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await waitFor(() => expect(send).toHaveBeenCalled());
    expect(await screen.findByText("partial answer")).toBeInTheDocument();
    expect(await screen.findByText("chat.messages.stepToolWebSearch…")).toBeInTheDocument();
  });

  it("appends a new pending-question card when the done event carries one mid-turn", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockImplementation(async (_conversationId, _content, _agent, _isNew, _mode, callbacks) => {
      callbacks.onDone({
        message_id: "msg-1",
        title: null,
        new_pending_question: {
          message_id: "pq-1",
          created_at: "2026-01-01T00:00:00Z",
          agent_id: "chat",
          pending_question: {
            node_id: "ask_office",
            question: "Which office are you in?",
            answer_type: "text",
            options: null,
            answer: null,
            answered_at: null,
          },
        },
      });
    });
    vi.mocked(useChatStream).mockReturnValue({
      send,
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn(),
      editMessage: vi.fn(),
      answerPendingQuestion: vi.fn(),
    });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");

    await screen.findByText("chat.page.eyebrowAgent");
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "please offboard employee 5");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await waitFor(() => expect(screen.getByText("Which office are you in?")).toBeInTheDocument());
  });

  it("does not leave an empty ghost 'Assistant' bubble when answering leads straight to another pending question", async () => {
    const user = userEvent.setup();
    const answerPendingQuestion = vi.fn().mockImplementation(async (_conversationId, _answer, callbacks) => {
      // Mirrors the backend's "paused again" response shape exactly: no
      // message_id, no streamed tokens/agent -- just the next question.
      callbacks.onDone({
        title: null,
        new_pending_question: {
          message_id: "pq-2",
          created_at: "2026-01-01T00:00:00Z",
          agent_id: "hr",
          pending_question: {
            node_id: "ask_manager_note",
            question: "Any additional notes?",
            answer_type: "text",
            options: null,
            answer: null,
            answered_at: null,
          },
        },
      });
    });
    vi.mocked(useChatStream).mockReturnValue({
      send: vi.fn(),
      stop: vi.fn(),
      streaming: false,
      regenerate: vi.fn(),
      editMessage: vi.fn(),
      answerPendingQuestion,
    });
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(),
      messages: [
        {
          id: "m1", role: "assistant", content: "Does this employee have company equipment?", agent_id: "hr",
          citations: null, has_trace: false, attachments: [], created_at: "2026-01-01T00:00:00Z",
          pending_question: {
            node_id: "ask_equipment", question: "Does this employee have company equipment?",
            answer_type: "options", options: ["Yes", "No"], answer: null, answered_at: null,
          },
        } as ConversationDetail["messages"][number],
      ],
    } as ConversationDetail);
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByText("Existing conversation"));
    await user.click(await screen.findByText("Yes"));

    await waitFor(() => expect(screen.getByText("Any additional notes?")).toBeInTheDocument());
    expect(screen.queryByText("chat.messages.assistantFallback")).not.toBeInTheDocument();
  });

  it("sending a message to a deep-research agent uses useDeepResearchChat instead", async () => {
    const user = userEvent.setup();
    const drSend = vi.fn().mockResolvedValue(undefined);
    vi.mocked(useDeepResearchChat).mockReturnValue({
      send: drSend,
      stop: vi.fn(),
      sendClarificationResponse: vi.fn(),
      streaming: false,
      clarification: null,
      steps: [],
    });
    vi.mocked(api.listAgents).mockResolvedValue([
      makeAgent({ slug: "researcher", name: "Researcher", agent_type: "deep_research" }),
    ]);
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation({ id: "new-conv" }));
    renderAt("/");

    await screen.findByRole("button", { name: "Researcher" });
    await user.type(screen.getByPlaceholderText("chat.composer.messagePlaceholder"), "Research this topic");
    await user.click(screen.getByRole("button", { name: "chat.composer.sendMessage" }));

    await waitFor(() =>
      expect(drSend).toHaveBeenCalledWith(
        "new-conv",
        "Research this topic",
        "researcher",
        "auto",
        expect.any(Object)
      )
    );
  });

  it("shows the Regenerate action once a response has finished streaming", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(),
      messages: [
        {
          id: "msg-1", role: "assistant", content: "Done answer", agent_id: "chat",
          citations: null, has_trace: false, attachments: [], created_at: "2026-01-01T00:00:00Z",
        },
      ],
    } as ConversationDetail);
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByText("Existing conversation"));

    expect(await screen.findByTitle("chat.messages.regenerateResponse")).toBeInTheDocument();
  });

  it("hides the Regenerate action while a deep-research response is still streaming over the WebSocket", async () => {
    const user = userEvent.setup();
    vi.mocked(useDeepResearchChat).mockReturnValue({
      send: vi.fn().mockResolvedValue(undefined),
      stop: vi.fn(),
      sendClarificationResponse: vi.fn().mockResolvedValue(undefined),
      streaming: true,
      clarification: null,
      steps: [],
    });
    vi.mocked(api.listConversations).mockResolvedValue([makeConversation()]);
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(),
      messages: [
        {
          id: "msg-1", role: "assistant", content: "Done answer", agent_id: "chat",
          citations: null, has_trace: false, attachments: [], created_at: "2026-01-01T00:00:00Z",
        },
      ],
    } as ConversationDetail);
    renderAt("/");

    await screen.findByText("Existing conversation");
    await user.click(screen.getByText("Existing conversation"));
    await screen.findByText("Done answer");

    expect(screen.queryByTitle("chat.messages.regenerateResponse")).not.toBeInTheDocument();
  });

  it("restores saved coding actions when reopening a conversation", async () => {
    vi.mocked(api.getConversation).mockResolvedValue({
      ...makeConversation(), messages: [{
        id: "coding-answer", role: "assistant", content: "The focused check failed.", agent_id: "chat", agent_type: "coding", has_trace: false, citations: null, attachments: [], created_at: "2026-01-01",
        tool_calls_log: [
          {activity: {step: "coding_activity", id: "check", operation: "command", command: "pytest tests/messages.py", status: "failed", exit_code: 1, output: "1 failed"}},
          {activity: {step: 'coding_plan', id: 'coding-plan', tasks: [{ id: 'messages', title: 'Fix message validation', requirement: 'Reject unsupported roles', acceptance: 'Production validator rejects malformed messages.', kind: 'change', verification: 'command', status: 'blocked', paths: ['messages.ts'], evidence_call_ids: ['edit'], verification_call_ids: [], note: 'Regression check still fails.' }]}},
        ],
      }],
    } as ConversationDetail);
    renderAt("/conv-1");
    await screen.findByText("The focused check failed.");
    expect(screen.getByText("pytest tests/messages.py", {selector: "code"})).toBeInTheDocument();
    expect(screen.getByLabelText("coding.activityOutput")).toHaveTextContent("1 failed");
    expect(screen.getByText("coding.activityStatus.failed")).toBeInTheDocument();
    expect(screen.getByText('Fix message validation')).toBeInTheDocument();
    expect(screen.getByText('coding.plan.status.blocked')).toBeInTheDocument();
    expect(screen.queryByText("chat.messages.thoughtFor")).not.toBeInTheDocument();
  });

  it("updates an action in place when its live result arrives", async () => {
    const user = userEvent.setup();
    const send = vi.fn().mockImplementation(async (_id, _content, _agent, _forced, _mode, callbacks: StreamCallbacks) => {
      callbacks.onStep?.({step: "coding_activity", id: "same-action", operation: "command", command: "pytest -q", status: "running"});
      callbacks.onStep?.({step: "coding_activity", id: "same-action", operation: "command", command: "pytest -q", status: "completed", exit_code: 0, output: "3 passed"});
      callbacks.onToken("Verified the change.");
      callbacks.onDone?.({message_id: "saved", title: "Test"});
    });
    vi.mocked(useChatStream).mockReturnValue({send, stop: vi.fn(), streaming: false, regenerate: vi.fn(), editMessage: vi.fn(), answerPendingQuestion: vi.fn()});
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation());
    const { container } = renderAt("/");
    await user.type(await screen.findByPlaceholderText("chat.composer.messagePlaceholder"), "Fix the message UI");
    await user.click(screen.getByRole("button", {name: "chat.composer.sendMessage"}));
    await screen.findByText("Verified the change.");
    expect(container.querySelectorAll("summary")).toHaveLength(1);
    expect(screen.getByText("coding.activityStatus.completed")).toBeInTheDocument();
    expect(screen.queryByText("coding.activityStatus.running")).not.toBeInTheDocument();
  });

  it('updates the live task plan in place instead of duplicating checklists', async () => {
    const user = userEvent.setup();
    const task = { id: 'validation', title: 'Validate message roles', requirement: 'Reject unsupported roles', acceptance: 'Exercise the production validator.', kind: 'change' as const, verification: 'command' as const, paths: ['validator.ts'], evidence_call_ids: ['edit'], verification_call_ids: ['check'], note: '' };
    const send = vi.fn().mockImplementation(async (_id, _content, _agent, _forced, _mode, callbacks: StreamCallbacks) => {
      callbacks.onAgent?.('coding-agent');
      callbacks.onStep?.({ step: 'coding_plan', id: 'coding-plan', tasks: [{ ...task, status: 'in_progress' }] });
      callbacks.onStep?.({ step: 'coding_plan', id: 'coding-plan', tasks: [{ ...task, status: 'completed' }] });
      callbacks.onToken('Validation is implemented and checked.');
      callbacks.onDone?.({ message_id: 'saved', title: 'Validation' });
    });
    vi.mocked(useChatStream).mockReturnValue({ send, stop: vi.fn(), streaming: false, regenerate: vi.fn(), editMessage: vi.fn(), answerPendingQuestion: vi.fn() });
    vi.mocked(api.createConversation).mockResolvedValue(makeConversation());
    renderAt('/');
    await user.type(await screen.findByPlaceholderText('chat.composer.messagePlaceholder'), 'Fix role validation');
    await user.click(screen.getByRole('button', { name: 'chat.composer.sendMessage' }));
    await screen.findByText('Validation is implemented and checked.');
    expect(screen.getAllByText('Validate message roles')).toHaveLength(1);
    expect(screen.getByText('coding.plan.status.completed')).toBeInTheDocument();
    expect(screen.queryByText('coding.plan.status.in_progress')).not.toBeInTheDocument();
  });

  it("only shows the test-draft toggle for admins", async () => {
    useAuth.setState({ user: makeUser({ role: "user" }) });
    renderAt("/");

    await screen.findByText("chat.page.eyebrowAgent");
    expect(screen.queryByText("chat.page.testDraft")).not.toBeInTheDocument();
  });
});
