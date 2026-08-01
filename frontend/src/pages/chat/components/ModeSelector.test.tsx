import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ModeSelector from "./ModeSelector";

describe("ModeSelector", () => {
  it("renders the current mode's label on the closed trigger button", () => {
    render(<ModeSelector selected="quick" onSelect={vi.fn()} />);
    expect(screen.getByText("chat.modes.quickLabel")).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("clicking the trigger reveals the other mode options", async () => {
    const user = userEvent.setup();
    render(<ModeSelector selected="auto" onSelect={vi.fn()} />);

    await user.click(screen.getByRole("button"));

    expect(screen.getByText("chat.modes.quickLabel")).toBeInTheDocument();
    expect(screen.getByText("chat.modes.midLabel")).toBeInTheDocument();
    expect(screen.getByText("chat.modes.deepLabel")).toBeInTheDocument();
  });

  it("selecting an option calls onSelect with that mode and closes the dropdown", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<ModeSelector selected="auto" onSelect={onSelect} />);

    await user.click(screen.getByRole("button"));
    await user.click(screen.getByRole("button", { name: /deepLabel/i }));

    expect(onSelect).toHaveBeenCalledWith("deep");
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("clicking outside the component closes the dropdown without calling onSelect", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<ModeSelector selected="auto" onSelect={onSelect} />);

    await user.click(screen.getByRole("button"));
    expect(screen.getAllByRole("button")).toHaveLength(5);

    await user.click(document.body);

    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(onSelect).not.toHaveBeenCalled();
  });
});
