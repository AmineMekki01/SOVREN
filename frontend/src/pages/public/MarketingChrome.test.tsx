import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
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
    mockUseLang("en");
    useTheme.setState({ theme: "dark" });
    useAuth.setState({ user: null });
  });

  afterEach(() => {
    cleanup();
    useAuth.setState({ user: null });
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
