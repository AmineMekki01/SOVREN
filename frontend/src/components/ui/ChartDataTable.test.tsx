import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import ChartDataTable, { plotlyTableRows } from "./ChartDataTable";
import MultiSeriesChart from "@/pages/admin/analytics/MultiSeriesChart";
import UsageBarChart from "@/pages/platform/usage/UsageBarChart";
import { expectAccessible } from "@/test/axe";

describe("Chart accessibility", () => {
  it("exposes chart values as a named table through a keyboard disclosure", async () => {
    const user = userEvent.setup();
    const { container } = render(<ChartDataTable caption="Monthly sales" columns={["Month", "Sales"]} rows={[["January", 120], ["February", 0]]} />);
    await user.tab();
    expect(screen.getByText("a11y.viewChartData")).toHaveFocus();
    await user.click(screen.getByText("a11y.viewChartData"));
    expect(await screen.findByRole("table", { name: "Monthly sales" })).toBeInTheDocument();
    expect(screen.getByText("120")).toBeInTheDocument();
    expect(screen.getByText("0")).toBeInTheDocument();
    await expectAccessible(container);
  });
  it("lets a keyboard user explore line chart tooltip values", () => {
    render(<MultiSeriesChart series={[{ key: "sales", label: "Sales", points: [{ x: "2026-01-01", y: 20 }, { x: "2026-01-02", y: 30 }] }]} />);
    const plot = screen.getByRole("group", { name: "a11y.chartKeyboard" });
    plot.focus();
    fireEvent.keyDown(plot, { key: "ArrowRight" });
    expect(screen.getByTestId("chart-tooltip")).toHaveTextContent("30");
    fireEvent.keyDown(plot, { key: "Home" });
    expect(screen.getByTestId("chart-tooltip")).toHaveTextContent("20");
  });
  it("names every platform usage bar with its value", async () => {
    const { container } = render(<UsageBarChart metric="tokens" data={[{ date: "2026-01-01", total_tokens: 120, total_cost_usd: 0.012 } as never]} />);
    expect(screen.getByRole("img", { name: /120/ })).toHaveAttribute("tabindex", "0");
    await expectAccessible(container);
  });
  it("preserves all raw series values including zero, negatives, labels and matrix cells", () => {
    expect(plotlyTableRows([{ name: "Sales", x: ["Jan", "Feb"], y: [0, -12] }, { name: "Heatmap", z: [[1, 2], [3, 4]] }])).toEqual([
      ["Sales", 1, "x: Jan; y: 0"], ["Sales", 2, "x: Feb; y: -12"],
      ["Heatmap", 1, "z: [1,2]"], ["Heatmap", 2, "z: [3,4]"],
    ]);
  });
});
