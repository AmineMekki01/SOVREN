import { beforeEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ThemeToggle from "./ThemeToggle";
import { useTheme } from "@/stores/theme";

describe("ThemeToggle", () => {
  beforeEach(() => {
    useTheme.setState({ theme: "dark" });
  });

  it("shows a light-mode label when the theme is dark", () => {
    useTheme.setState({ theme: "dark" });
    render(<ThemeToggle />);

    expect(screen.getByRole("button")).toHaveAttribute("title", "theme.lightMode");
  });

  it("shows a dark-mode label when the theme is light", () => {
    useTheme.setState({ theme: "light" });
    render(<ThemeToggle />);

    expect(screen.getByRole("button")).toHaveAttribute("title", "theme.darkMode");
  });

  it("clicking the button toggles the real theme store", async () => {
    const user = userEvent.setup();
    useTheme.setState({ theme: "dark" });
    render(<ThemeToggle />);

    await user.click(screen.getByRole("button"));

    expect(useTheme.getState().theme).toBe("light");
  });
});
