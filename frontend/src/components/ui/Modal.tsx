import { createContext, useContext, useId, useLayoutEffect, useRef, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useWorkspaceViewport } from "@/hooks/useWorkspaceViewport";
import { X } from "lucide-react";
import { cn } from "./cn";
import { useTranslation } from "react-i18next";

interface ModalProps {
  open: boolean;
  size?: "default" | "wide";
  onClose: () => void;
  title?: string;
  ariaLabel?: string;
  descriptionId?: string;
  children: ReactNode;
  className?: string;
  overlayClassName?: string;
  initialFocusRef?: RefObject<HTMLElement | null>;
  fallbackFocusRef?: RefObject<HTMLElement | null>;
}

const ModalDepth = createContext(0);
const focusable = 'button:not([disabled]), a[href], input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"]), summary';
const layers: { element: HTMLElement; depth: number }[] = [];
const inertBefore = new Map<HTMLElement, boolean>();
let bodyOverflow = "";
let observer: MutationObserver | undefined;
const topLayer = () => layers[layers.length - 1]?.element;

function syncBackground() {
  for (const [element, wasInert] of inertBefore) element.toggleAttribute("inert", wasInert);
  const top = topLayer();
  if (!top) { inertBefore.clear(); return; }
  for (const element of Array.from(document.body.children)) {
    if (!(element instanceof HTMLElement) || element === top) continue;
    if (!inertBefore.has(element)) inertBefore.set(element, element.hasAttribute("inert"));
    element.setAttribute("inert", "");
  }
}

export function dialogTabStops(element: HTMLElement): HTMLElement[] {
  return Array.from(element.querySelectorAll<HTMLElement>(focusable)).filter((node) =>
    node.tabIndex >= 0 && !node.closest('[hidden], [inert], [aria-hidden="true"]') &&
    !node.matches(":disabled") && isVisible(node),
  );
}

function isVisible(node: HTMLElement): boolean {
  for (let current: HTMLElement | null = node; current; current = current.parentElement) {
    const style = getComputedStyle(current);
    if (style.display === "none" || style.visibility === "hidden") return false;
  }
  return true;
}

/** Portalled dialogs share background/scroll locking; only the top dialog handles focus and Escape. */
export default function Modal({ open, size = "default", onClose, title, ariaLabel, descriptionId, children, className, overlayClassName, initialFocusRef, fallbackFocusRef }: ModalProps) {
  const { t } = useTranslation();
  const depth = useContext(ModalDepth);
  const titleId = useId();
  const overlay = useWorkspaceViewport(open);
  const dialog = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  // Capture before a descendant's autoFocus runs during commit.
  const returnFocus = useRef(document.activeElement as HTMLElement | null);
  const wasOpen = useRef(false);
  if (open && !wasOpen.current) returnFocus.current = document.activeElement as HTMLElement | null;
  wasOpen.current = open;
  const lastFocus = useRef<HTMLElement | null>(null);

  useLayoutEffect(() => {
    if (!open || !overlay.current || !dialog.current) return;
    const layer = { element: overlay.current, depth };
    if (layers.length === 0) {
      bodyOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      observer = new MutationObserver(syncBackground);
      observer.observe(document.body, { childList: true });
    }
    layers.push(layer);
    layers.sort((a, b) => a.depth - b.depth);
    syncBackground();
    const ownsFocus = () => topLayer() === layer.element;
    const focusInside = () => {
      const target = initialFocusRef?.current ?? dialog.current?.querySelector<HTMLElement>('[autofocus], [data-autofocus]') ?? dialogTabStops(dialog.current!)[0] ?? dialog.current;
      target?.focus();
    };
    if (ownsFocus() && !dialog.current.contains(document.activeElement)) focusInside();
    function onFocus(event: FocusEvent) {
      if (!ownsFocus()) return;
      if (dialog.current?.contains(event.target as Node)) lastFocus.current = event.target as HTMLElement;
      else if (lastFocus.current?.isConnected) lastFocus.current.focus();
      else focusInside();
    }
    function onKey(event: KeyboardEvent) {
      if (!ownsFocus()) return;
      if (event.key === "Escape") {
        if ((event.target as HTMLElement)?.closest?.("[data-viewport-popover]")) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        close.current();
      } else if (event.key === "Tab") {
        const stops = dialogTabStops(dialog.current!);
        const first = stops[0];
        const last = stops[stops.length - 1];
        if (!first || !dialog.current?.contains(document.activeElement) ||
          (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) ||
          (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current))) {
          event.preventDefault();
          (event.shiftKey ? last ?? dialog.current : first ?? dialog.current)?.focus();
        }
      }
    }
    document.addEventListener("focusin", onFocus);
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("focusin", onFocus);
      window.removeEventListener("keydown", onKey, true);
      const wasTop = ownsFocus();
      layers.splice(layers.indexOf(layer), 1);
      if (layers.length === 0) {
        observer?.disconnect();
        document.body.style.overflow = bodyOverflow;
      }
      syncBackground();
      if (wasTop) {
        const original = returnFocus.current;
        const target = original?.isConnected ? original : fallbackFocusRef?.current;
        if (target?.isConnected && !target.closest("[inert]")) target.focus();
        else topLayer()?.querySelector<HTMLElement>('[role="dialog"]')?.focus();
      }
    };
  }, [open, depth, initialFocusRef, fallbackFocusRef]);

  if (!open) return null;
  return createPortal(
    <ModalDepth.Provider value={depth + 1}>
      <div ref={overlay}
        className={cn("viewport-overlay fixed inset-0 z-70 flex items-center justify-center overflow-y-auto bg-black/50 p-3 sm:p-4", overlayClassName)}
        style={{ zIndex: 1000 + depth * 10 }}
        onClick={(event) => { if (event.target === event.currentTarget && topLayer() === event.currentTarget) close.current(); }}>
        <div ref={dialog} tabIndex={-1}
          className={cn("viewport-dialog min-w-0 w-full overflow-y-auto rounded-2xl border border-line bg-card shadow-2xl", size === "wide" ? "max-w-[1600px]" : "max-w-lg", className)}
          role="dialog" aria-modal="true" aria-labelledby={title ? titleId : undefined}
          aria-describedby={descriptionId}
          aria-label={title ? undefined : ariaLabel ?? t("a11y.dialog")}>
          {title && <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
            <h2 id={titleId} className="text-sm font-semibold text-primary">{title}</h2>
            <button type="button" onClick={onClose} className="p-1 text-tertiary transition hover:bg-hover hover:text-secondary" aria-label={t("actions.close")}><X className="h-4 w-4" /></button>
          </div>}
          {children}
        </div>
      </div>
    </ModalDepth.Provider>, document.body,
  );
}
