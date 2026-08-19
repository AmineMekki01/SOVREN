import { Link, NavLink } from "react-router-dom";

import LangSwitch from "@/components/LangSwitch";
import SovrenMark from "@/components/SovrenMark";
import ThemeToggle from "@/pages/public/ThemeToggle";
import { useLang } from "@/lib/i18n";
import { useAuth } from "@/stores/auth";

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
        <span className="font-display text-2xl tracking-tight text-primary transition-colors group-hover:text-brand">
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

  const linkClass = ({ isActive }: { isActive: boolean }) =>
    `text-sm transition-colors rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand ${
      isActive ? "text-primary" : "sov-muted hover:text-primary"
    }`;

  return (
    <header
      className="sticky top-0 z-40 border-b sov-border"
      style={{ background: "color-mix(in srgb, var(--sov-paper) 85%, transparent)", backdropFilter: "blur(12px)" }}
    >
      <nav className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-6 py-4">
        <Wordmark compact />

        <div className="flex items-center gap-4 sm:gap-6">
          <NavLink to="/home" end className={linkClass}>
            {t({ fr: "Accueil", en: "Home" })}
          </NavLink>
          <NavLink to="/about" className={linkClass}>
            {t({ fr: "Notre position", en: "Our position" })}
          </NavLink>
          <NavLink to="/pricing" className={linkClass}>
            {t({ fr: "Tarifs", en: "Pricing" })}
          </NavLink>

          <span className="hidden h-4 w-px sm:block" style={{ background: "var(--sov-line)" }} />

          <LangSwitch />
          <ThemeToggle />

          <NavLink
            to={user ? "/" : "/login"}
            className={({ isActive }) =>
              `rounded-full px-4 py-1.5 text-sm transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
                isActive
                  ? "bg-brand text-white"
                  : "sov-card text-primary hover:border-brand-border hover:bg-brand-soft"
              }`
            }
          >
            {user ? t({ fr: "Ouvrir l'application", en: "Open app" }) : t({ fr: "Se connecter", en: "Sign in" })}
          </NavLink>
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
          <div className="flex items-center gap-5">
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
    <div className="sov-page min-h-screen">
      <MarketingNav />
      <main>{children}</main>
      <MarketingFooter />
    </div>
  );
}
