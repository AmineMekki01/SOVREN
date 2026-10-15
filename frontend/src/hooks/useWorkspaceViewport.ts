import { useEffect, useRef } from "react";

/** Follow the visible viewport when a mobile keyboard reduces usable height. */
export function useWorkspaceViewport(active = true) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!active) return;
    const viewport = window.visualViewport;
    const update = () => {
      if (!ref.current) return;
      // Keep normal browser zoom behavior; only compensate keyboard/browser chrome.
      if (viewport && viewport.scale === 1) {
        ref.current.style.setProperty("--workspace-height", `${viewport.height}px`);
        ref.current.style.setProperty("--workspace-top", `${viewport.offsetTop}px`);
      } else {
        ref.current.style.removeProperty("--workspace-height");
        ref.current.style.removeProperty("--workspace-top");
      }
    };
    update();
    viewport?.addEventListener("resize", update);
    viewport?.addEventListener("scroll", update);
    return () => {
      viewport?.removeEventListener("resize", update);
      viewport?.removeEventListener("scroll", update);
    };
  }, [active]);
  return ref;
}
