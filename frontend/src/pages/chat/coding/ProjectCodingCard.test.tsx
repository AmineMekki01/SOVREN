import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setToken } from "@/lib/api-client";
import ProjectCodingCard from "./ProjectCodingCard";
import { codingApi } from "./api";

vi.mock("./api", () => ({
  codingApi: {
    agents: vi.fn(), repositories: vi.fn(), projectRepositories: vi.fn(),
    connectProject: vi.fn(), addPersonalRepository: vi.fn(),
    revokePersonalRepository: vi.fn(),
  },
}));
const repository = {
  id: "repo", name: "Portal", repository: "team/portal",
  default_branch: "main", provider: "gitlab", agent_slug: "coder",
  agent_name: "Coding Agent",
};
const personal = {...repository, connection_type: "personal" as const};
const originalElectron = window.electronAPI;
afterEach(() => { window.electronAPI = originalElectron; setToken(null); });
function renderCard() {
  render(<MemoryRouter><ProjectCodingCard projectId="project" /></MemoryRouter>);
}
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(codingApi.agents).mockResolvedValue([{slug: "coder", name: "Coding Agent"}]);
  vi.mocked(codingApi.repositories).mockResolvedValue([]);
  vi.mocked(codingApi.projectRepositories).mockResolvedValue([]);
});

describe("personal project repository connections", () => {
  it("offers personal setup without admin navigation or organization connections", async () => {
    renderCard();
    expect(await screen.findByText("coding.noRepositories")).toBeInTheDocument();
    expect(screen.getByRole("button", {name: "coding.addPersonal"})).toBeEnabled();
    expect(screen.getByText("coding.localUnavailable")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("explains when coding capability is unavailable without inventing access", async () => {
    vi.mocked(codingApi.agents).mockResolvedValue([]);
    renderCard();
    expect(await screen.findByText("coding.noCodingAgent")).toBeInTheDocument();
    expect(screen.getByRole("button", {name: "coding.addPersonal"})).toBeDisabled();
    expect(codingApi.addPersonalRepository).not.toHaveBeenCalled();
  });

  it("connects an existing repository only on submission and offers its coding chat", async () => {
    vi.mocked(codingApi.repositories).mockResolvedValue([repository]);
    vi.mocked(codingApi.connectProject).mockResolvedValue(undefined);
    vi.mocked(codingApi.projectRepositories)
      .mockResolvedValueOnce([]).mockResolvedValueOnce([repository]);
    renderCard();
    await screen.findByRole("option", {name: "Portal · Coding Agent"});
    expect(codingApi.connectProject).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", {name: "coding.connect"}));
    await waitFor(() => expect(codingApi.connectProject).toHaveBeenCalledWith("project", repository));
    expect(await screen.findByRole("link", {name: /team\/portal/}))
      .toHaveAttribute("href", "/?project=project&chat=1&coding=coder&repository=repo");
  });

  it("collects a private token in a password field and adds a personal repository directly", async () => {
    const user = userEvent.setup();
    vi.mocked(codingApi.addPersonalRepository).mockResolvedValue(personal);
    renderCard();
    await screen.findByText("coding.noRepositories");
    await user.click(screen.getByRole("button", {name: "coding.addPersonal"}));
    expect(screen.getByLabelText("coding.accessToken")).toHaveAttribute("type", "password");
    await user.type(screen.getByLabelText("coding.repositoryPath"), "team/portal");
    await user.type(screen.getByLabelText("coding.accessToken"), "my-private-token");
    await user.click(screen.getByRole("button", {name: "coding.connect"}));
    await waitFor(() => expect(codingApi.addPersonalRepository).toHaveBeenCalledWith("project", {
      agent_slug: "coder", provider: "github", repository: "team/portal",
      default_branch: "main", token: "my-private-token",
    }));
    expect(await screen.findByText("coding.privateConnection")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(codingApi.connectProject).not.toHaveBeenCalled();
  });

  it("clears the token and displays verification failure without creating a chat link", async () => {
    const user = userEvent.setup();
    vi.mocked(codingApi.addPersonalRepository).mockRejectedValue(new Error("Could not verify repository access"));
    renderCard();
    await screen.findByText("coding.noRepositories");
    await user.click(screen.getByRole("button", {name: "coding.addPersonal"}));
    await user.type(screen.getByLabelText("coding.repositoryPath"), "team/portal");
    await user.type(screen.getByLabelText("coding.accessToken"), "my-private-token");
    await user.click(screen.getByRole("button", {name: "coding.connect"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not verify repository access");
    expect(screen.getByLabelText("coding.accessToken")).toHaveValue("");
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("requires confirmation before revoking a personal connection", async () => {
    const user = userEvent.setup();
    vi.mocked(codingApi.repositories).mockResolvedValue([personal]);
    vi.mocked(codingApi.projectRepositories).mockResolvedValue([personal]);
    vi.mocked(codingApi.revokePersonalRepository).mockResolvedValue(undefined);
    renderCard();
    await user.click(await screen.findByRole("button", {name: "coding.disconnect"}));
    const dialog = screen.getByRole("dialog", {name: "coding.disconnect"});
    expect(within(dialog).getByText("coding.disconnectHint")).toBeInTheDocument();
    expect(codingApi.revokePersonalRepository).not.toHaveBeenCalled();
    await user.click(within(dialog).getByRole("button", {name: "coding.confirmDisconnect"}));
    await waitFor(() => expect(codingApi.revokePersonalRepository).toHaveBeenCalledWith("repo"));
    expect(screen.queryByRole("link", {name: /team\/portal/})).not.toBeInTheDocument();
  });

  it("shows API errors instead of a misleading empty setup state", async () => {
    vi.mocked(codingApi.repositories).mockRejectedValue(new Error("Repository access denied"));
    renderCard();
    expect(await screen.findByRole("alert")).toHaveTextContent("Repository access denied");
    expect(screen.queryByText("coding.noRepositories")).not.toBeInTheDocument();
  });

  it("offers a native local folder connection without requesting a Git token", async () => {
    const local = {...repository, provider: "local", connection_type: "local" as const, default_branch: '', git_status: 'none' as const};
    const connect = vi.fn().mockResolvedValue(local);
    window.electronAPI = {
      isElectron: true, openExternal: vi.fn(), focusMain: vi.fn(),
      onNavigate: vi.fn(), onScreenshotCaptured: vi.fn(),
      localCoding: {info: vi.fn().mockResolvedValue({device_id: "device"}), connect, process: vi.fn(), cancel: vi.fn()},
    };
    setToken("desktop-session-token");
    renderCard();
    await screen.findByText("coding.noRepositories");
    await userEvent.click(screen.getByRole("button", {name: "coding.addPersonal"}));
    expect(screen.getByLabelText("coding.provider")).toHaveValue("local");
    expect(screen.queryByLabelText("coding.accessToken")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", {name: "coding.chooseLocalFolder"}));
    await waitFor(() => expect(connect).toHaveBeenCalledWith({
      token: "desktop-session-token", project_id: "project", agent_slug: "coder",
    }));
    expect(await screen.findByText("coding.localConnection")).toBeInTheDocument();
    expect(screen.getByText('Coding Agent · coding.localProjectFolder')).toBeInTheDocument();
    expect(codingApi.addPersonalRepository).not.toHaveBeenCalled();
  });

  it('requires explicit native worktree support before requesting a parallel checkout',async()=>{
    const local={...repository,provider:'local',connection_type:'local' as const,git_status:'ready' as const};
    vi.mocked(codingApi.projectRepositories).mockResolvedValue([local]);
    const connect=vi.fn();
    window.electronAPI={isElectron:true,openExternal:vi.fn(),focusMain:vi.fn(),onNavigate:vi.fn(),onScreenshotCaptured:vi.fn(),localCoding:{info:vi.fn().mockResolvedValue({device_id:'device'}),connect,process:vi.fn(),cancel:vi.fn()}};
    setToken('fixture.'+btoa(JSON.stringify({exp:Math.floor(Date.now()/1000)+3600}))+'.fixture');
    renderCard();
    await userEvent.click(await screen.findByRole('button',{name:'coding.ownership.worktree'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('coding.localRestartRequired');
    expect(connect).not.toHaveBeenCalled();
  });

  it("does not create a connection when the native picker is cancelled", async () => {
    window.electronAPI = {
      isElectron: true, openExternal: vi.fn(), focusMain: vi.fn(),
      onNavigate: vi.fn(), onScreenshotCaptured: vi.fn(),
      localCoding: {info: vi.fn().mockResolvedValue({device_id: "device"}), connect: vi.fn().mockResolvedValue(null), process: vi.fn(), cancel: vi.fn()},
    };
    setToken("desktop-session-token");
    renderCard();
    await screen.findByText("coding.noRepositories");
    await userEvent.click(screen.getByRole("button", {name: "coding.addPersonal"}));
    await userEvent.click(screen.getByRole("button", {name: "coding.chooseLocalFolder"}));
    await waitFor(() => expect(window.electronAPI!.localCoding!.connect).toHaveBeenCalledOnce());
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(codingApi.addPersonalRepository).not.toHaveBeenCalled();
  });

  it("explains the desktop requirement in the browser and disables local selection", async () => {
    window.electronAPI = undefined;
    renderCard();
    await screen.findByText("coding.noRepositories");
    await userEvent.click(screen.getByRole("button", {name: "coding.addPersonal"}));
    expect(screen.getByRole("option", {name: "coding.localFolder"})).toBeDisabled();
    expect(screen.getByText("coding.localDesktopRequired")).toBeInTheDocument();
  });

  it("requires a successful native handshake before enabling local folder selection", async () => {
    const connect = vi.fn();
    window.electronAPI = {
      isElectron: true, openExternal: vi.fn(), focusMain: vi.fn(),
      onNavigate: vi.fn(), onScreenshotCaptured: vi.fn(),
      localCoding: {
        info: vi.fn().mockRejectedValue(new Error("Error invoking remote method 'local-coding-info': Error: No handler registered for 'local-coding-info'")),
        connect, process: vi.fn(), cancel: vi.fn(),
      },
    };
    renderCard();
    await screen.findByText("coding.noRepositories");
    await userEvent.click(screen.getByRole("button", {name: "coding.addPersonal"}));
    expect(await screen.findByRole("alert")).toHaveTextContent("coding.localRestartRequired");
    expect(screen.getByRole("button", {name: "coding.chooseLocalFolder"})).toBeDisabled();
    expect(screen.getByRole("option", {name: "coding.localFolder"})).toBeDisabled();
    expect(connect).not.toHaveBeenCalled();
  });
});
