import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import LangSwitch from "./LangSwitch";
import { useLang } from "@/lib/i18n";

vi.mock("@/lib/i18n", () => ({
  useLang: vi.fn(),
}));

function mockUseLang(lang: "fr" | "en", setLang = vi.fn()) {
  vi.mocked(useLang).mockReturnValue({
    lang,
    setLang,
    t: ((pair: Record<"fr" | "en", unknown>) => pair[lang]) as ReturnType<typeof useLang>["t"],
  });
  return setLang;
}

describe("LangSwitch", () => {
  it("marks the current language's button as pressed", () => {
    mockUseLang("en");
    render(<LangSwitch />);

    expect(screen.getByRole("button", { name: "en" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "fr" })).toHaveAttribute("aria-pressed", "false");
  });

  it("marks fr as pressed when that's the current language", () => {
    mockUseLang("fr");
    render(<LangSwitch />);

    expect(screen.getByRole("button", { name: "fr" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "en" })).toHaveAttribute("aria-pressed", "false");
  });

  it("clicking a language button calls setLang and the onChange prop", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    const setLang = mockUseLang("en");
    render(<LangSwitch onChange={onChange} />);

    await user.click(screen.getByRole("button", { name: "fr" }));

    expect(setLang).toHaveBeenCalledWith("fr");
    expect(onChange).toHaveBeenCalledWith("fr");
  });

  it("works without an onChange prop", async () => {
    const user = userEvent.setup();
    const setLang = mockUseLang("en");
    render(<LangSwitch />);

    await user.click(screen.getByRole("button", { name: "fr" }));

    expect(setLang).toHaveBeenCalledWith("fr");
  });
});
