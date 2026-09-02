import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import AccountMenu from "./AccountMenu";
import { useAuth } from "@/stores/auth";
import { useTheme } from "@/stores/theme";
import { useLang } from "@/lib/i18n";
import { api } from "@/lib/api";
import type { User } from "@/lib/api";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  setToken: vi.fn(),
  api: {
    updatePreferredLanguage: vi.fn(),
    exportMyData: vi.fn(),
    clearMyData: vi.fn(),
  },
}));

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "amine@example.com",
    role: "admin",
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

function renderMenu() {
  return render(
    <MemoryRouter>
      <AccountMenu />
    </MemoryRouter>
  );
}

describe("AccountMenu", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    useAuth.setState({ user: makeUser(), token: "tok", loading: false });
    useTheme.setState({ theme: "dark" });
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
  });

  it("renders the user's email, role, and avatar initial on the closed trigger", () => {
    renderMenu();

    expect(screen.getByText("amine@example.com")).toBeInTheDocument();
    expect(screen.getByText("admin")).toBeInTheDocument();
    expect(screen.getByText("a")).toBeInTheDocument();
  });

  it("falls back to '?' for the avatar when there is no user", () => {
    useAuth.setState({ user: null });
    renderMenu();

    expect(screen.getByText("?")).toBeInTheDocument();
  });

  it("clicking the trigger opens the menu, revealing theme, language, settings, and logout controls", async () => {
    const user = userEvent.setup();
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));

    expect(screen.getByText("theme.lightMode")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "en" })).toBeInTheDocument();
    expect(screen.getByText("accountSettings.title")).toBeInTheDocument();
    expect(screen.getByText("actions.logout")).toBeInTheDocument();
  });

  it("the About Sovren link points at the public /home page and closes the menu when clicked", async () => {
    const user = userEvent.setup();
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));
    const aboutLink = screen.getByRole("link", { name: "actions.aboutSovren" });
    expect(aboutLink).toHaveAttribute("href", "/home");

    await user.click(aboutLink);
    expect(screen.queryByText("actions.logout")).not.toBeInTheDocument();
  });

  it("clicking the theme control toggles the real theme store and closes the menu", async () => {
    const user = userEvent.setup();
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));
    await user.click(screen.getByText("theme.lightMode"));

    expect(useTheme.getState().theme).toBe("light");
    expect(screen.queryByText("theme.darkMode")).not.toBeInTheDocument();
  });

  it("selecting a language via LangSwitch calls updatePreferredLanguage", async () => {
    const user = userEvent.setup();
    vi.mocked(api.updatePreferredLanguage).mockResolvedValue(makeUser({ preferred_language: "fr" }));
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));
    await user.click(screen.getByRole("button", { name: "fr" }));

    expect(api.updatePreferredLanguage).toHaveBeenCalledWith("fr");
  });

  it("clicking settings opens the account settings modal and closes the dropdown", async () => {
    const user = userEvent.setup();
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));
    await user.click(screen.getByText("accountSettings.title"));

    expect(screen.getByText("accountSettings.exportButton")).toBeInTheDocument();
    expect(screen.queryByText("actions.logout")).not.toBeInTheDocument();
  });

  it("clicking logout calls the real auth store's logout", async () => {
    const user = userEvent.setup();
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));
    await user.click(screen.getByText("actions.logout"));

    expect(useAuth.getState().user).toBeNull();
    expect(useAuth.getState().token).toBeNull();
  });

  it("clicking outside the menu closes it", async () => {
    const user = userEvent.setup();
    renderMenu();

    await user.click(screen.getByText("amine@example.com"));
    expect(screen.getByText("actions.logout")).toBeInTheDocument();

    await user.click(document.body);

    expect(screen.queryByText("actions.logout")).not.toBeInTheDocument();
  });
});
