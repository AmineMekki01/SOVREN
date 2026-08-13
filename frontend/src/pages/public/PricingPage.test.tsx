import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import PricingPage from "./PricingPage";
import { useLang } from "@/lib/i18n";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

describe("PricingPage", () => {
  beforeEach(() => {
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
  });

  it("renders the headline, credit-tier examples, and the request-access CTA", () => {
    render(
      <MemoryRouter>
        <PricingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByText("You pay for what the model actually uses. Nothing else.")
    ).toBeInTheDocument();
    expect(screen.getByText("EU-Sovereign")).toBeInTheDocument();
    expect(screen.getByText("Frontier")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Request access/ })[0]).toHaveAttribute(
      "href",
      "/request-access"
    );
  });

  it("shows the flexible-budget ladder starting at €150 and the overage comparison", () => {
    render(
      <MemoryRouter>
        <PricingPage />
      </MemoryRouter>
    );

    expect(screen.getByText("€150")).toBeInTheDocument();
    expect(screen.getByText("Starting point")).toBeInTheDocument();
    expect(screen.getByText("Overage off by default")).toBeInTheDocument();
    expect(screen.getByText("Overage on, whenever you want")).toBeInTheDocument();
  });
});
