import { afterEach, describe, expect, it } from "vitest";
import { useTheme } from "./theme";

describe("useTheme", () => {
  afterEach(() => {
    useTheme.setState({ theme: "dark" });
    document.documentElement.classList.remove("dark", "light");
    document.documentElement.classList.add("dark");
    localStorage.clear();
  });

  it("setTheme sets the theme, persists it, and syncs the documentElement class", () => {
    useTheme.getState().setTheme("light");

    expect(useTheme.getState().theme).toBe("light");
    expect(localStorage.getItem("theme")).toBe("light");
    expect(document.documentElement.classList.contains("light")).toBe(true);
    expect(document.documentElement.classList.contains("dark")).toBe(false);
  });

  it("toggle flips dark to light and back", () => {
    useTheme.setState({ theme: "dark" });
    document.documentElement.classList.add("dark");

    useTheme.getState().toggle();
    expect(useTheme.getState().theme).toBe("light");
    expect(document.documentElement.classList.contains("light")).toBe(true);

    useTheme.getState().toggle();
    expect(useTheme.getState().theme).toBe("dark");
    expect(document.documentElement.classList.contains("dark")).toBe(true);
  });

  it("setTheme removes the previous theme class before adding the new one", () => {
    useTheme.getState().setTheme("dark");
    document.documentElement.classList.add("some-other-class");

    useTheme.getState().setTheme("light");

    expect(document.documentElement.classList.contains("dark")).toBe(false);
    expect(document.documentElement.classList.contains("light")).toBe(true);
    expect(document.documentElement.classList.contains("some-other-class")).toBe(true);
  });
});
