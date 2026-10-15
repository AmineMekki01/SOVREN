import type { ComponentProps } from "react";
import { expectAccessible } from "@/test/axe";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";
import { useAuth } from "@/stores/auth";
import { useLang } from "@/lib/i18n";
import { api } from "@/lib/api";
import type { Agent, Conversation, ConversationFolder } from "@/lib/api";
import type { User } from "@/lib/api";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  api: {
    getNotificationInbox: vi.fn().mockResolvedValue({ items: [], unread_count: 0, next_cursor: null }),
  },
}));

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "amine@example.com",
    role: "user",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeConversation(overrides: Partial<Conversation> = {}): Conversation {
  return {
    id: "conv-1",
    title: "Refund policy question",
    folder_id: null,
    entry_agent: "hr",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: new Date().toISOString(),
    ...overrides,
  };
}

function makeFolder(overrides: Partial<ConversationFolder> = {}): ConversationFolder {
  return {
    id: "folder-1",
    name: "Work",
    color: "#3b82f6",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeAgent(overrides: Partial<Agent> = {}): Agent {
  return {
    slug: "hr",
    name: "HR Specialist",
    description: "",
    tools: [],
    allow_uploads: true,
    agent_type: "chat",
    is_router: false,
    is_orchestrator: false,
    suggested_prompts: [],
    ...overrides,
  };
}

function baseProps() {
  return {
    conversations: [] as Conversation[],
    folders: [] as ConversationFolder[],
    agents: [] as Agent[],
    activeId: null,
    onSelect: vi.fn(),
    onNew: vi.fn(),
    onDelete: vi.fn(),
    onCreateFolder: vi.fn(),
    onDeleteFolder: vi.fn(),
    onMoveConversation: vi.fn(),
    onRename: vi.fn(),
    onSearch: vi.fn().mockResolvedValue([]),
  };
}

function renderSidebar(props: Partial<ComponentProps<typeof Sidebar>> = {}) {
  return render(
    <MemoryRouter>
      <Sidebar {...baseProps()} {...props} />
    </MemoryRouter>
  );
}

describe("Sidebar", () => {
  const financeProject = { ...makeFolder({ id: "project-1", name: "Finance review" }), instructions: "Use euros", context: "Sales", memory_enabled: true };

  it("collapses project chats with the keyboard and expands the complete list", async () => {
    const user = userEvent.setup(); const onOpenProject = vi.fn();
    const secondProject = { ...financeProject, id: "project-2", name: "Operations" };
    const chats = Array.from({ length: 6 }, (_, index) => makeConversation({ id: `project-chat-${index}`, project_id: "project-1", folder_id: null, title: `Finance chat ${index}` }));
    renderSidebar({ projects: [financeProject, secondProject], conversations: [...chats, makeConversation({ id: "operations-chat", project_id: "project-2", folder_id: null, title: "Operations chat" })], onOpenProject });
    expect(screen.getByRole("button", { name: "Finance chat 5" })).toBeVisible();
    const toggle = screen.getByRole("button", { name: "projects.collapseChats Finance review" });
    toggle.focus(); await user.keyboard(" ");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("button", { name: "Finance chat 0" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Operations chat" })).toBeVisible();
    expect(onOpenProject).not.toHaveBeenCalled();
    await user.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("button", { name: "Finance chat 5" })).toBeVisible();
    await expectAccessible(screen.getByRole("group", { name: "projects.chats Finance review" }));
  });

  it("keeps opening a project separate from expanding its list", async () => {
    const user = userEvent.setup(); const onOpenProject = vi.fn();
    renderSidebar({ projects: [financeProject], conversations: [makeConversation({ project_id: "project-1", folder_id: null })], onOpenProject });
    await user.click(screen.getByRole("button", { name: "projects.collapseChats Finance review" }));
    await user.click(screen.getByRole("button", { name: "Finance review" }));
    expect(onOpenProject).toHaveBeenCalledWith("project-1");
    expect(screen.getByRole("button", { name: "projects.expandChats Finance review" })).toHaveAttribute("aria-expanded", "false");
  });

  it("only offers folders in the same project and exposes Move out of folder", async () => {
    const user = userEvent.setup(); const onMoveConversation = vi.fn();
    const audit = makeFolder({ id: "audit", name: "Audit", project_id: "project-1" });
    const reports = makeFolder({ id: "reports", name: "Reports", project_id: "project-1" });
    renderSidebar({ projects: [financeProject], folders: [audit, reports, makeFolder({ name: "Outside" }), makeFolder({ id: "foreign", name: "HR folder", project_id: "other-project" })], conversations: [makeConversation({ folder_id: "audit", project_id: "project-1" })], onMoveConversation });
    await user.click(screen.getByRole("button", { name: "projects.expandChats Audit" }));
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByRole("menuitem", { name: "projects.organize" }));
    expect(screen.getByRole("menuitem", { name: "Reports" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Outside" })).not.toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "HR folder" })).not.toBeInTheDocument();
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByRole("menuitem", { name: "projects.moveOutFolder" }));
    expect(onMoveConversation).toHaveBeenCalledWith("conv-1", null);
  });

  it("keeps standalone folder choices separate and confirms project transfers", async () => {
    const user = userEvent.setup(); const onTransferConversation = vi.fn().mockResolvedValue(undefined);
    renderSidebar({ projects: [financeProject], folders: [makeFolder(), makeFolder({ id: "audit", name: "Audit", project_id: "project-1" })], conversations: [makeConversation()], onTransferConversation });
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByRole("menuitem", { name: "chat.sidebar.moveToFolder" }));
    expect(screen.getByRole("menuitem", { name: "Work" })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: "Audit" })).not.toBeInTheDocument();
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByRole("menuitem", { name: "projects.addToProject" }));
    expect(onTransferConversation).not.toHaveBeenCalled();
    expect(screen.getByText("projects.transferHint")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "projects.moveChat" }));
    await waitFor(() => expect(onTransferConversation).toHaveBeenCalledWith("conv-1", "project-1"));
  });

  it("can delete a project folder without offering to remove its chats from the project", async () => {
    const user = userEvent.setup(); const onDeleteFolder = vi.fn().mockResolvedValue(undefined);
    renderSidebar({ projects: [financeProject], folders: [makeFolder({ id: "audit", name: "Audit", project_id: "project-1" })], onDeleteFolder });
    await user.click(screen.getByRole("button", { name: "projects.folderOptions Audit" }));
    await user.click(screen.getByRole("menuitem", { name: "chat.sidebar.deleteFolder" }));
    expect(screen.getByText("projects.deleteFolderHint")).toBeInTheDocument();
    expect(onDeleteFolder).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "chat.sidebar.confirmDeleteFolder" }));
    await waitFor(() => expect(onDeleteFolder).toHaveBeenCalledWith("audit"));
  });

  it("opens the project actions menu independently of project navigation", async () => {
    const user = userEvent.setup();
    const onOpenProject = vi.fn(); const onProjectSettings = vi.fn(); const onNewProjectChat = vi.fn();
    renderSidebar({ projects: [financeProject], onOpenProject, onProjectSettings, onNewProjectChat });
    const trigger = screen.getByRole("button", { name: "projects.options Finance review" });
    trigger.focus(); await user.keyboard("{Enter}");
    expect(onOpenProject).not.toHaveBeenCalled();
    expect(screen.getByRole("menuitem", { name: "projects.openProject" })).toHaveFocus();
    await expectAccessible(screen.getByRole("menu"));
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(onProjectSettings).toHaveBeenCalledWith(financeProject);
    expect(onOpenProject).not.toHaveBeenCalled();
    await user.click(trigger);
    await user.click(trigger);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: "projects.newChat" }));
    expect(onNewProjectChat).toHaveBeenCalledWith("project-1");
  });

  it("keeps project chat options separate from the project heading", async () => {
    const user = userEvent.setup(); const onOpenProject = vi.fn(); const onSelect = vi.fn();
    renderSidebar({ projects: [financeProject], conversations: [makeConversation({ project_id: "project-1", folder_id: null })], onOpenProject, onSelect });
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    expect(screen.getByRole("menuitem", { name: "chat.sidebar.rename" })).toBeInTheDocument();
    expect(onOpenProject).not.toHaveBeenCalled(); expect(onSelect).not.toHaveBeenCalled();
    await user.keyboard("{Escape}");
    await user.click(screen.getByRole("button", { name: "Refund policy question" }));
    expect(onSelect).toHaveBeenCalledWith("conv-1"); expect(onOpenProject).not.toHaveBeenCalled();
  });

  it("requires confirmation before deleting a project and preserves failures in the dialog", async () => {
    const user = userEvent.setup(); const onDeleteProject = vi.fn().mockRejectedValue(new Error("Offline"));
    renderSidebar({ projects: [financeProject], onDeleteProject });
    await user.click(screen.getByRole("button", { name: "projects.options Finance review" }));
    await user.click(screen.getByRole("menuitem", { name: "projects.delete" }));
    expect(onDeleteProject).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "projects.cancel" })).toHaveFocus();
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "projects.delete" }));
    await waitFor(() => expect(onDeleteProject).toHaveBeenCalledWith("project-1"));
    expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
    await user.click(screen.getByRole("button", { name: "projects.cancel" }));
    expect(screen.getByRole("button", { name: "Finance review" })).toBeInTheDocument();
  });

  it("requires confirmation before deleting a folder and lets Cancel or Escape dismiss safely", async () => {
    const user = userEvent.setup();
    const onDeleteFolder = vi.fn();
    renderSidebar({ folders: [makeFolder()], onDeleteFolder });
    const trigger = screen.getByRole("button", { name: "chat.sidebar.deleteFolder" });
    await user.click(trigger);
    expect(onDeleteFolder).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "actions.cancel" })).toHaveFocus();
    expect(screen.getByText("chat.sidebar.deleteFolderConversationsKept")).toBeInTheDocument();
    await expectAccessible(screen.getByRole("dialog"));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
    await user.click(trigger);
    await user.click(screen.getByRole("button", { name: "actions.cancel" }));
    expect(onDeleteFolder).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("deletes the confirmed folder once and keeps the dialog busy until deletion finishes", async () => {
    const user = userEvent.setup();
    let finish!: () => void;
    const onDeleteFolder = vi.fn(() => new Promise<void>((resolve) => { finish = resolve; }));
    renderSidebar({ folders: [makeFolder()], onDeleteFolder });
    await user.click(screen.getByRole("button", { name: "chat.sidebar.deleteFolder" }));
    await user.click(screen.getByRole("button", { name: "chat.sidebar.confirmDeleteFolder" }));
    expect(onDeleteFolder).toHaveBeenCalledExactlyOnceWith("folder-1");
    expect(screen.getByRole("button", { name: "chat.sidebar.deletingFolder" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "actions.cancel" })).toBeDisabled();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await act(async () => finish());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("shows deletion errors in the confirmation dialog and keeps the folder available", async () => {
    const user = userEvent.setup();
    renderSidebar({ folders: [makeFolder()], onDeleteFolder: vi.fn().mockRejectedValue(new Error("Deletion unavailable")) });
    await user.click(screen.getByRole("button", { name: "chat.sidebar.deleteFolder" }));
    await user.click(screen.getByRole("button", { name: "chat.sidebar.confirmDeleteFolder" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Deletion unavailable");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: "chat.sidebar.confirmDeleteFolder" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "actions.cancel" }));
    expect(screen.getByText("Work")).toBeInTheDocument();
  });

  it("names folder colors, exposes their selected state, and supports keyboard menu navigation", async () => {
    const user = userEvent.setup();
    renderSidebar({ conversations: [makeConversation()] });
    await user.click(screen.getByRole("button", { name: "chat.sidebar.newFolder" }));
    const blue = screen.getByRole("button", { name: "a11y.colors.5" });
    expect(blue).toHaveAttribute("aria-pressed", "true");
    const red = screen.getByRole("button", { name: "a11y.colors.0" });
    await user.click(red);
    expect(red).toHaveAttribute("aria-pressed", "true");
    expect(blue).toHaveAttribute("aria-pressed", "false");
    const trigger = screen.getByRole("button", { name: "chat.sidebar.conversationOptions" });
    await user.click(trigger);
    expect(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" })).toBe(trigger);
    expect(trigger.isConnected).toBe(true);
    expect(screen.getByRole("menuitem", { name: "chat.sidebar.rename" })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "chat.sidebar.share" })).toHaveFocus();
    await expectAccessible(screen.getByRole("menu"));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" })).toHaveFocus();
  });

  it("offers keyboard-selectable conversations and a visible options action without hover", async () => {
    const user = userEvent.setup();
    const props = baseProps();
    renderSidebar({ ...props, conversations: [makeConversation()] });
    const conversation = screen.getByRole("button", { name: "Refund policy question" });
    conversation.focus();
    await user.keyboard("{Enter}");
    expect(props.onSelect).toHaveBeenCalledWith("conv-1");
    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    expect(screen.getByRole("menuitem", { name: "chat.sidebar.rename" })).toBeInTheDocument();
  });
  beforeEach(() => {
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
    useAuth.setState({ user: makeUser(), token: "tok", loading: false });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows the empty state when there are no conversations", () => {
    renderSidebar();

    expect(screen.getByText("chat.sidebar.noConversationsYet")).toBeInTheDocument();
  });

  it("renders conversations and clicking one calls onSelect", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    renderSidebar({ conversations: [makeConversation()], onSelect });

    await user.click(screen.getByText("Refund policy question"));

    expect(onSelect).toHaveBeenCalledWith("conv-1");
  });

  it("clicking new chat calls onNew", async () => {
    const user = userEvent.setup();
    const onNew = vi.fn();
    renderSidebar({ onNew });

    await user.click(screen.getByText("chat.sidebar.newChat"));

    expect(onNew).toHaveBeenCalled();
  });

  it("renders folders and shows their conversation count", () => {
    renderSidebar({
      folders: [makeFolder()],
      conversations: [makeConversation({ folder_id: "folder-1" })],
    });

    expect(screen.getByText("Work")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument();
  });

  it("expanding a folder reveals its conversations", async () => {
    const user = userEvent.setup();
    renderSidebar({
      folders: [makeFolder()],
      conversations: [makeConversation({ folder_id: "folder-1", title: "Folder conv" })],
    });

    expect(screen.queryByText("Folder conv")).not.toBeInTheDocument();
    await user.click(screen.getByText("Work"));

    expect(screen.getByText("Folder conv")).toBeInTheDocument();
  });

  it("creating a folder calls onCreateFolder with the typed name and calls it off after", async () => {
    const user = userEvent.setup();
    const onCreateFolder = vi.fn();
    renderSidebar({ onCreateFolder });

    await user.click(screen.getByText("chat.sidebar.newFolder"));
    await user.type(screen.getByPlaceholderText("chat.sidebar.folderNamePlaceholder"), "Personal");
    await user.click(screen.getByText("chat.sidebar.createFolder"));

    expect(onCreateFolder).toHaveBeenCalledWith("Personal", expect.any(String));
    expect(screen.queryByPlaceholderText("chat.sidebar.folderNamePlaceholder")).not.toBeInTheDocument();
  });

  it("typing in search debounces and calls onSearch, showing results", async () => {
    const onSearch = vi.fn().mockResolvedValue([makeConversation({ id: "found-1", title: "Found conversation" })]);
    renderSidebar({ conversations: [makeConversation({ title: "Not matching" })], onSearch });

    vi.useFakeTimers();
    fireEvent.change(screen.getByPlaceholderText("chat.sidebar.searchPlaceholder"), {
      target: { value: "found" },
    });
    expect(onSearch).not.toHaveBeenCalled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });

    expect(onSearch).toHaveBeenCalledWith("found");
    expect(screen.getByText("Found conversation")).toBeInTheDocument();
    expect(screen.queryByText("Not matching")).not.toBeInTheDocument();
  });

  it("offers @agent search filters and sends the selected agent separately", async () => {
    const user = userEvent.setup();
    const onSearch = vi.fn().mockResolvedValue([]);
    renderSidebar({ agents: [makeAgent()], onSearch });

    const input = screen.getByPlaceholderText("chat.sidebar.searchPlaceholder");
    await user.type(input, "@");
    await user.click(screen.getByRole("option", { name: /@hr/i }));

    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 350));
    });

    expect(onSearch).toHaveBeenCalledWith("", "hr");
  });

  it("shows the admin panel link only for admins", () => {
    act(() => {
      useAuth.setState({ user: makeUser({ role: "user" }) });
    });
    const { rerender } = renderSidebar();
    expect(screen.queryByText("chat.sidebar.adminPanel")).not.toBeInTheDocument();

    act(() => {
      useAuth.setState({ user: makeUser({ role: "admin" }) });
    });
    rerender(
      <MemoryRouter>
        <Sidebar {...baseProps()} />
      </MemoryRouter>
    );
    expect(screen.getByText("chat.sidebar.adminPanel")).toBeInTheDocument();
  });

  it("shows the admin panel link for an analyst too, so they have a way to reach it", () => {
    act(() => {
      useAuth.setState({ user: makeUser({ role: "analyst" }) });
    });
    renderSidebar();

    expect(screen.getByText("chat.sidebar.adminPanel")).toBeInTheDocument();
  });

  it("deleting a conversation via its options menu confirms first, then calls onDelete", async () => {
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const onDelete = vi.fn();
    renderSidebar({ conversations: [makeConversation({ title: "Project plan" })], onDelete });

    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByText("chat.sidebar.delete"));

    expect(confirmSpy).toHaveBeenCalledWith("chat.sidebar.deleteConfirm");
    expect(onDelete).toHaveBeenCalledWith("conv-1");
    confirmSpy.mockRestore();
  });

  it("declining the delete confirmation does not call onDelete", async () => {
    const user = userEvent.setup();
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(false);
    const onDelete = vi.fn();
    renderSidebar({ conversations: [makeConversation()], onDelete });

    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByText("chat.sidebar.delete"));

    expect(onDelete).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it("renaming a conversation closes the input once onRename resolves", async () => {
    const user = userEvent.setup();
    const onRename = vi.fn().mockResolvedValue(undefined);
    renderSidebar({ conversations: [makeConversation({ title: "Old title" })], onRename });

    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByText("chat.sidebar.rename"));

    const input = screen.getByPlaceholderText("chat.sidebar.conversationTitlePlaceholder");
    await user.clear(input);
    await user.type(input, "New title{Enter}");

    expect(onRename).toHaveBeenCalledWith("conv-1", "New title");
    expect(screen.queryByPlaceholderText("chat.sidebar.conversationTitlePlaceholder")).not.toBeInTheDocument();
  });

  it("keeps the rename input open (doesn't silently revert) when onRename fails", async () => {
    const user = userEvent.setup();
    const onRename = vi.fn().mockRejectedValue(new Error("Conversation not found"));
    renderSidebar({ conversations: [makeConversation({ title: "Old title" })], onRename });

    await user.click(screen.getByRole("button", { name: "chat.sidebar.conversationOptions" }));
    await user.click(screen.getByText("chat.sidebar.rename"));

    const input = screen.getByPlaceholderText("chat.sidebar.conversationTitlePlaceholder");
    await user.clear(input);
    await user.type(input, "New title{Enter}");

    expect(onRename).toHaveBeenCalledWith("conv-1", "New title");
    expect(screen.getByPlaceholderText("chat.sidebar.conversationTitlePlaceholder")).toBeInTheDocument();
  });

  it("renders the user-category notification bell above the account menu", async () => {
    renderSidebar();

    await screen.findByRole("button", { name: /notifications/i });
    expect(api.getNotificationInbox).toHaveBeenCalledWith({ category: "user", unread_only: true, limit: 5 });
  });
});
