import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Menu, X } from "lucide-react";
import { cn } from "./cn";

const DESKTOP_QUERY = "(min-width: 1024px)";

export function useDesktopLayout() {
  const [desktop, setDesktop] = useState(() => window.matchMedia?.(DESKTOP_QUERY).matches ?? window.innerWidth >= 1024);
  useEffect(() => {
    const media = window.matchMedia?.(DESKTOP_QUERY);
    const update = () => setDesktop(media?.matches ?? window.innerWidth >= 1024);
    media?.addEventListener?.("change", update);
    window.addEventListener("resize", update);
    return () => {
      media?.removeEventListener?.("change", update);
      window.removeEventListener("resize", update);
    };
  }, []);
  return desktop;
}

export function useNavigationDrawer(routeKey: string) {
  const desktop = useDesktopLayout();
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); }, [routeKey, desktop]);
  return { desktop, open, setOpen };
}

interface NavigationProps {
  id: string;
  label: string;
  open: boolean;
  desktop: boolean;
  onClose: () => void;
  className?: string;
  side?: "left" | "right";
  children: ReactNode;
}

/** One mounted navigation tree: an aside on desktop, a modal drawer on mobile. */
export default function ResponsiveNavigation({ id, label, open, desktop, onClose, className, side = "left", children }: NavigationProps) {
  const { t } = useTranslation();
  const ref = useRef<HTMLElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const modal = open && !desktop;

  useEffect(() => {
    const drawer = ref.current;
    if (!modal || !drawer) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const siblings = Array.from(drawer.parentElement?.children ?? [])
      .filter((node): node is HTMLElement => node instanceof HTMLElement && node !== drawer && !node.hasAttribute("data-navigation-overlay"));
    const inertStates = siblings.map((node) => [node, node.hasAttribute("inert")] as const);
    siblings.forEach((node) => { node.setAttribute("inert", ""); });
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    drawer.querySelector<HTMLButtonElement>("button")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      // A nested account/share dialog owns its own Escape and focus handling.
      if (drawer.querySelector('[role="dialog"][aria-modal="true"]')) return;
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
      }
      if (event.key !== "Tab") return;
      const controls = Array.from(drawer.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex="0"]'))
        .filter((node) => !node.closest('[hidden], [inert]') && getComputedStyle(node).display !== "none");
      const first = controls[0];
      const last = controls.at(-1);
      if (event.shiftKey && (document.activeElement === first || document.activeElement === drawer)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      inertStates.forEach(([node, inert]) => { node.toggleAttribute("inert", inert); });
      document.body.style.overflow = overflow;
      if (previousFocus?.isConnected) previousFocus.focus();
    };
  }, [modal]);

  return <>
    {modal && <button type="button" data-navigation-overlay aria-label={t("navigation.closeMenu")} tabIndex={-1}
      className="fixed inset-0 z-50 bg-black/50 lg:hidden" onClick={onClose} />}
    <aside id={id} ref={ref} role={modal ? "dialog" : undefined} aria-modal={modal || undefined} aria-label={label}
      hidden={!desktop && !open}
      inert={!desktop && !open}
      className={cn("min-h-0 shrink-0 flex-col border-r border-line bg-card lg:relative lg:flex lg:h-full lg:max-w-none",
        modal ? "fixed inset-y-0 z-60 flex w-72 max-w-[calc(100vw-2rem)]" : "hidden",
        modal && (side === "right" ? "right-0" : "left-0"),
        className)}
      onClick={(event) => { if (!desktop && (event.target as Element).closest("a[href]")) onClose(); }}>
      <div className="flex shrink-0 items-center justify-between border-b border-line px-3 pt-[env(safe-area-inset-top)] lg:hidden">
        <span className="min-w-0 truncate text-sm font-semibold">{label}</span>
        <button type="button" onClick={onClose} aria-label={t("navigation.closeMenu")} className="flex h-11 w-11 shrink-0 items-center justify-center text-secondary"><X className="h-5 w-5" /></button>
      </div>
      {children}
    </aside>
  </>;
}

export function NavigationTrigger({ id, open, onClick }: { id: string; open: boolean; onClick: () => void }) {
  const { t } = useTranslation();
  return <button type="button" aria-label={t("navigation.openMenu")} aria-controls={id} aria-expanded={open}
    onClick={onClick} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg text-secondary hover:bg-hover lg:hidden">
    <Menu className="h-5 w-5" />
  </button>;
}
