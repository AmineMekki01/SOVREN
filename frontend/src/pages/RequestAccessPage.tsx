import { useState } from "react";
import { Link } from "react-router-dom";
import { AlertCircle, Check, Loader2 } from "lucide-react";

import MarketingLayout from "@/components/marketing/MarketingChrome";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

export default function RequestAccessPage() {
  const { t, lang } = useLang();
  const [form, setForm] = useState({
    company: "",
    full_name: "",
    email: "",
    job_title: "",
    message: "",
  });
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function set(field: keyof typeof form) {
    return (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setForm((f) => ({ ...f, [field]: e.target.value }));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.requestAccess({
        company: form.company,
        full_name: form.full_name,
        email: form.email,
        job_title: form.job_title || null,
        message: form.message || null,
        locale: lang,
      });
      setSent(true);
    } catch (err) {
      setError(
        (err as Error).message ||
          t({ fr: "L'envoi a échoué. Réessayez.", en: "Sending failed. Try again." })
      );
    } finally {
      setBusy(false);
    }
  }

  const field =
    "w-full rounded-xl border sov-border bg-transparent px-3 py-2.5 text-sm text-primary outline-none transition-all focus:border-brand/60 focus:ring-2 focus:ring-brand/10";
  const label = "mb-2 block text-xs font-medium text-primary";

  if (sent) {
    return (
      <MarketingLayout>
        <section className="sov-section mx-auto max-w-xl px-6 !pt-20">
          <div className="sov-card sov-reveal rounded-2xl p-8 sm:p-10">
            <div
              className="flex h-11 w-11 items-center justify-center rounded-full"
              style={{ background: "var(--sov-seal-soft)" }}
            >
              <Check className="h-5 w-5" style={{ color: "var(--sov-seal)" }} />
            </div>
            <h1 className="font-display mt-6 text-3xl leading-tight text-primary">
              {t({ fr: "Demande reçue.", en: "Request received." })}
            </h1>
            <p className="sov-muted mt-4 text-base leading-relaxed">
              {t({
                fr: "Nous revenons vers vous sous deux jours ouvrés. Si votre dossier avance, nous ouvrons un espace d'essai à votre nom pour que vous puissiez tester avant notre échange.",
                en: "We come back to you within two working days. If it moves forward, we open a trial workspace in your name so you can test before we speak.",
              })}
            </p>
            <Link
              to="/"
              className="sov-card mt-8 inline-flex rounded-full px-5 py-2.5 text-sm text-primary transition-colors hover:border-brand-border hover:bg-brand-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Retour à l'accueil", en: "Back to home" })}
            </Link>
          </div>
        </section>
      </MarketingLayout>
    );
  }

  return (
    <MarketingLayout>
      <section className="sov-section mx-auto max-w-xl px-6 !pt-16 sm:!pt-20">
        <div className="sov-reveal">
          <p className="sov-mark">{t({ fr: "Demander un accès", en: "Request access" })}</p>
          <h1 className="font-display mt-4 text-[2.25rem] leading-[1.1] tracking-tight text-primary sm:text-[2.75rem]">
            {t({
              fr: "Parlons de vos documents, et de qui a le droit de les lire.",
              en: "Let's talk about your documents, and who is allowed to read them.",
            })}
          </h1>
          <div className="mt-5 flex items-start gap-3">
            <span
              className="mt-2.5 h-px w-6 shrink-0"
              style={{ background: "var(--sov-seal)" }}
            />
            <p className="sov-muted text-sm leading-relaxed">
              {t({
                fr: "Les accès sont ouverts après un échange. Nous provisionnons ensuite un espace d'essai à votre nom.",
                en: "Access is opened after a conversation. We then provision a trial workspace in your name.",
              })}
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="sov-card mt-10 space-y-5 rounded-2xl p-6 sm:p-8">
          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="company" className={label}>
                {t({ fr: "Entreprise", en: "Company" })}
              </label>
              <input
                id="company"
                required
                maxLength={200}
                value={form.company}
                onChange={set("company")}
                placeholder={t({ fr: "Acme SA", en: "Acme Ltd" })}
                className={field}
              />
            </div>
            <div>
              <label htmlFor="full_name" className={label}>
                {t({ fr: "Nom complet", en: "Full name" })}
              </label>
              <input
                id="full_name"
                required
                maxLength={200}
                autoComplete="name"
                value={form.full_name}
                onChange={set("full_name")}
                placeholder={t({ fr: "Marie Dupont", en: "Jane Doe" })}
                className={field}
              />
            </div>
          </div>

          <div className="grid gap-5 sm:grid-cols-2">
            <div>
              <label htmlFor="email" className={label}>
                {t({ fr: "E-mail professionnel", en: "Work email" })}
              </label>
              <input
                id="email"
                type="email"
                required
                autoComplete="email"
                value={form.email}
                onChange={set("email")}
                placeholder={t({ fr: "vous@entreprise.com", en: "you@company.com" })}
                className={field}
              />
            </div>
            <div>
              <label htmlFor="job_title" className={label}>
                {t({ fr: "Fonction", en: "Role" })}
                <span className="sov-muted ml-1 font-normal">
                  {t({ fr: "(facultatif)", en: "(optional)" })}
                </span>
              </label>
              <input
                id="job_title"
                maxLength={200}
                value={form.job_title}
                onChange={set("job_title")}
                placeholder={t({ fr: "DSI, RSSI, DPO…", en: "CTO, CISO, DPO…" })}
                className={field}
              />
            </div>
          </div>

          <div>
            <label htmlFor="message" className={label}>
              {t({ fr: "Ce que vous cherchez à faire", en: "What you're trying to do" })}
              <span className="sov-muted ml-1 font-normal">
                {t({ fr: "(facultatif)", en: "(optional)" })}
              </span>
            </label>
            <textarea
              id="message"
              rows={4}
              maxLength={2000}
              value={form.message}
              onChange={set("message")}
              placeholder={t({
                fr: "Vos sources documentaires, vos contraintes de conformité, vos équipes concernées…",
                en: "Your document sources, your compliance constraints, the teams involved…",
              })}
              className={`${field} resize-y`}
            />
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

          <div className="flex flex-wrap items-center gap-4 pt-1">
            <button
              type="submit"
              disabled={busy}
              className="inline-flex items-center justify-center gap-2 rounded-full bg-brand px-6 py-2.5 text-sm font-medium text-white transition-colors hover:bg-brand-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand disabled:opacity-50"
            >
              {busy && <Loader2 className="h-4 w-4 animate-spin" />}
              {t({ fr: "Envoyer la demande", en: "Send request" })}
            </button>
            <p className="sov-muted text-xs">
              {t({
                fr: "Déjà un compte ?",
                en: "Already have an account?",
              })}{" "}
              <Link to="/login" className="text-primary underline underline-offset-4">
                {t({ fr: "Se connecter", en: "Sign in" })}
              </Link>
            </p>
          </div>
        </form>
      </section>
    </MarketingLayout>
  );
}
