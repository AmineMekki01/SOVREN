import { expectAccessible } from "@/test/axe";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import HomePage from "./HomePage";
import { useLang } from "@/lib/i18n";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

describe("HomePage", () => {
  it("has no automated accessibility violations in the loaded page", async () => {
    const { container } = render(<MemoryRouter><HomePage /></MemoryRouter>);
    await expectAccessible(container);
  });
  beforeEach(() => {
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
  });

  it("renders the hero headline and the request-access CTAs", () => {
    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>
    );

    expect(screen.getByText("Your company's AI. Under European law.")).toBeInTheDocument();
    const ctaLinks = screen.getAllByRole("link", { name: /Request access/ });
    expect(ctaLinks.length).toBeGreaterThan(0);
    ctaLinks.forEach((link) => expect(link).toHaveAttribute("href", "/request-access"));
  });

  it("renders the data register table with the expected components", () => {
    render(
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>
    );

    expect(screen.getByText("Mistral · Scaleway")).toBeInTheDocument();
    expect(screen.getByText("Qdrant")).toBeInTheDocument();
    expect(screen.getByText("OVHcloud")).toBeInTheDocument();
  });
});
