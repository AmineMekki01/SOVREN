import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import Modal from "./Modal";
import ViewportPopover from "./ViewportPopover";
import { useRef } from "react";
import { expectAccessible } from "@/test/axe";

function Harness() {
  const [open, setOpen] = useState(false);
  const [nested, setNested] = useState(false);
  const [popover, setPopover] = useState(false);
  const anchor = useRef<HTMLButtonElement>(null);
  return <><button onClick={() => setOpen(true)}>Open</button><button>Background action</button>
    <Modal open={open} title="Settings" onClose={() => setOpen(false)}>
      <input aria-label="Name" data-autofocus />
      <button onClick={() => setNested(true)}>Confirm</button>
      <button ref={anchor} onClick={() => setPopover(true)}>Choices</button>
      {popover && <ViewportPopover anchorRef={anchor} onClose={() => setPopover(false)}><button>Choice</button></ViewportPopover>}
      {nested && <Modal open title="Confirm settings" onClose={() => setNested(false)}><button>Keep</button></Modal>}
    </Modal>
  </>;
}

describe("Modal accessibility", () => {
  it("focuses a logical fallback when the confirmed action removes its opener", async () => {
    const user = userEvent.setup();
    function Deletion() {
      const [open, setOpen] = useState(false);
      const [deleted, setDeleted] = useState(false);
      const fallback = useRef<HTMLButtonElement>(null);
      return <>
        {!deleted && <button onClick={() => setOpen(true)}>Delete folder</button>}
        <button ref={fallback}>New chat</button>
        <Modal open={open} onClose={() => setOpen(false)} ariaLabel="Confirm deletion" fallbackFocusRef={fallback}>
          <button onClick={() => { setDeleted(true); setOpen(false); }}>Confirm delete</button>
        </Modal>
      </>;
    }
    render(<Deletion />);
    await user.click(screen.getByRole("button", { name: "Delete folder" }));
    await user.click(screen.getByRole("button", { name: "Confirm delete" }));
    expect(screen.getByRole("button", { name: "New chat" })).toHaveFocus();
  });
  it("sets initial focus, traps both tab directions, makes the background inert, and restores focus and scroll", async () => {
    const user = userEvent.setup();
    document.body.style.overflow = "scroll";
    const { container } = render(<Harness />);
    await user.click(screen.getByRole("button", { name: "Open" }));
    expect(screen.getByLabelText("Name")).toHaveFocus();
    expect(container).toHaveAttribute("inert");
    expect(document.body.style.overflow).toBe("hidden");
    screen.getByRole("button", { name: "Choices" }).focus();
    await user.tab();
    expect(screen.getByRole("button", { name: "actions.close" })).toHaveFocus();
    await user.tab({ shift: true });
    expect(screen.getByRole("button", { name: "Choices" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Open" })).toHaveFocus();
    expect(container).not.toHaveAttribute("inert");
    expect(document.body.style.overflow).toBe("scroll");
    document.body.style.overflow = "";
  });

  it("only closes the top dialog, then restores focus to the underlying dialog", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("button", { name: "Open" }));
    await user.click(screen.getByRole("button", { name: "Confirm" }));
    expect(screen.getByRole("dialog", { name: "Confirm settings" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Confirm settings" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Confirm" })).toHaveFocus();
    expect(document.body.style.overflow).toBe("hidden");
    await expectAccessible(screen.getByRole("dialog"));
  });

  it("allows Escape to dismiss a popover before the enclosing dialog", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("button", { name: "Open" }));
    await user.click(screen.getByRole("button", { name: "Choices" }));
    expect(screen.getByRole("button", { name: "Choice" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("button", { name: "Choice" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Settings" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choices" })).toHaveFocus();
  });

  it("keeps an empty dialog focusable and removes all locks on unmount", () => {
    const onClose = vi.fn();
    const { unmount, container } = render(<Modal open onClose={onClose} ariaLabel="Empty">{null}</Modal>);
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveFocus();
    fireEvent.keyDown(dialog, { key: "Tab" });
    expect(dialog).toHaveFocus();
    unmount();
    expect(container).not.toHaveAttribute("inert");
    expect(document.body.style.overflow).not.toBe("hidden");
  });
});
