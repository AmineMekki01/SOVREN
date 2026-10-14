import ViewportPopover from "./ui/ViewportPopover";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { Info, LogOut, Moon, Settings, Sun } from "lucide-react";

import AccountSettingsModal from "@/components/AccountSettingsModal";
import LangSwitch from "@/components/LangSwitch";
import { useAuth } from "@/stores/auth";
import { useTheme } from "@/stores/theme";

const VARIANTS = {
  brand: {
    avatar: "bg-avatar-soft text-brand ring-1 ring-brand/10",
  },
  platform: {
    avatar: "bg-gradient-to-br from-amber-500/20 to-orange-500/20 text-amber-500 ring-1 ring-white/5",
  },
};

interface AccountMenuProps {
  variant?: keyof typeof VARIANTS;
  /** Avatar-only trigger with no email/role text, for a horizontal top bar instead of a sidebar footer. */
  compact?: boolean;
}

/**
 * The one profile menu: theme, language, account settings, logout. Used
 * identically by the chat sidebar, the admin panel, and the platform
 * console, so these four things never drift apart between roles again.
 */
export default function AccountMenu({ variant = "brand", compact = false }: AccountMenuProps) {
  const { t } = useTranslation();
  const auth = useAuth();
  const { theme, toggle: toggleTheme } = useTheme();
  const [menuOpen, setMenuOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const colors = VARIANTS[variant];

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  return (
    <div ref={menuRef} className={compact ? "relative" : "relative border-t border-line"}>
      <button
        ref={triggerRef}
        aria-expanded={menuOpen}
        aria-label={t("accountSettings.title")}
        onClick={() => setMenuOpen((v) => !v)}
        className={
          compact
            ? "flex items-center transition"
            : "flex w-full items-center gap-2.5 px-4 py-3 text-left transition hover:bg-hover"
        }
      >
        <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold uppercase ${colors.avatar}`}>
          {auth.user?.email[0] ?? "?"}
        </div>
        {!compact && (
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-medium text-secondary">{auth.user?.email}</p>
            <p className="text-[10px] uppercase tracking-wide text-tertiary">{auth.user?.role}</p>
          </div>
        )}
      </button>
      {menuOpen && (
        <ViewportPopover anchorRef={triggerRef} width={240} preferAbove={!compact} className="rounded-xl border border-line bg-popover py-1 shadow-lg">
          <button
            onClick={() => {
              toggleTheme();
              setMenuOpen(false);
            }}
            className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
          >
            {theme === "dark" ? (
              <Sun className="h-3.5 w-3.5 text-tertiary" />
            ) : (
              <Moon className="h-3.5 w-3.5 text-tertiary" />
            )}
            {theme === "dark" ? t("theme.lightMode") : t("theme.darkMode")}
          </button>
          <div className="flex items-center justify-between px-3 py-2 text-xs text-secondary">
            <span>{t("adminNav.language")}</span>
            <LangSwitch onChange={(lang) => auth.updatePreferredLanguage(lang)} />
          </div>
          <button
            onClick={() => {
              setSettingsOpen(true);
              setMenuOpen(false);
            }}
            className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
          >
            <Settings className="h-3.5 w-3.5 text-tertiary" />
            {t("accountSettings.title")}
          </button>
          <Link
            to="/home"
            onClick={() => setMenuOpen(false)}
            className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
          >
            <Info className="h-3.5 w-3.5 text-tertiary" />
            {t("actions.aboutSovren")}
          </Link>
          <div className="my-1 h-px bg-line" />
          <button
            onClick={auth.logout}
            className="flex w-full items-center gap-2.5 px-3 py-2 text-left text-xs text-danger hover:bg-danger-soft"
          >
            <LogOut className="h-3.5 w-3.5" />
            {t("actions.logout")}
          </button>
        </ViewportPopover>
      )}
      {settingsOpen && (
        <AccountSettingsModal
          onClose={() => setSettingsOpen(false)}
          onDataCleared={() => {
            window.location.reload();
          }}
        />
      )}
    </div>
  );
}
