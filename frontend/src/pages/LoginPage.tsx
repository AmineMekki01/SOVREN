import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2, Mail, Lock, AlertCircle } from "lucide-react";

import { MarketingNav } from "@/components/marketing/MarketingChrome";
import { api } from "@/lib/api";
import SovrenMark from "@/components/SovrenMark";
import { useLang } from "@/lib/i18n";
import { useAuth } from "@/stores/auth";

export default function LoginPage() {
  const navigate = useNavigate();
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
      navigate("/");
    } catch (err) {
      setError((err as Error).message || t({ fr: "Une erreur est survenue", en: "Something went wrong" }));
    } finally {
      setBusy(false);
    }
  }

  const field =
    "w-full rounded-xl border sov-border bg-transparent pl-10 pr-3 py-2.5 text-sm text-primary outline-none transition-all focus:border-brand/60 focus:ring-2 focus:ring-brand/10";

  return (
    <div className="sov-page flex min-h-screen flex-col">
      <MarketingNav />

      <main className="flex flex-1 items-center justify-center px-6 py-16">
        <div className="sov-reveal w-full max-w-sm">
          <div className="mb-8">
            <SovrenMark className="mb-5 h-10 w-10" />
            <p className="sov-mark">{t({ fr: "Espace client", en: "Client workspace" })}</p>
            <h1 className="font-display mt-3 text-3xl leading-tight text-primary">
              {t({ fr: "Se connecter" , en: "Sign in" })}
            </h1>
            <div className="mt-4 flex items-center gap-3">
              <span className="h-px w-6 shrink-0" style={{ background: "var(--sov-seal)" }} />
              <p className="sov-muted text-sm">
                {t({
                  fr: "Vos données restent sous droit européen.",
                  en: "Your data stays under European law.",
                })}
              </p>
            </div>
          </div>

          <form onSubmit={step === "email" ? handleContinue : handleSubmit} className="sov-card space-y-5 rounded-2xl p-6">
            <div>
              <label htmlFor="email" className="mb-2 block text-xs font-medium text-primary">
                {t({ fr: "Adresse e-mail", en: "Email" })}
              </label>
              <div className="relative">
                <Mail className="sov-muted absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2" />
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
                  <Lock className="sov-muted absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2" />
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
                className="flex items-center gap-2 rounded-xl border border-danger/30 bg-danger-soft px-3 py-2.5 text-xs text-danger"
              >
                <AlertCircle className="h-3.5 w-3.5 shrink-0" />
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand px-3 py-2.5 text-sm font-medium text-white transition-colors hover:bg-brand-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              {step === "email"
                ? t({ fr: "Continuer", en: "Continue" })
                : t({ fr: "Se connecter", en: "Sign in" })}
            </button>
          </form>

          <p className="sov-mark mt-8 text-center">{t({ fr: "France · Union européenne", en: "France · European Union" })}</p>
        </div>
      </main>
    </div>
  );
}
