import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { expectAccessible } from "@/test/axe";
import { api } from "@/lib/api";
import { ProjectFolderEditor } from "./ProjectOrganization";
import ProjectEditor from "./ProjectEditor";
import ProjectWorkspace from "./ProjectWorkspace";
vi.mock("../coding/api", () => ({ codingApi: { repositories: vi.fn().mockResolvedValue([]), projectRepositories: vi.fn().mockResolvedValue([]), agents: vi.fn().mockResolvedValue([]) } }));

vi.mock("@/lib/api", () => ({
  api: {
    listProjectFiles: vi.fn(),
    listProjectMemory: vi.fn(),
    uploadProjectFile: vi.fn(),
    removeProjectFile: vi.fn(),
    downloadProjectFile: vi.fn(),
    addProjectMemory: vi.fn(),
    editProjectMemory: vi.fn(),
    removeProjectMemory: vi.fn(),
  },
}));
const project = {
  id: "p1",
  name: "Launch",
  instructions: "Use euros",
  context: "Paris launch",
  memory_enabled: true,
  color: null,
  created_at: "2026-01-01",
  updated_at: "2026-01-01",
};
const callbacks = () => ({
  onNew: vi.fn(),
  onSettings: vi.fn(),
  onDelete: vi.fn().mockResolvedValue(undefined),
});
function workspace(props = callbacks()) {
  return render(
    <MemoryRouter>
      <ProjectWorkspace
        project={project}
        conversations={[
          {
            id: "chat1",
            title: "Budget decision",
            project_id: "p1",
            folder_id: null,
            entry_agent: "chat",
            created_at: "2026-01-01",
            updated_at: "2026-01-01",
          },
        ]}
        {...props}
      />
    </MemoryRouter>,
  );
}
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.listProjectFiles).mockResolvedValue([]);
  vi.mocked(api.listProjectMemory).mockResolvedValue([]);
});
describe("Project workspace", () => {
  it("has an accessible editor and submits project context", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();
    render(<ProjectEditor onSave={onSave} onClose={onClose} />);
    expect(screen.getByLabelText("projects.name")).toHaveFocus();
    await expectAccessible(document.body);
    await user.type(screen.getByLabelText("projects.name"), "Launch");
    await user.type(
      screen.getByLabelText("projects.instructions"),
      "Use euros",
    );
    await user.type(screen.getByLabelText("projects.context"), "Paris");
    await user.click(screen.getByRole("button", { name: "projects.save" }));
    expect(onSave).toHaveBeenCalledWith({
      name: "Launch",
      instructions: "Use euros",
      context: "Paris",
      memory_enabled: true,
    });
    expect(onClose).toHaveBeenCalled();
  });
  it("shows save errors and keeps the editable form open", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <ProjectEditor
        initial={project}
        onSave={vi.fn().mockRejectedValue(new Error("Offline"))}
        onClose={onClose}
      />,
    );
    await user.click(screen.getByRole("button", { name: "projects.save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Offline");
    expect(onClose).not.toHaveBeenCalled();
  });
  it("links source chats, edits memory and passes axe checks", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listProjectMemory).mockResolvedValue([
      {
        id: "m1",
        content: "Budget: 42000",
        source_conversation_id: "chat1",
        source_message_id: "msg1",
        source_title: "Budget decision",
        edited: false,
        created_at: "2026-01-01",
      },
    ]);
    const { container } = workspace();
    await screen.findByText("Budget: 42000");
    await expectAccessible(container);
    expect(
      screen.getByRole("link", { name: "projects.sourceChat" }),
    ).toHaveAttribute("href", "/chat1");
    await user.click(screen.getByRole("button", { name: "projects.edit" }));
    const input = screen.getByRole("dialog").querySelector("textarea")!;
    await user.clear(input);
    await user.type(input, "Budget: 43000");
    await user.click(screen.getByRole("button", { name: "projects.save" }));
    await waitFor(() =>
      expect(api.editProjectMemory).toHaveBeenCalledWith(
        "p1",
        "m1",
        "Budget: 43000",
      ),
    );
  });
  it("requires confirmation before project deletion and supports cancellation", async () => {
    const user = userEvent.setup();
    const props = callbacks();
    workspace(props);
    await screen.findByText("projects.memoryHint");
    await user.click(screen.getByRole("button", { name: "projects.delete" }));
    expect(props.onDelete).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "projects.cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "projects.delete" }));
    await user.click(screen.getByRole("button", { name: "projects.remove" }));
    await waitFor(() => expect(props.onDelete).toHaveBeenCalledOnce());
  });
  it("uploads reference files and exposes failures", async () => {
    const user = userEvent.setup();
    workspace();
    vi.mocked(api.uploadProjectFile).mockRejectedValue(
      new Error("Upload disabled"),
    );
    await user.upload(
      screen.getByLabelText("projects.upload"),
      new File(["sales\n42"], "orders.csv", { type: "text/csv" }),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Upload disabled",
    );
    expect(api.uploadProjectFile).toHaveBeenCalledWith("p1", expect.any(File));
  });
  it("keeps instructions and background visible and lets users read full context", async () => {
    const user = userEvent.setup();
    workspace();
    await screen.findByText("Use euros");
    expect(screen.getByText("Paris launch")).toBeVisible();
    await user.click(
      screen.getByRole("button", {
        name: "projects.readFull projects.instructions",
      }),
    );
    expect(
      screen.getByRole("region", { name: "projects.instructions" }),
    ).toHaveTextContent("Use euros");
    expect(
      screen.getByRole("region", { name: "projects.instructions" }),
    ).toHaveAttribute("tabindex", "0");
  });

  it("expands Markdown excerpts into accessible tables and blocks remote images", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listProjectMemory).mockResolvedValue([
      {
        id: "report",
        content:
          "## Results\n\n**Verified** sales.\n\n| Category | Sales |\n| --- | --- |\n| Books | 42 |\n\n![Tracking pixel](https://tracker.test/pixel.png)",
        source_conversation_id: "chat1",
        source_message_id: "msg1",
        source_title: "Audit report",
        edited: false,
        created_at: "2026-01-01",
      },
    ]);
    const { container } = workspace();
    await screen.findByText("Audit report");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "projects.viewExcerpt" }),
    );
    expect(
      screen.getByRole("heading", { name: "Results" }),
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("table")).getByRole("cell", { name: "42" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    await expectAccessible(container);
  });

  it("filters saved decisions and limits the initial memory list", async () => {
    const user = userEvent.setup();
    vi.mocked(api.listProjectMemory).mockResolvedValue(
      Array.from({ length: 7 }, (_, index) => ({
        id: `m${index}`,
        content: `Decision number ${index}`,
        source_conversation_id: index ? "chat1" : null,
        source_message_id: index ? `msg${index}` : null,
        source_title: index ? `Source ${index}` : null,
        edited: !index,
        created_at: "2026-01-01",
      })),
    );
    workspace();
    await screen.findByText("Decision number 0");
    expect(screen.queryByText("Decision number 6")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "projects.showMore" }));
    expect(screen.getByText("Decision number 6")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: "projects.filter.saved" }),
    );
    expect(screen.getByText("Decision number 0")).toBeInTheDocument();
    expect(screen.queryByText("Decision number 1")).not.toBeInTheDocument();
  });

  it("adds a fact through the compact dialog", async () => {
    const user = userEvent.setup();
    workspace();
    await user.click(screen.getByRole("button", { name: "projects.add" }));
    await user.type(
      screen.getByLabelText("projects.fact"),
      "Use original prices",
    );
    await user.click(screen.getByRole("button", { name: "projects.save" }));
    await waitFor(() =>
      expect(api.addProjectMemory).toHaveBeenCalledWith(
        "p1",
        "Use original prices",
      ),
    );
  });
  it("creates a project folder with a clear shared-context explanation", async () => {
    const user = userEvent.setup();
    const onSave = vi.fn().mockResolvedValue(undefined);
    render(<ProjectFolderEditor onSave={onSave} onClose={vi.fn()} />);
    expect(screen.getByText("projects.folderContextHint")).toBeInTheDocument();
    await expectAccessible(document.body);
    await user.type(screen.getByLabelText("projects.folderName"), "Audit");
    await user.click(screen.getByRole("button", { name: "projects.save" }));
    expect(onSave).toHaveBeenCalledWith("Audit");
  });

  it("filters project chats by folder and starts new chats in that folder", async () => {
    const user = userEvent.setup();
    const onNew = vi.fn();
    const onFolderSelect = vi.fn();
    render(
      <MemoryRouter>
        <ProjectWorkspace
          project={project}
          folders={[
            {
              id: "audit",
              project_id: "p1",
              name: "Audit",
              color: null,
              created_at: "2026-01-01",
              updated_at: "2026-01-01",
            },
          ]}
          folderId="audit"
          onFolderSelect={onFolderSelect}
          onNew={onNew}
          onSettings={vi.fn()}
          onDelete={vi.fn()}
          conversations={[
            {
              id: "c1",
              project_id: "p1",
              folder_id: "audit",
              title: "Audit figures",
              entry_agent: "chat",
              created_at: "2026-01-01",
              updated_at: "2026-01-01",
            },
            {
              id: "c2",
              project_id: "p1",
              folder_id: null,
              title: "Other figures",
              entry_agent: "chat",
              created_at: "2026-01-01",
              updated_at: "2026-01-01",
            },
          ]}
        />
      </MemoryRouter>,
    );
    expect(
      screen.getByRole("link", { name: /Audit figures/ }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /Other figures/ }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "projects.newChat" }));
    expect(onNew).toHaveBeenCalledWith("audit");
    await user.selectOptions(
      screen.getByRole("combobox", { name: "projects.chatView" }),
      "all",
    );
    expect(onFolderSelect).toHaveBeenCalledWith(null);
  });
});
