import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import MultiSeriesChart from "./MultiSeriesChart";

describe("MultiSeriesChart", () => {
  it("renders one polyline and one legend entry per series", () => {
    const { container } = render(
      <MultiSeriesChart
        series={[
          { key: "hr", label: "hr", points: [{ x: "2026-01-01", y: 5 }, { x: "2026-01-02", y: 8 }] },
          { key: "legal", label: "legal", points: [{ x: "2026-01-01", y: 2 }, { x: "2026-01-02", y: 3 }] },
        ]}
      />
    );
    expect(container.querySelectorAll("polyline").length).toBe(2);
    expect(container.querySelector("polyline")?.getAttribute("points")).toContain("600,");
    expect(screen.getByText("hr")).toBeInTheDocument();
    expect(screen.getByText("legal")).toBeInTheDocument();
  });

  it("renders nothing when there is no data", () => {
    const { container } = render(<MultiSeriesChart series={[]} />);
    expect(container.querySelector("svg")).not.toBeInTheDocument();
  });

  it("does not repeat the same rounded y-axis label when the data max is small", () => {
    // Regression: a naive 5-gridline linear divide of max=1 rounds to
    // 1,1,1,0,0,0 -- every label distinct is the whole point of niceTicks.
    render(
      <MultiSeriesChart
        series={[{ key: "hr", label: "hr", points: [{ x: "2026-01-01", y: 1 }] }]}
      />
    );
    const yAxisLabels = within(screen.getByTestId("y-axis"))
      .getAllByText(/^\d+$/)
      .map((el) => el.textContent);
    const unique = new Set(yAxisLabels);
    expect(unique.size).toBe(yAxisLabels.length);
    expect(yAxisLabels).toEqual(["1", "0"]);
  });

  it("hides the legend for a single series", () => {
    render(
      <MultiSeriesChart series={[{ key: "hr", label: "hr", points: [{ x: "2026-01-01", y: 1 }] }]} />
    );
    expect(screen.queryByText("hr")).not.toBeInTheDocument();
  });

  it("shows a crosshair tooltip with every series' value on hover", () => {
    const { container } = render(
      <MultiSeriesChart
        series={[
          { key: "hr", label: "hr", points: [{ x: "2026-01-01", y: 5 }, { x: "2026-01-02", y: 8 }] },
          { key: "legal", label: "legal", points: [{ x: "2026-01-01", y: 2 }, { x: "2026-01-02", y: 3 }] },
        ]}
      />
    );
    const plot = container.querySelector(".cursor-crosshair") as HTMLElement;
    plot.getBoundingClientRect = () => ({ left: 0, right: 200, width: 200, top: 0, bottom: 100, height: 100, x: 0, y: 0, toJSON: () => {} });
    fireEvent.mouseMove(plot, { clientX: 199 });

    const tooltip = within(screen.getByTestId("chart-tooltip"));
    expect(tooltip.getByText("8")).toBeInTheDocument();
    expect(tooltip.getByText("3")).toBeInTheDocument();
  });

  it("formats tooltip and axis values with a percent suffix when unit is percent", () => {
    const { container } = render(
      <MultiSeriesChart
        unit="percent"
        series={[{ key: "hr", label: "hr", points: [{ x: "2026-01-01", y: 50 }] }]}
      />
    );
    const plot = container.querySelector(".cursor-crosshair") as HTMLElement;
    plot.getBoundingClientRect = () => ({ left: 0, right: 200, width: 200, top: 0, bottom: 100, height: 100, x: 0, y: 0, toJSON: () => {} });
    fireEvent.mouseMove(plot, { clientX: 0 });

    expect(screen.getAllByText("50%").length).toBeGreaterThan(0);
  });
});
