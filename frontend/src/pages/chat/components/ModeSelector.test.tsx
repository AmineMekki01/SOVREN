import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ModeSelector from "./ModeSelector";

describe("ModeSelector", () => {
  it("shows all four modes at once and marks the selected one", () => {
    render(<ModeSelector selected="quick" onSelect={vi.fn()} />);

    expect(screen.getByRole("button", { name: "chat.modes.autoLabel" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "chat.modes.quickLabel" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "chat.modes.midLabel" })).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByRole("button", { name: "chat.modes.deepLabel" })).toBeInTheDocument();
  });

  it("clicking a mode calls onSelect with that mode", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<ModeSelector selected="auto" onSelect={onSelect} />);

    await user.click(screen.getByRole("button", { name: "chat.modes.deepLabel" }));

    expect(onSelect).toHaveBeenCalledWith("deep");
  });
});
