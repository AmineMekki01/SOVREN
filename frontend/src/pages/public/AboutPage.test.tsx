import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import AboutPage from "./AboutPage";
import { useLang } from "@/lib/i18n";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

describe("AboutPage", () => {
  beforeEach(() => {
    vi.mocked(useLang).mockReturnValue({
      lang: "en",
      setLang: vi.fn(),
      t: ((pair: Record<"fr" | "en", unknown>) => pair.en) as ReturnType<typeof useLang>["t"],
    });
  });

  it("renders the headline and the request-access CTA", () => {
    render(
      <MemoryRouter>
        <AboutPage />
      </MemoryRouter>
    );

    expect(
      screen.getByText("Sovereignty is a question of law, not geography.")
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Request access/ })).toHaveAttribute(
      "href",
      "/request-access"
    );
  });
});
