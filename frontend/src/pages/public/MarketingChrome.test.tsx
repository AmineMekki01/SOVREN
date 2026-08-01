import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import MarketingLayout, { MarketingFooter, MarketingNav, Wordmark } from "./MarketingChrome";
import { useLang } from "@/lib/i18n";
import { useTheme } from "@/stores/theme";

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

describe("MarketingChrome", () => {
  beforeEach(() => {
    mockUseLang("en");
    useTheme.setState({ theme: "dark" });
  });

  it("Wordmark links home and shows the tagline unless compact", () => {
    render(
      <MemoryRouter>
        <Wordmark />
      </MemoryRouter>
    );

    expect(screen.getByRole("link", { name: /Sovren/ })).toHaveAttribute("href", "/");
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

    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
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
