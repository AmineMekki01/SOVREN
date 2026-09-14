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

  it("renders the enterprise offer, included usage, and proposal CTA", () => {
    render(
      <MemoryRouter>
        <PricingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByText("One platform for the whole company. Usage that scales with you.")
    ).toBeInTheDocument();
    expect(screen.getAllByText("€2,000")).toHaveLength(2);
    expect(screen.getByText("€150 / 15,000 credits included each month")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Request a proposal/ })[0]).toHaveAttribute(
      "href",
      "/request-access"
    );
  });

  it("shows metered overage, customer models, and the dedicated option", () => {
    render(
      <MemoryRouter>
        <PricingPage />
      </MemoryRouter>
    );

    expect(screen.getByText("Your own models")).toBeInTheDocument();
    expect(screen.getByText("Additional usage billed")).toBeInTheDocument();
    expect(screen.getByText("Overage stays under your control")).toBeInTheDocument();
    expect(screen.getByText("Available by custom quote.")).toBeInTheDocument();
    expect(screen.queryByText("Starting point")).not.toBeInTheDocument();
  });

  it("renders the complete pricing offer in French", () => {
    vi.mocked(useLang).mockReturnValue({
      lang: "fr",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.fr) as ReturnType<typeof useLang>["t"],
    });

    render(
      <MemoryRouter>
        <PricingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByText("Une plateforme pour toute l'entreprise. Un usage qui évolue avec vous.")
    ).toBeInTheDocument();
    expect(screen.getAllByText("2 000 €")).toHaveLength(2);
    expect(screen.getByText("2 850 €")).toBeInTheDocument();
    expect(screen.getByText("150 € / 15 000 crédits inclus chaque mois")).toBeInTheDocument();
    expect(screen.getByText("Usage supplémentaire facturé")).toBeInTheDocument();
    expect(screen.getByText("Vos propres modèles")).toBeInTheDocument();
    expect(screen.getByText("Disponible sur devis.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /Demander une proposition/ })[0]).toHaveAttribute(
      "href",
      "/request-access"
    );
  });
});
