import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import MarketingLayout, { MarketingFooter, MarketingNav, Wordmark } from "./MarketingChrome";
import { useLang } from "@/lib/i18n";
import { useTheme } from "@/stores/theme";
import { useAuth } from "@/stores/auth";
import type { User } from "@/lib/api";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

function mockUseLang(lang: "fr" | "en" = "en", setLang = vi.fn()) {
  vi.mocked(useLang).mockReturnValue({
    lang,
    setLang,
    t: ((pair: Record<"fr" | "en", unknown>) => pair[lang]) as ReturnType<typeof useLang>["t"],
  });
}

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: "user-1",
    email: "jane@example.com",
    role: "user",
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    ...overrides,
  };
}

describe("MarketingChrome", () => {
  beforeEach(() => {
    window.innerWidth = 1280;
    mockUseLang("en");
    useTheme.setState({ theme: "dark" });
    useAuth.setState({ user: null });
  });

  afterEach(() => {
    cleanup();
    window.innerWidth = 1024;
    useAuth.setState({ user: null });
  });

  it.each([320, 375])("keeps sign-in visible and exposes public navigation in a drawer at %i pixels", async (width) => {
    window.innerWidth = width;
    const user = userEvent.setup();
    render(<MemoryRouter><MarketingNav /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Sign in" })).toBeVisible();
    expect(screen.queryByRole("link", { name: "Our position" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    const drawer = screen.getByRole("dialog", { name: "Navigation" });
    expect(within(drawer).getByRole("button", { name: "en" })).toBeVisible();
    await user.click(within(drawer).getByRole("link", { name: "Our position" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    act(() => { window.innerWidth = 1280; fireEvent(window, new Event("resize")); });
    expect(screen.getByRole("link", { name: "Pricing" })).toBeVisible();
  });

  it("exposes French navigation and sign-in on a narrow viewport", async () => {
    window.innerWidth = 320;
    mockUseLang("fr");
    const user = userEvent.setup();
    render(<MemoryRouter><MarketingNav /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "Se connecter" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "navigation.openMenu" }));
    expect(screen.getByRole("link", { name: "Notre position" })).toBeVisible();
    expect(screen.getByRole("button", { name: "fr" })).toHaveAttribute("aria-pressed", "true");
  });

  it("Wordmark links home and shows the tagline unless compact", () => {
    render(
      <MemoryRouter>
        <Wordmark />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: /Sovren/ })).toHaveAttribute("href", "/home");
    expect(screen.getByText("Sovereignty · L3")).toBeInTheDocument();
  });

  it("Wordmark hides the tagline when compact", () => {
    render(
      <MemoryRouter>
        <Wordmark compact />
      </MemoryRouter>
    );

    expect(screen.queryByText("Sovereignty · L3")).not.toBeInTheDocument();
  });

  it("MarketingNav renders Home, Our position, and Sign in links plus the language/theme controls", () => {
    render(
      <MemoryRouter>
        <MarketingNav />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/home");
    expect(screen.getByRole("link", { name: "Our position" })).toHaveAttribute("href", "/about");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
    expect(screen.getByRole("button", { name: "en" })).toBeInTheDocument();
  });

  it("MarketingFooter links to /about and /login", () => {
    render(
      <MemoryRouter>
        <MarketingFooter />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: "Our position" })).toHaveAttribute("href", "/about");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  });

  it("MarketingNav shows Open app instead of Sign in when the visitor is already authenticated", () => {
    useAuth.setState({ user: makeUser() });
    render(
      <MemoryRouter>
        <MarketingNav />
      </MemoryRouter>
    );

    expect(screen.queryByRole("link", { name: "Sign in" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open app" })).toHaveAttribute("href", "/");
  });

  it("MarketingFooter shows Open app instead of Sign in when the visitor is already authenticated", () => {
    useAuth.setState({ user: makeUser() });
    render(
      <MemoryRouter>
        <MarketingFooter />
      </MemoryRouter>
    );

    expect(screen.queryByRole("link", { name: "Sign in" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open app" })).toHaveAttribute("href", "/");
  });

  it("MarketingLayout renders the nav, children, and footer together", () => {
    render(
      <MemoryRouter>
        <MarketingLayout>
          <p>page content</p>
        </MarketingLayout>
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: "Home" })).toBeInTheDocument();
    expect(screen.getByText("page content")).toBeInTheDocument();
    expect(screen.getByText(/© \d{4} Sovren/)).toBeInTheDocument();
  });
});
