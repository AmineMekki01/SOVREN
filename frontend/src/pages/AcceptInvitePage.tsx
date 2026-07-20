import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Loader2, Lock, AlertCircle } from "lucide-react";

import { MarketingNav } from "@/components/marketing/MarketingChrome";
import SovrenMark from "@/components/SovrenMark";
import { useLang } from "@/lib/i18n";
import { useAuth } from "@/stores/auth";

export default function AcceptInvitePage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const { acceptInvite } = useAuth();
  const { t } = useLang();
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    if (!token) {
      setError(t({ fr: "Lien d'invitation invalide.", en: "Invalid invite link." }));
      return;
    }
    if (password !== confirmPassword) {
      setError(t({ fr: "Les mots de passe ne correspondent pas.", en: "Passwords don't match." }));
      return;
    }

    setBusy(true);
    try {
      await acceptInvite(token, password);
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
            <p className="sov-mark">{t({ fr: "Rejoindre l'espace", en: "Join workspace" })}</p>
            <h1 className="font-display mt-3 text-3xl leading-tight text-primary">
              {t({ fr: "Activer mon compte", en: "Activate my account" })}
            </h1>
            <div className="mt-4 flex items-center gap-3">
              <span className="h-px w-6 shrink-0" style={{ background: "var(--sov-seal)" }} />
              <p className="sov-muted text-sm">
                {t({
                  fr: "Choisissez un mot de passe pour finaliser votre compte.",
                  en: "Choose a password to finish setting up your account.",
                })}
              </p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="sov-card space-y-5 rounded-2xl p-6">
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
                  autoComplete="new-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className={field}
                />
              </div>
            </div>

            <div>
              <label htmlFor="confirmPassword" className="mb-2 block text-xs font-medium text-primary">
                {t({ fr: "Confirmer le mot de passe", en: "Confirm password" })}
              </label>
              <div className="relative">
                <Lock className="sov-muted absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2" />
                <input
                  id="confirmPassword"
                  type="password"
                  required
                  minLength={8}
                  autoComplete="new-password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="••••••••"
                  className={field}
                />
              </div>
            </div>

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
              {t({ fr: "Activer mon compte", en: "Activate my account" })}
            </button>
          </form>

          <p className="sov-mark mt-8 text-center">{t({ fr: "France · Union européenne", en: "France · European Union" })}</p>
        </div>
      </main>
    </div>
  );
}
