import { Link, NavLink, useLocation } from "react-router-dom";

import LangSwitch from "@/components/LangSwitch";
import SovrenMark from "@/components/SovrenMark";
import ThemeToggle from "@/pages/public/ThemeToggle";
import { useLang } from "@/lib/i18n";
import { useAuth } from "@/stores/auth";
import ResponsiveNavigation, { NavigationTrigger, useNavigationDrawer } from "@/components/ui/ResponsiveNavigation";

/** The wordmark. */
export function Wordmark({ compact = false }: { compact?: boolean }) {
  const { t } = useLang();
  return (
    <Link
      to="/home"
      className="group inline-flex items-center gap-2.5 rounded leading-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand"
    >
      <SovrenMark className="h-8 w-8 shrink-0" />
      <span className="flex flex-col leading-none">
        <span className="font-display text-xl font-semibold tracking-tight text-primary transition-colors group-hover:text-brand">
          Sovren
        </span>
        {!compact && (
          <span className="sov-mark mt-1.5">{t({ fr: "Souveraineté · L3", en: "Sovereignty · L3" })}</span>
        )}
      </span>
    </Link>
  );
}

/**
 * Public navigation.
 */
export function MarketingNav() {
  const { t } = useLang();
  const user = useAuth((s) => s.user);
  const { pathname } = useLocation();
  const { desktop, open, setOpen } = useNavigationDrawer(pathname);

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `text-sm transition-colors rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand ${
      isActive ? "text-primary" : "sov-muted hover:text-primary"
    }`;

  return (
    <header
      className="sticky top-0 z-40 border-b bg-card sov-border"
    >
      <nav className="mx-auto flex min-w-0 max-w-6xl items-center gap-2 px-4 py-3 sm:gap-4 sm:px-6 sm:py-4">
        <Wordmark compact />

        <ResponsiveNavigation id="public-navigation" label={t({ fr: "Navigation", en: "Navigation" })}
          desktop={desktop} open={open} onClose={() => setOpen(false)} className="lg:ml-auto lg:border-0">
        <div className="flex min-h-0 flex-col gap-5 overflow-y-auto p-5 lg:flex-row lg:items-center lg:gap-6 lg:overflow-visible lg:p-0">
          <NavLink to="/home" end className={linkClass}>
            {t({ fr: "Accueil", en: "Home" })}
          </NavLink>
          <NavLink to="/about" className={linkClass}>
            {t({ fr: "Notre position", en: "Our position" })}
          </NavLink>
          <NavLink to="/pricing" className={linkClass}>
            {t({ fr: "Tarifs", en: "Pricing" })}
          </NavLink>

          <span className="hidden h-4 w-px lg:block" style={{ background: "var(--sov-line)" }} />

          <LangSwitch />
          <ThemeToggle />
        </div>
        </ResponsiveNavigation>
        <div className="ml-auto flex shrink-0 items-center gap-1 lg:ml-0">
          <NavLink
            to={user ? "/" : "/login"}
            className={({ isActive }) =>
              `whitespace-nowrap rounded-full px-3 py-2 text-sm transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
                isActive
                  ? "bg-ink text-white"
                  : "sov-card text-primary hover:border-brand-border hover:bg-brand-soft"
              }`
            }
          >
            {user ? t({ fr: "Application", en: "Open app" }) : t({ fr: "Se connecter", en: "Sign in" })}
          </NavLink>
          <NavigationTrigger id="public-navigation" open={open} onClick={() => setOpen(true)} />
        </div>
      </nav>
    </header>
  );
}

export function MarketingFooter() {
  const { t } = useLang();
  const user = useAuth((s) => s.user);
  return (
    <footer className="sov-rule mt-4">
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-6 py-12 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <Wordmark />
          <p className="sov-muted mt-4 max-w-sm text-sm leading-relaxed">
            {t({
              fr: "Agents IA pour les entreprises européennes. Hébergé en France.",
              en: "AI agents for European companies. Hosted in France.",
            })}
          </p>
        </div>
        <div className="flex flex-col gap-3 sm:items-end">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
            <Link to="/about" className="sov-muted text-sm transition-colors hover:text-primary">
              {t({ fr: "Notre position", en: "Our position" })}
            </Link>
            <Link to="/pricing" className="sov-muted text-sm transition-colors hover:text-primary">
              {t({ fr: "Tarifs", en: "Pricing" })}
            </Link>
            <Link to={user ? "/" : "/login"} className="sov-muted text-sm transition-colors hover:text-primary">
              {user ? t({ fr: "Ouvrir l'application", en: "Open app" }) : t({ fr: "Se connecter", en: "Sign in" })}
            </Link>
          </div>
          <span className="sov-mark">{t({ fr: "France · Union européenne", en: "France · European Union" })}</span>
          <span className="sov-mark opacity-60">© {new Date().getFullYear()} Sovren</span>
        </div>
      </div>
    </footer>
  );
}

export default function MarketingLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="sov-page min-h-dvh min-w-0">
      <MarketingNav />
      <main className="min-w-0">{children}</main>
      <MarketingFooter />
    </div>
  );
}
