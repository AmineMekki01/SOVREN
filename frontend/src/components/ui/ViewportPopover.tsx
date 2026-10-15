import { forwardRef, useLayoutEffect, useRef, useState, type HTMLAttributes, type RefObject } from "react";
import { cn } from "./cn";
import { dialogTabStops } from "./Modal";
import { createPortal } from "react-dom";

interface Props extends HTMLAttributes<HTMLDivElement> {
  anchorRef: RefObject<HTMLElement | null>;
  width?: number;
  align?: "start" | "end";
  preferAbove?: boolean;
  onClose?: () => void;
}

/** Fixed positioning avoids scroll-container clipping and clamps all four edges. */
const ViewportPopover = forwardRef<HTMLDivElement, Props>(function ViewportPopover(
  { anchorRef, width = 288, align = "end", preferAbove = false, className, style, children, onClose, onKeyDown, ...props }, forwardedRef,
) {
  const panel = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 8, top: 8, width, maxHeight: window.innerHeight - 16 });
  const close = useRef(onClose);
  close.current = onClose;
  useLayoutEffect(() => {
    if (!close.current || !panel.current) return;
    (panel.current.querySelector<HTMLElement>('[aria-selected="true"]') ?? dialogTabStops(panel.current)[0] ?? panel.current).focus({ preventScroll: true });
    const outsideFocus = (event: FocusEvent) => {
      if (!panel.current?.contains(event.target as Node) && event.target !== anchorRef.current) close.current?.();
    };
    document.addEventListener("focusin", outsideFocus);
    const outsidePointer = (event: MouseEvent) => {
      if (!panel.current?.contains(event.target as Node) && !anchorRef.current?.contains(event.target as Node)) close.current?.();
    };
    document.addEventListener("mousedown", outsidePointer);
    const element = panel.current;
    return () => {
      document.removeEventListener("focusin", outsideFocus);
      document.removeEventListener("mousedown", outsidePointer);
      if (element.contains(document.activeElement)) anchorRef.current?.focus();
    };
  }, [anchorRef]);
  useLayoutEffect(() => {
    const update = () => {
      if (!anchorRef.current || !panel.current) return;
      const viewport = window.visualViewport;
      const viewportTop = viewport?.offsetTop ?? 0;
      const viewportLeft = viewport?.offsetLeft ?? 0;
      const viewportWidth = viewport?.width ?? window.innerWidth;
      const viewportHeight = viewport?.height ?? window.innerHeight;
      const anchor = anchorRef.current.getBoundingClientRect();
      const actualWidth = Math.min(width, Math.max(0, viewportWidth - 16));
      const maxHeight = Math.max(0, viewportHeight - 16);
      const height = Math.min(panel.current.getBoundingClientRect().height, maxHeight);
      const below = anchor.bottom + 4;
      const above = anchor.top - height - 4;
      const top = (preferAbove || below + height > viewportTop + viewportHeight - 8) && above >= viewportTop + 8 ? above : below;
      const next = {
        left: Math.max(viewportLeft + 8, Math.min(align === "end" ? anchor.right - actualWidth : anchor.left, viewportLeft + viewportWidth - actualWidth - 8)),
        top: Math.max(viewportTop + 8, Math.min(top, viewportTop + viewportHeight - height - 8)),
        width: actualWidth, maxHeight,
      };
      setPosition((previous) => Object.keys(next).every((key) => next[key as keyof typeof next] === previous[key as keyof typeof next]) ? previous : next);
    };
    update();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(update);
    if (panel.current) observer?.observe(panel.current);
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    window.visualViewport?.addEventListener("resize", update);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", update);
      window.removeEventListener("scroll", update, true);
      window.visualViewport?.removeEventListener("resize", update);
    };
  }, [anchorRef, width, align, preferAbove]);
  return createPortal(<div {...props} data-viewport-popover tabIndex={-1} onKeyDown={(event) => {
    onKeyDown?.(event);
    if (event.defaultPrevented || !onClose) return;
    if (event.key === "Escape") {
      event.preventDefault(); event.stopPropagation();
      onClose(); anchorRef.current?.focus();
      return;
    }
    if ((event.target as HTMLElement).matches("input, textarea, select")) return;
    const options = Array.from(panel.current!.querySelectorAll<HTMLElement>('[role="menuitem"]:not([disabled]), [role="option"]:not([disabled])'));
    const stops = options.length ? options : dialogTabStops(panel.current!);
    const index = stops.indexOf(document.activeElement as HTMLElement);
    const next = event.key === "ArrowDown" ? (index + 1) % stops.length
      : event.key === "ArrowUp" ? (index - 1 + stops.length) % stops.length
      : event.key === "Home" ? 0 : event.key === "End" ? stops.length - 1 : -1;
    if (next >= 0) { event.preventDefault(); stops[next]?.focus(); }
    if (event.key === "Tab" && (options.length || event.shiftKey && index === 0 || !event.shiftKey && index === stops.length - 1)) {
      // Resume normal document tab order at the trigger, rather than trapping a nonmodal popover.
      onClose(); anchorRef.current?.focus();
      if (event.shiftKey) event.preventDefault();
    }
  }} ref={(node) => {
    panel.current = node;
    if (typeof forwardedRef === "function") forwardedRef(node);
    else if (forwardedRef) forwardedRef.current = node;
  }} className={cn("fixed z-80 overflow-y-auto overscroll-contain", className)} style={{ ...style, ...position }}>{children}</div>,
  // Escape transformed/scrolling rows, while keeping a modal's popovers inside its focus/inert boundary.
  anchorRef.current?.closest('[role="dialog"][aria-modal="true"]') ?? document.body);
});

export default ViewportPopover;
