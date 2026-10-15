import { afterEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useRef } from "react";
import ViewportPopover from "./ViewportPopover";

function Menu() {
  const anchor = useRef<HTMLButtonElement>(null);
  return <><button ref={anchor}>Menu</button><ViewportPopover anchorRef={anchor} width={320} role="menu"><button>Action</button></ViewportPopover></>;
}

describe("viewport-bounded menus", () => {
  afterEach(() => { vi.restoreAllMocks(); window.innerWidth = 1024; window.innerHeight = 768; });

  it("fits a 320-pixel viewport and moves above a trigger near the bottom", () => {
    window.innerWidth = 320; window.innerHeight = 568;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      return (this.tagName === "BUTTON" ? { left: 280, right: 312, top: 530, bottom: 562, height: 32 } : { height: 220 }) as DOMRect;
    });
    render(<Menu />);
    const menu = screen.getByRole("menu");
    expect(Number.parseFloat(menu.style.left)).toBeGreaterThanOrEqual(8);
    expect(Number.parseFloat(menu.style.left) + Number.parseFloat(menu.style.width)).toBeLessThanOrEqual(312);
    expect(Number.parseFloat(menu.style.top) + 220).toBeLessThanOrEqual(560);
    expect(Number.parseFloat(menu.style.top)).toBeLessThan(530);
    act(() => { window.innerWidth = 280; window.innerHeight = 300; fireEvent(window, new Event("resize")); });
    expect(Number.parseFloat(menu.style.width)).toBe(264);
    expect(Number.parseFloat(menu.style.top) + 220).toBeLessThanOrEqual(292);
  });

  it("anchors to the clicked row without scrolling it when keyboard focus enters the menu", () => {
    let scrolled = false;
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      return (this.tagName === "BUTTON" ? { left: 210, right: 242, top: scrolled ? -100 : 350, bottom: scrolled ? -68 : 382, height: 32 } : { height: 150 }) as DOMRect;
    });
    const focus = HTMLElement.prototype.focus;
    vi.spyOn(HTMLElement.prototype, "focus").mockImplementation(function (this: HTMLElement, options?: FocusOptions) {
      if (!options?.preventScroll) scrolled = true;
      focus.call(this, options);
    });
    function AnchoredMenu() {
      const anchor = useRef<HTMLButtonElement>(null);
      return <div style={{ transform: "translateX(0)", overflow: "auto" }}><button ref={anchor}>Options</button><ViewportPopover anchorRef={anchor} onClose={() => {}} role="menu" width={192}><button role="menuitem">Rename</button></ViewportPopover></div>;
    }
    render(<AnchoredMenu />);
    const menu = screen.getByRole("menu");
    expect(menu.parentElement).toBe(document.body);
    expect(menu.style.left).toBe("50px");
    expect(menu.style.top).toBe("386px");
    expect(scrolled).toBe(false);
  });
});
