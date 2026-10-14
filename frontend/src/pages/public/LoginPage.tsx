import { useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Loader2, Mail, Lock, AlertCircle } from "lucide-react";

import { MarketingNav } from "@/pages/public/MarketingChrome";
import { api } from "@/lib/api";
import SovrenMark from "@/components/SovrenMark";
import { useLang } from "@/lib/i18n";
import { useAuth } from "@/stores/auth";

export default function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: { pathname?: string } } | null)?.from?.pathname ?? "/";
  const { login } = useAuth();
  const { t } = useLang();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [step, setStep] = useState<"email" | "password">("email");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleContinue(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const resolved = await api.resolveLoginMethod(email);
      if (resolved.method === "sso" && resolved.sso_login_url) {
        window.location.href = resolved.sso_login_url;
        return;
      }
      setStep("password");
    } catch (err) {
      setError((err as Error).message || t({ fr: "Une erreur est survenue", en: "Something went wrong" }));
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(email, password);
      navigate(from, { replace: true });
    } catch (err) {
      setError((err as Error).message || t({ fr: "Une erreur est survenue", en: "Something went wrong" }));
    } finally {
      setBusy(false);
    }
  }

  const field =
    "min-w-0 w-full rounded-lg border border-line bg-hover py-2.5 pl-10 pr-3 text-base sm:text-sm text-primary outline-none transition focus:border-brand/50 focus:bg-card focus:ring-2 focus:ring-brand/10";

  return (
    <div className="sov-page flex min-h-dvh min-w-0 flex-col">
      <MarketingNav />

      <main className="flex min-w-0 flex-1 items-center justify-center px-4 py-6 sm:px-8 sm:py-16">
        <div className="sov-reveal grid w-full max-w-4xl overflow-hidden rounded-2xl border border-line bg-card shadow-sm lg:grid-cols-[1fr_420px]">
          <section className="hidden flex-col justify-between bg-ink p-10 text-white lg:flex">
            <div>
              <div className="flex items-center gap-3">
                <SovrenMark variant="dark" className="h-8 w-8" />
                <span className="text-lg font-semibold tracking-tight">Sovren</span>
              </div>
              <p className="mt-16 text-[11px] font-medium uppercase tracking-[0.16em] text-white/50">
                {t({ fr: "Souveraineté · L3", en: "Sovereignty · L3" })}
              </p>
              <h2 className="mt-4 max-w-sm text-4xl font-semibold leading-[1.05] tracking-[-0.04em]">
                {t({
                  fr: "L'IA de votre entreprise. Sous droit européen.",
                  en: "Your company's AI. Under European law.",
                })}
              </h2>
              <p className="mt-5 max-w-sm text-sm leading-relaxed text-white/60">
                {t({
                  fr: "Des agents qui connaissent votre travail, sans que vos données quittent votre juridiction.",
                  en: "Agents that understand your work without your data leaving its jurisdiction.",
                })}
              </p>
            </div>
            <div className="flex flex-wrap gap-2 text-[11px] text-white/60">
              <span className="rounded-full border border-white/15 px-3 py-1.5">EU hosted</span>
              <span className="rounded-full border border-white/15 px-3 py-1.5">Private by default</span>
            </div>
          </section>

          <section className="min-w-0 break-words p-5 sm:p-10">
            <div className="mb-8">
              <SovrenMark className="mb-5 h-9 w-9 lg:hidden" />
              <p className="eyebrow">{t({ fr: "Espace client", en: "Client workspace" })}</p>
              <h1 className="mt-3 text-3xl font-semibold leading-tight tracking-tight text-primary">
                {t({ fr: "Se connecter", en: "Sign in" })}
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-secondary">
                {t({
                  fr: "Utilisez votre adresse e-mail professionnelle pour continuer.",
                  en: "Use your work email to continue.",
                })}
              </p>
            </div>

            <form onSubmit={step === "email" ? handleContinue : handleSubmit} className="space-y-5">
              <div>
                <label htmlFor="email" className="mb-2 block text-xs font-medium text-primary">
                  {t({ fr: "Adresse e-mail", en: "Email" })}
                </label>
                <div className="relative">
                  <Mail className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-tertiary" />
                  <input
                    id="email"
                    type="email"
                    required
                    autoComplete="email"
                    disabled={step === "password"}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="vous@entreprise.com"
                    className={field}
                  />
                </div>
              </div>

              {step === "password" && (
                <div>
                  <label htmlFor="password" className="mb-2 block text-xs font-medium text-primary">
                    {t({ fr: "Mot de passe", en: "Password" })}
                  </label>
                  <div className="relative">
                    <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-tertiary" />
                    <input
                      id="password"
                      type="password"
                      required
                      minLength={8}
                      autoComplete="current-password"
                      autoFocus
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className={field}
                    />
                  </div>
                </div>
              )}

              {error && (
                <div
                  role="alert"
                  className="flex items-center gap-2 rounded-lg border border-danger/30 bg-danger-soft px-3 py-2.5 text-xs text-danger"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-ink px-3 py-2.5 text-sm font-medium text-white transition-colors hover:bg-ink/90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50"
              >
                {busy && <Loader2 className="h-4 w-4 animate-spin" />}
                {step === "email"
                  ? t({ fr: "Continuer", en: "Continue" })
                  : t({ fr: "Se connecter", en: "Sign in" })}
              </button>
            </form>

            <p className="sov-mark mt-8 text-center">{t({ fr: "France · Union européenne", en: "France · European Union" })}</p>
          </section>
        </div>
      </main>
    </div>
  );
}
