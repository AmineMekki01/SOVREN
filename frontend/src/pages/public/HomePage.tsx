import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";

import MarketingLayout from "@/pages/public/MarketingChrome";
import { useLang } from "@/lib/i18n";
import { Table } from "@/components/ui/Table";

function Section({
  children,
  className = "",
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`sov-section mx-auto min-w-0 max-w-6xl px-4 sm:px-6 ${className}`}>{children}</section>
  );
}

function SectionHead({ mark, title }: { mark: string; title: string }) {
  return (
    <header className="max-w-2xl">
      <p className="sov-mark">{mark}</p>
      <h2 className="font-display mt-4 text-3xl leading-[1.15] text-primary sm:text-4xl">
        {title}
      </h2>
    </header>
  );
}

function SovereigntyLadder() {
  const { t } = useLang();

  const below = [
    {
      mark: "L2",
      title: t({ fr: "Résidence des données", en: "Data residency" }),
      body: t({
        fr: "Stockées et traitées dans l'Union européenne.",
        en: "Stored and processed in the European Union.",
      }),
    },
    {
      mark: "L1",
      title: t({ fr: "Aucun entraînement", en: "No training" }),
      body: t({
        fr: "Vos données n'entraînent aucun modèle.",
        en: "Your data never trains a model.",
      }),
    },
  ];

  return (
    <figure className="sov-reveal m-0" style={{ animationDelay: "160ms" }}>
      {/* L3 above the line */}
      <div
        className="sov-card rounded-2xl p-7"
        style={{ borderColor: "var(--sov-seal)", boxShadow: "0 1px 40px var(--sov-wash)" }}
      >
        <div className="flex items-center justify-between gap-4">
          <span className="font-mark text-sm sov-seal-text">L3</span>
          <span
            className="font-mark rounded-full px-2.5 py-1 text-[10px] uppercase tracking-[0.16em]"
            style={{ background: "var(--sov-seal-soft)", color: "var(--sov-seal)" }}
          >
            Sovren
          </span>
        </div>
        <h3 className="font-display mt-4 text-2xl leading-tight text-primary sm:text-[1.75rem]">
          {t({ fr: "Souveraineté juridique", en: "Jurisdictional sovereignty" })}
        </h3>
        <p className="sov-muted mt-2.5 max-w-md text-sm leading-relaxed">
          {t({
            fr: "Hors de portée du droit américain. C'est ici que Sovren opère.",
            en: "Beyond the reach of US law. This is where Sovren operates.",
          })}
        </p>
      </div>

      {/* The line they cannot cross */}
      <div className="relative py-6" aria-hidden="true">
        <div className="h-px w-full" style={{ background: "var(--sov-seal)", opacity: 0.7 }} />
        <span
          className="font-mark absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 px-3 text-[10px] uppercase tracking-[0.22em]"
          style={{ color: "var(--sov-seal)", background: "var(--sov-paper)" }}
        >
          CLOUD Act
        </span>
      </div>

      <div className="space-y-3">
        {below.map((tier) => (
          <div key={tier.mark} className="sov-card-quiet rounded-xl px-6 py-4">
            <div className="flex items-baseline gap-3">
              <span className="font-mark sov-muted text-sm">{tier.mark}</span>
              <h3 className="text-sm font-medium text-primary">{tier.title}</h3>
            </div>
            <p className="sov-muted mt-1 pl-8 text-sm">{tier.body}</p>
          </div>
        ))}
      </div>

      <figcaption className="sov-muted mt-6 max-w-md text-sm leading-relaxed">
        {t({
          fr: "Les fournisseurs américains atteignent le L2. Seul un fournisseur européen atteint le L3.",
          en: "American providers can reach L2. Only a European provider reaches L3.",
        })}
      </figcaption>
    </figure>
  );
}

/* Where the data actually goes */
function DataRegister() {
  const { t } = useLang();
  const rows = [
    { part: t({ fr: "Modèles", en: "Models" }), who: "Mistral · Scaleway", where: "France" },
    { part: t({ fr: "Recherche web", en: "Web search" }), who: "Linkup", where: "France" },
    {
      part: t({ fr: "Vecteurs", en: "Vectors" }),
      who: "Qdrant",
      where: t({ fr: "Auto-hébergé", en: "Self-hosted" }),
    },
    {
      part: "Traces",
      who: "Langfuse",
      where: t({ fr: "Auto-hébergé", en: "Self-hosted" }),
    },
    { part: "Infrastructure", who: "OVHcloud", where: "France" },
  ];

  return (
    <div className="mt-10 min-w-0">
      <Table minWidth="32rem" className="text-left">
        <thead>
          <tr>
            <th className="sov-mark sov-rule py-3 pr-4 font-normal">
              {t({ fr: "Composant", en: "Component" })}
            </th>
            <th className="sov-mark sov-rule py-3 pr-4 font-normal">
              {t({ fr: "Fournisseur", en: "Provider" })}
            </th>
            <th className="sov-mark sov-rule py-3 text-right font-normal">
              {t({ fr: "Juridiction", en: "Jurisdiction" })}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.part}>
              <td className="sov-rule py-4 pr-4 text-sm text-primary">{r.part}</td>
              <td className="sov-rule sov-muted py-4 pr-4 text-sm">{r.who}</td>
              <td className="sov-rule font-mark py-4 text-right text-xs sov-seal-text">
                {r.where}
              </td>
            </tr>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

export default function HomePage() {
  const { t } = useLang();

  const capabilities = [
    {
      title: t({
        fr: "Des réponses tirées de vos documents",
        en: "Answers drawn from your own documents",
      }),
      body: t({
        fr: "Connectez Notion, Google Drive ou S3. Les agents citent leurs sources et renvoient au document d'origine.",
        en: "Connect Notion, Google Drive or S3. Agents cite their sources and link back to the original document.",
      }),
    },
    {
      title: t({ fr: "Des agents que vous façonnez", en: "Agents you shape yourself" }),
      body: t({
        fr: "Brouillon, version, publication. Évaluez les réponses sur vos propres jeux de tests avant toute mise en service.",
        en: "Draft, version, publish. Score answers against your own test sets before anyone sees them.",
      }),
    },
    {
      title: t({ fr: "Une mémoire qui sait oublier", en: "A memory that knows what to forget" }),
      body: t({
        fr: "Les agents retiennent ce qui compte pour chaque personne, et laissent partir ce qui ne compte plus.",
        en: "Agents remember what matters to each person, and let go of what stops mattering.",
      }),
    },
  ];

  return (
    <MarketingLayout>
      {/* ── Hero ── */}
      <Section className="!pt-16 sm:!pt-24">
        <div className="grid gap-16 lg:grid-cols-[1.05fr_1fr] lg:items-start lg:gap-20">
          <div className="sov-reveal">
            <p className="sov-mark">{t({ fr: "Souveraineté · L3", en: "Sovereignty · L3" })}</p>

            <h1 className="font-display mt-5 break-words text-[clamp(2rem,9vw,2.75rem)] leading-[1.05] tracking-tight text-primary sm:text-6xl">
              {t({
                fr: "L'IA de votre entreprise. Sous droit européen.",
                en: "Your company's AI. Under European law.",
              })}
            </h1>

            {/* The same line in the other language — set as an official translation. */}
            <div className="mt-5 flex items-center gap-4">
              <span className="h-px w-8 shrink-0" style={{ background: "var(--sov-seal)" }} />
              <p className="font-display sov-muted text-lg italic leading-snug">
                {t({
                  fr: "Your company's AI. Under European law.",
                  en: "L'IA de votre entreprise. Sous droit européen.",
                })}
              </p>
            </div>

            <p className="sov-muted mt-8 max-w-xl text-base leading-relaxed sm:text-lg">
              {t({
                fr: "Sovren donne à vos équipes des agents qui lisent vos documents, répondent en citant leurs sources, et ne quittent jamais la juridiction européenne.",
                en: "Sovren gives your teams agents that read your documents, answer with their sources, and never leave European jurisdiction.",
              })}
            </p>

            <div className="mt-9 flex flex-wrap items-center gap-3">
              <Link
                to="/request-access"
                className="group inline-flex items-center gap-2 rounded-full bg-action px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-action-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
              >
                {t({ fr: "Demander un accès", en: "Request access" })}
                <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
              </Link>
              <Link
                to="/about"
                className="sov-card rounded-full px-5 py-2.5 text-sm text-primary transition-colors hover:border-brand-border hover:bg-brand-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
              >
                {t({ fr: "Lire notre position", en: "Read our position" })}
              </Link>
            </div>
          </div>

          <SovereigntyLadder />
        </div>
      </Section>

      {/* ── What it does ── */}
      <Section>
        <SectionHead
          mark={t({ fr: "Le produit", en: "The product" })}
          title={t({
            fr: "Ce que vos équipes obtiennent.",
            en: "What your teams actually get.",
          })}
        />
        <div className="mt-12 grid gap-x-12 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
          {capabilities.map((c) => (
            <article key={c.title} className="sov-rule pt-6">
              <h3 className="font-display text-xl leading-snug text-primary">{c.title}</h3>
              <p className="sov-muted mt-3 text-sm leading-relaxed">{c.body}</p>
            </article>
          ))}
        </div>
      </Section>

      {/* ── The register ── */}
      <Section>
        <SectionHead
          mark={t({ fr: "Où vivent vos données", en: "Where your data lives" })}
          title={t({
            fr: "Une promesse ne vaut que par la liste qui la soutient.",
            en: "A promise is only worth the list behind it.",
          })}
        />
        <DataRegister />
      </Section>

      {/* ── Close ── */}
      <Section className="!pb-4">
        <div
          className="sov-card rounded-2xl px-8 py-14 text-center sm:px-12"
          style={{ background: "linear-gradient(180deg, var(--sov-wash), transparent), var(--sov-surface)" }}
        >
          <h2 className="font-display mx-auto max-w-2xl text-3xl leading-[1.15] text-primary sm:text-4xl">
            {t({
              fr: "Mettez vos documents au travail, sans les faire sortir d'Europe.",
              en: "Put your documents to work without sending them out of Europe.",
            })}
          </h2>
          <Link
            to="/request-access"
            className="group mt-8 inline-flex items-center gap-2 rounded-full bg-action px-6 py-3 text-sm font-medium text-white transition-colors hover:bg-action-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            {t({ fr: "Demander un accès", en: "Request access" })}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
          </Link>
        </div>
      </Section>
    </MarketingLayout>
  );
}
