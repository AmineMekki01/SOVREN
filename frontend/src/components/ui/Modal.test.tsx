import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import Modal from "./Modal";

describe("Modal", () => {
  it("renders nothing when closed", () => {
    render(
      <Modal open={false} onClose={() => {}}>
        Body
      </Modal>
    );

    expect(screen.queryByText("Body")).not.toBeInTheDocument();
  });

  it("renders its content and title when open", () => {
    render(
      <Modal open onClose={() => {}} title="Delete agent">
        Are you sure?
      </Modal>
    );

    expect(screen.getByText("Delete agent")).toBeInTheDocument();
    expect(screen.getByText("Are you sure?")).toBeInTheDocument();
  });

  it("calls onClose when the backdrop is clicked", () => {
    const onClose = vi.fn();
    render(
      <Modal open onClose={onClose} title="Delete agent">
        Are you sure?
      </Modal>
    );

    fireEvent.click(screen.getByRole("dialog").parentElement!);

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not call onClose when the dialog body is clicked", () => {
    const onClose = vi.fn();
    render(
      <Modal open onClose={onClose} title="Delete agent">
        Are you sure?
      </Modal>
    );

    fireEvent.click(screen.getByRole("dialog"));

    expect(onClose).not.toHaveBeenCalled();
  });

  it("calls onClose on Escape", () => {
    const onClose = vi.fn();
    render(
      <Modal open onClose={onClose} title="Delete agent">
        Are you sure?
      </Modal>
    );

    fireEvent.keyDown(window, { key: "Escape" });

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("uses ariaLabel for the dialog's accessible name when there is no title", () => {
    render(
      <Modal open onClose={() => {}} ariaLabel="Custom header modal">
        Body
      </Modal>
    );

    expect(screen.getByRole("dialog")).toHaveAccessibleName("Custom header modal");
  });

  it("applies overlayClassName to the backdrop", () => {
    render(
      <Modal open onClose={() => {}} overlayClassName="z-[60]">
        Body
      </Modal>
    );

    expect(screen.getByRole("dialog").parentElement).toHaveClass("z-[60]");
  });
});
