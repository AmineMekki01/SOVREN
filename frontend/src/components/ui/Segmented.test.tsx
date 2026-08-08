import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import Segmented from "./Segmented";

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

  it("calls onChange when the collapsed select changes", () => {
    const onChange = vi.fn();
    render(<Segmented options={options} value="auto" onChange={onChange} aria-label="Retrieval depth" />);

    fireEvent.change(screen.getByRole("combobox", { name: "Retrieval depth" }), { target: { value: "deep" } });

    expect(onChange).toHaveBeenCalledWith("deep");
  });
});
