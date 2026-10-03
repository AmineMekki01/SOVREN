import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import DeployTab from "./DeployTab";
import { api } from "@/lib/api";
import type { AgentSetting, DbUser, Notification } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    listNotifications: vi.fn(),
    broadcastNotification: vi.fn(),
  },
}));

function makeAgent(overrides: Partial<AgentSetting> = {}): AgentSetting {
  return {
    id: "agent-1",
    slug: "hr",
    name: "HR",
    description: null,
    llm_model: null,
    system_prompt: null,
    retrieval_top_k: 5,
    retrieval_enabled: true,
    web_search_enabled: false,
    web_search_max_results: 5,
    jira_tickets_limit: 20,
    connected_sources: [],
    tools: [],
    is_orchestrator: false,
    is_router: false,
    routes_to: [],
    suggested_prompts: [],
    visibility: "all",
    created_by: null,
    allow_uploads: true,
    allowed_users: [],
    beta_users: [],
    agent_type: "standard",
    research_config: null,
    legal_config: null,
    memory_enabled: false,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    draft_config: null,
    is_published: false,
    published_at: null,
    published_version_id: null,
    ...overrides,
  };
}

function makeUser(overrides: Partial<DbUser> = {}): DbUser {
  return {
    id: "user-1",
    email: "jane@example.com",
    first_name: "Jane",
    last_name: "Doe",
    occupation: null,
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function makeNotification(overrides: Partial<Notification> = {}): Notification {
  return {
    id: "notif-1",
    category: "user",
    type: "announcement",
    priority: "normal",
    action: "agent",
    title: "Legal Agent is live",
    body: "It reviews contracts now.",
    agent_slug: "hr",
    read_at: null,
    resolved_at: null,
    expires_at: null,
    created_at: "2026-08-18T10:00:00Z",
    ...overrides,
  };
}

function announceProps(overrides: Partial<{ showAnnounceModal: boolean }> = {}) {
  return {
    showAnnounceModal: false,
    onOpenAnnounceModal: vi.fn(),
    onCloseAnnounceModal: vi.fn(),
    ...overrides,
  };
}

describe("DeployTab", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.listNotifications).mockResolvedValue([]);
  });

  it("shows the 'all' visibility label when visibility is all", () => {
    render(<DeployTab selected={makeAgent({ visibility: "all" })} users={[]} {...announceProps()} />);

    expect(screen.getByText("deployTab.visibilityAll")).toBeInTheDocument();
  });

  it("lists allowed users by display name when visibility is restricted", () => {
    render(
      <DeployTab
        selected={makeAgent({ visibility: "restricted", allowed_users: ["jane@example.com"] })}
        users={[makeUser()]}
        {...announceProps()}
      />
    );

    expect(screen.getByText("deployTab.visibilityRestricted")).toBeInTheDocument();
    expect(screen.getByText("Jane Doe — jane@example.com")).toBeInTheDocument();
  });

  it("falls back to the raw email when the user isn't found", () => {
    render(
      <DeployTab
        selected={makeAgent({ visibility: "restricted", allowed_users: ["unknown@example.com"] })}
        users={[]}
        {...announceProps()}
      />
    );

    expect(screen.getByText("unknown@example.com")).toBeInTheDocument();
  });

  it("shows the beta testers section only when there are beta users", () => {
    const { rerender } = render(
      <DeployTab selected={makeAgent({ beta_users: [] })} users={[]} {...announceProps()} />
    );
    expect(screen.queryByText("deployTab.betaTesters")).not.toBeInTheDocument();

    rerender(
      <DeployTab selected={makeAgent({ beta_users: ["jane@example.com"] })} users={[makeUser()]} {...announceProps()} />
    );
    expect(screen.getByText("deployTab.betaTesters")).toBeInTheDocument();
    expect(screen.getByText("Jane Doe — jane@example.com")).toBeInTheDocument();
  });

  it("does not show the announcements section when the agent isn't published", () => {
    render(<DeployTab selected={makeAgent({ is_published: false })} users={[]} {...announceProps()} />);

    expect(screen.queryByText("deployTab.sendAnnouncement")).not.toBeInTheDocument();
  });

  it("does not offer a tenant-wide agent announcement for a restricted agent", () => {
    render(<DeployTab selected={makeAgent({ is_published: true, visibility: "restricted" })} users={[]} {...announceProps()} />);
    expect(screen.queryByText("deployTab.sendAnnouncement")).not.toBeInTheDocument();
  });

  it("shows the send-announcement button when published, and calls onOpenAnnounceModal", async () => {
    const user = userEvent.setup();
    const onOpenAnnounceModal = vi.fn();
    render(
      <DeployTab
        selected={makeAgent({ is_published: true })}
        users={[]}
        {...announceProps({ showAnnounceModal: false })}
        onOpenAnnounceModal={onOpenAnnounceModal}
      />
    );

    await user.click(await screen.findByText("deployTab.sendAnnouncement"));

    expect(onOpenAnnounceModal).toHaveBeenCalled();
  });

  it("shows no prior-announcement message when none exists yet", async () => {
    render(<DeployTab selected={makeAgent({ is_published: true, slug: "hr" })} users={[]} {...announceProps()} />);

    await waitFor(() =>
      expect(api.listNotifications).toHaveBeenCalledWith({ category: "user", agent_slug: "hr", limit: 1 })
    );
    expect(await screen.findByText("deployTab.noAnnouncementYet")).toBeInTheDocument();
  });

  it("shows the last announcement's title when one exists", async () => {
    vi.mocked(api.listNotifications).mockResolvedValue([makeNotification({ title: "Legal Agent is live" })]);
    render(<DeployTab selected={makeAgent({ is_published: true, slug: "hr" })} users={[]} {...announceProps()} />);

    expect(await screen.findByText("Legal Agent is live")).toBeInTheDocument();
  });

  it("renders the AnnounceModal wired to the agent when showAnnounceModal is true, and closing sends onCloseAnnounceModal", async () => {
    const user = userEvent.setup();
    const onCloseAnnounceModal = vi.fn();
    render(
      <DeployTab
        selected={makeAgent({ is_published: true, slug: "hr", name: "HR" })}
        users={[]}
        {...announceProps({ showAnnounceModal: true })}
        onCloseAnnounceModal={onCloseAnnounceModal}
      />
    );

    expect(screen.getByLabelText("announceModal.titleLabel")).toHaveValue("HR");
    await user.click(screen.getByRole("button", { name: "announceModal.cancel" }));

    expect(onCloseAnnounceModal).toHaveBeenCalled();
  });
});
