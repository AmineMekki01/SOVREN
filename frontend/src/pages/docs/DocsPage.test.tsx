import { afterEach, describe, expect, it } from "vitest";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import DocsPage from "./DocsPage";
import { useAuth } from "@/stores/auth";
import type { User } from "@/lib/api";

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "amine@example.com",
    role: "admin",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderAt(path: string, role: User["role"] = "admin") {
  useAuth.setState({ user: makeUser({ role }), token: "tok", loading: false });
  const result = render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/docs/:section/:slug" element={<DocsPage />} />
      </Routes>
    </MemoryRouter>
  );
  return { ...result, nav: within(result.container.querySelector("nav")!) };
}

describe("DocsPage", () => {
  afterEach(() => {
    window.innerWidth = 1024;
    useAuth.setState({ user: null, token: null, loading: false });
  });

  it("keeps the article separate from mobile navigation and preserves search through resizing", async () => {
    window.innerWidth = 320;
    const user = userEvent.setup();
    renderAt("/docs/admin/secrets");
    expect(screen.getByRole("heading", { name: "Secrets", level: 1 })).toBeVisible();
    expect(screen.queryByPlaceholderText("docs.searchPlaceholder")).not.toBeVisible();
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    const drawer = screen.getByRole("dialog", { name: "docs.title" });
    await user.type(within(drawer).getByPlaceholderText("docs.searchPlaceholder"), "connector");
    act(() => { window.innerWidth = 1280; fireEvent(window, new Event("resize")); });
    expect(screen.getByPlaceholderText("docs.searchPlaceholder")).toHaveValue("connector");
    act(() => { window.innerWidth = 320; fireEvent(window, new Event("resize")); });
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    await user.click(screen.getByRole("link", { name: "Connectors" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Connectors", level: 1 })).toBeVisible();
  });

  it("renders the requested admin article's content", async () => {
    renderAt("/docs/admin/secrets");

    expect(await screen.findByRole("heading", { name: "Secrets", level: 1 })).toBeInTheDocument();
    expect(screen.getByText(/A secret stores the credentials/)).toBeInTheDocument();
  });

  it("renders the requested user article's content", async () => {
    renderAt("/docs/user/mentioning-agents");

    expect(await screen.findByRole("heading", { name: "Choosing and mentioning agents", level: 1 })).toBeInTheDocument();
  });

  it("renders a standalone screenshot as a figure with a caption, not nested inside a <p>", async () => {
    const { container } = renderAt("/docs/admin/secrets");

    await screen.findByRole("heading", { name: "Secrets", level: 1 });
    const figure = container.querySelector("figure");
    expect(figure).not.toBeNull();
    expect(figure!.querySelector("img")).toHaveAttribute("src", "/docs-images/admin/secrets/01-list.jpg");
    expect(figure!.querySelector("figcaption")?.textContent).toMatch(/Secrets list/);
    expect(figure!.closest("p")).toBeNull();
    expect(container.querySelector("p figure, p figcaption")).toBeNull();
  });

  it("lists both sections in the sidebar with the active article highlighted", async () => {
    const { nav } = renderAt("/docs/admin/connectors");

    expect(await nav.findByText("Getting started")).toBeInTheDocument();
    expect(nav.getByText("Starting a conversation")).toBeInTheDocument();
    expect(nav.getByRole("link", { name: "Connectors" })).toHaveClass("text-brand");
  });

  it("only highlights the active article, not a same-slug article in the other section", async () => {
    const { nav } = renderAt("/docs/admin/getting-started");

    expect(await nav.findByRole("link", { name: "Getting started" })).toHaveClass("text-brand");
    expect(nav.getByRole("link", { name: "Starting a conversation" })).not.toHaveClass("text-brand");
  });

  it("searching filters the sidebar to matching articles across both sections", async () => {
    const user = userEvent.setup();
    const { nav } = renderAt("/docs/admin/getting-started");

    await user.type(screen.getByPlaceholderText("docs.searchPlaceholder"), "upload");

    expect(nav.getByRole("link", { name: "Upload Settings" })).toBeInTheDocument();
    expect(nav.getByRole("link", { name: "Uploading files" })).toBeInTheDocument();
    expect(nav.queryByRole("link", { name: "Connectors" })).not.toBeInTheDocument();
  });

  it("shows a no-results message when the search matches nothing", async () => {
    const user = userEvent.setup();
    renderAt("/docs/admin/getting-started");

    await user.type(screen.getByPlaceholderText("docs.searchPlaceholder"), "zzz-nothing");

    expect(screen.getByText("docs.noResults")).toBeInTheDocument();
  });

  it("falls back to the first admin article for an unknown slug, for a role that can see admin docs", async () => {
    renderAt("/docs/admin/not-a-real-page");

    expect(await screen.findByRole("heading", { name: "Getting started", level: 1 })).toBeInTheDocument();
  });

  describe("role-based visibility", () => {
    it("shows every admin article and the Admin console link for an admin", async () => {
      const { nav } = renderAt("/docs/admin/getting-started", "admin");

      expect(await nav.findByRole("link", { name: "Users & Single Sign-On" })).toBeInTheDocument();
      expect(screen.getByText("docs.backToAdmin")).toBeInTheDocument();
    });

    it("hides the Users & Single Sign-On article from an ai_admin, but keeps other admin articles", async () => {
      const { nav } = renderAt("/docs/admin/getting-started", "ai_admin");

      await nav.findByText("Getting started");
      expect(nav.queryByRole("link", { name: "Users & Single Sign-On" })).not.toBeInTheDocument();
      expect(nav.getByRole("link", { name: "Agents" })).toBeInTheDocument();
      expect(screen.getByText("docs.backToAdmin")).toBeInTheDocument();
    });

    it("redirects an ai_admin away from the hidden Users & Single Sign-On article", async () => {
      renderAt("/docs/admin/users-and-sso", "ai_admin");

      expect(await screen.findByRole("heading", { name: "Getting started", level: 1 })).toBeInTheDocument();
      expect(screen.queryByRole("heading", { name: "Users and Single Sign-On", level: 1 })).not.toBeInTheDocument();
    });

    it("shows only the User Guide, and no Admin console link, for a plain user", async () => {
      const { nav } = renderAt("/docs/user/getting-started", "user");

      await screen.findByRole("heading", { name: "Starting a conversation", level: 1 });
      expect(nav.queryByText("docs.adminGuide")).not.toBeInTheDocument();
      expect(nav.getByText("Choosing and mentioning agents")).toBeInTheDocument();
      expect(screen.queryByText("docs.backToAdmin")).not.toBeInTheDocument();
      expect(screen.getByText("docs.backToChat")).toBeInTheDocument();
    });

    it("redirects a plain user away from an admin article straight to the User Guide", async () => {
      renderAt("/docs/admin/secrets", "user");

      expect(await screen.findByRole("heading", { name: "Starting a conversation", level: 1 })).toBeInTheDocument();
    });

    it("shows only the User Guide for an analyst, who has no access to the documented admin pages", async () => {
      const { nav } = renderAt("/docs/user/getting-started", "analyst");

      await screen.findByRole("heading", { name: "Starting a conversation", level: 1 });
      expect(nav.queryByText("docs.adminGuide")).not.toBeInTheDocument();
      expect(screen.getByText("docs.backToAdmin")).toBeInTheDocument();
    });
  });
});
