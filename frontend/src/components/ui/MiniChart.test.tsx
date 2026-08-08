import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import MiniChart from "./MiniChart";

describe("MiniChart", () => {
  it("renders one bar per data point", () => {
    const { container } = render(
      <MiniChart data={[{ label: "Mon", value: 10 }, { label: "Tue", value: 20 }, { label: "Wed", value: 5 }]} />
    );

    expect(container.querySelectorAll("[title]")).toHaveLength(3);
  });

  it("scales the tallest bar to 100%", () => {
    const { container } = render(
      <MiniChart data={[{ label: "Mon", value: 10 }, { label: "Tue", value: 20 }]} />
    );

    const bars = container.querySelectorAll("[title]");
    expect((bars[1] as HTMLElement).style.height).toBe("100%");
  });

  it("highlights the last bar in the brand color when requested", () => {
    const { container } = render(
      <MiniChart data={[{ label: "Mon", value: 10 }, { label: "Tue", value: 20 }]} highlightLast />
    );

    const bars = container.querySelectorAll("[title]");
    expect(bars[1]).toHaveClass("bg-brand");
    expect(bars[0]).not.toHaveClass("bg-brand");
  });
});
