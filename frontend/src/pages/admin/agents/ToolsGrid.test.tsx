import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ToolsGrid from "./ToolsGrid";

describe("ToolsGrid", () => {
  it("renders every available tool with its toggle off by default", () => {
    render(
      <ToolsGrid selectedTools={[]} values={{}} onToggle={vi.fn()} onValueChange={vi.fn()} />
    );

    expect(screen.getByText("tools.webSearch.label")).toBeInTheDocument();
    expect(screen.getByText("tools.createJiraTicket.label")).toBeInTheDocument();
    expect(screen.getAllByRole("switch").every((el) => el.getAttribute("aria-checked") === "false")).toBe(true);
  });

  it("marks a selected tool's switch as checked", () => {
    render(
      <ToolsGrid selectedTools={["web_search"]} values={{}} onToggle={vi.fn()} onValueChange={vi.fn()} />
    );

    const switches = screen.getAllByRole("switch");
    const webSearchSwitch = switches[0];
    expect(webSearchSwitch).toHaveAttribute("aria-checked", "true");
  });

  it("clicking a toggle calls onToggle with that tool's key", async () => {
    const user = userEvent.setup();
    const onToggle = vi.fn();
    render(
      <ToolsGrid selectedTools={[]} values={{}} onToggle={onToggle} onValueChange={vi.fn()} />
    );

    await user.click(screen.getAllByRole("switch")[0]);

    expect(onToggle).toHaveBeenCalledWith("web_search");
  });

  it("shows the config input only for an enabled tool that has one, and reports its value", () => {
    render(
      <ToolsGrid
        selectedTools={["web_search"]}
        values={{ web_search_max_results: 8 }}
        onToggle={vi.fn()}
        onValueChange={vi.fn()}
      />
    );

    expect(screen.getByDisplayValue("8")).toBeInTheDocument();
  });

  it("changing the config value clamps to the field's min/max and calls onValueChange", () => {
    const onValueChange = vi.fn();
    render(
      <ToolsGrid
        selectedTools={["web_search"]}
        values={{ web_search_max_results: 5 }}
        onToggle={vi.fn()}
        onValueChange={onValueChange}
      />
    );

    fireEvent.change(screen.getByDisplayValue("5"), { target: { value: "999" } });

    expect(onValueChange).toHaveBeenLastCalledWith("web_search_max_results", 20);
  });
});
