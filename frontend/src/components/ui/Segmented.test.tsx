import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import Segmented from "./Segmented";
import userEvent from "@testing-library/user-event";
import { expectAccessible } from "@/test/axe";

const options = [
  { label: "Auto", value: "auto" },
  { label: "Quick", value: "quick" },
  { label: "Deep", value: "deep" },
];

describe("Segmented", () => {
  it("marks the active option as pressed", () => {
    render(<Segmented options={options} value="quick" onChange={() => {}} />);

    expect(screen.getByRole("button", { name: "Quick" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Auto" })).toHaveAttribute("aria-pressed", "false");
  });

  it("calls onChange when a segment is clicked", () => {
    const onChange = vi.fn();
    render(<Segmented options={options} value="auto" onChange={onChange} />);

    fireEvent.click(screen.getByRole("button", { name: "Deep" }));

    expect(onChange).toHaveBeenCalledWith("deep");
  });

  it("supports a bounded mobile listbox with arrows, selection, Escape and focus restoration", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Segmented options={options} value="auto" onChange={onChange} aria-label="Retrieval depth" />);
    const trigger = screen.getByRole("button", { name: "Retrieval depth: Auto" });
    await user.click(trigger);
    expect(screen.getByRole("option", { name: "Auto" })).toHaveFocus();
    await user.keyboard("{End}{Enter}");
    expect(onChange).toHaveBeenCalledWith("deep");
    expect(trigger).toHaveFocus();
    await user.click(trigger);
    await expectAccessible(screen.getByRole("listbox"));
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });
});
