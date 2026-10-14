import { forwardRef, useLayoutEffect, useRef, useState, type HTMLAttributes, type RefObject } from "react";
import { cn } from "./cn";

interface Props extends HTMLAttributes<HTMLDivElement> {
  anchorRef: RefObject<HTMLElement | null>;
  width?: number;
  align?: "start" | "end";
  preferAbove?: boolean;
}

/** Fixed positioning avoids scroll-container clipping and clamps all four edges. */
const ViewportPopover = forwardRef<HTMLDivElement, Props>(function ViewportPopover(
  { anchorRef, width = 288, align = "end", preferAbove = false, className, style, children, ...props }, forwardedRef,
) {
  const panel = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState({ left: 8, top: 8, width, maxHeight: window.innerHeight - 16 });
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
  return <div {...props} ref={(node) => {
    panel.current = node;
    if (typeof forwardedRef === "function") forwardedRef(node);
    else if (forwardedRef) forwardedRef.current = node;
  }} className={cn("fixed z-80 overflow-y-auto overscroll-contain", className)} style={{ ...style, ...position }}>{children}</div>;
});

export default ViewportPopover;
