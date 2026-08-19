import { beforeEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import SovrenMark from "./SovrenMark";
import { useTheme } from "@/stores/theme";

describe("SovrenMark", () => {
  beforeEach(() => {
    useTheme.setState({ theme: "dark" });
  });

  it("uses the dark-variant logo when the theme is dark", () => {
    useTheme.setState({ theme: "dark" });
    render(<SovrenMark />);

    expect(screen.getByAltText("Sovren")).toHaveAttribute("src", "/Sovren_icon_dark.svg");
  });

  it("uses the light-variant logo when the theme is light", () => {
    useTheme.setState({ theme: "light" });
    render(<SovrenMark />);

    expect(screen.getByAltText("Sovren")).toHaveAttribute("src", "/Sovren_icon_light.svg");
  });

  it("allows a dark logo variant on a dark surface", () => {
    useTheme.setState({ theme: "light" });
    render(<SovrenMark variant="dark" />);

    expect(screen.getByAltText("Sovren")).toHaveAttribute("src", "/Sovren_icon_dark.svg");
  });

  it("applies a custom className and defaults draggable to false", () => {
    useTheme.setState({ theme: "dark" });
    render(<SovrenMark className="h-4 w-4" />);

    const img = screen.getByAltText("Sovren");
    expect(img).toHaveClass("h-4", "w-4");
    expect(img).toHaveAttribute("draggable", "false");
  });
});
