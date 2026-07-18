import { Link, NavLink } from "react-router-dom";

import SovrenMark from "@/components/SovrenMark";
import ThemeToggle from "@/components/ThemeToggle";
import { useLang } from "@/lib/i18n";

/** The wordmark. */
export function Wordmark({ compact = false }: { compact?: boolean }) {
  return (
    <Link
      to="/"
      className="group inline-flex items-center gap-2.5 rounded leading-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand"
    >
      <SovrenMark className="h-8 w-8 shrink-0" />
      <span className="flex flex-col leading-none">
        <span className="font-display text-2xl tracking-tight text-primary transition-colors group-hover:text-brand">
          Sovren
        </span>
        {!compact && (
          <span className="sov-mark mt-1.5">Souveraineté&nbsp;·&nbsp;L3</span>
        )}
      </span>
    </Link>
  );
}

/** FR | EN */
function LangSwitch() {
  const { lang, setLang } = useLang();
  return (
    <div
      className="font-mark flex items-center text-xs"
      role="group"
      aria-label={lang === "fr" ? "Choix de la langue" : "Language"}
    >
      {(["fr", "en"] as const).map((code, i) => (
        <span key={code} className="flex items-center">
          {i === 1 && <span className="sov-muted px-1 opacity-40">/</span>}
          <button
            type="button"
            onClick={() => setLang(code)}
            aria-pressed={lang === code}
            className={`rounded px-1 py-0.5 uppercase transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
              lang === code
                ? "text-primary underline decoration-2 underline-offset-4 sov-seal-text"
                : "sov-muted hover:text-primary"
            }`}
            style={lang === code ? { textDecorationColor: "var(--sov-seal)", color: "var(--primary)" } : undefined}
          >
            {code}
          </button>
        </span>
      ))}
    </div>
  );
}

/**
 * Public navigation.
 */
export function MarketingNav() {
  const { t } = useLang();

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
          <NavLink to="/" end className={linkClass}>
            {t({ fr: "Accueil", en: "Home" })}
          </NavLink>
          <NavLink to="/about" className={linkClass}>
            {t({ fr: "Notre position", en: "Our position" })}
          </NavLink>

          <span className="hidden h-4 w-px sm:block" style={{ background: "var(--sov-line)" }} />

          <LangSwitch />
          <ThemeToggle />

          <NavLink
            to="/login"
            className={({ isActive }) =>
              `rounded-full px-4 py-1.5 text-sm transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand ${
                isActive
                  ? "bg-brand text-white"
                  : "sov-card text-primary hover:border-brand-border hover:bg-brand-soft"
              }`
            }
          >
            {t({ fr: "Se connecter", en: "Sign in" })}
          </NavLink>
        </div>
      </nav>
    </header>
  );
}

export function MarketingFooter() {
  const { t } = useLang();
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
            <Link to="/login" className="sov-muted text-sm transition-colors hover:text-primary">
              {t({ fr: "Se connecter", en: "Sign in" })}
            </Link>
          </div>
          <span className="sov-mark">France&nbsp;·&nbsp;Union européenne</span>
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
