import { Link } from "react-router-dom";
import {
  ArrowRight,
  Check,
  CheckCircle2,
  Coins,
  Cpu,
  Gauge,
  Search,
  Server,
  ShieldCheck,
} from "lucide-react";

import MarketingLayout from "@/pages/public/MarketingChrome";
import { useLang } from "@/lib/i18n";

function Section({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <section className={`sov-section mx-auto max-w-6xl px-6 ${className}`}>{children}</section>;
}

function SectionHead({ mark, title, body }: { mark: string; title: string; body?: string }) {
  return (
    <header className="max-w-2xl">
      <p className="sov-mark">{mark}</p>
      <h2 className="font-display mt-4 text-3xl leading-[1.15] text-primary sm:text-4xl">{title}</h2>
      {body && <p className="sov-muted mt-4 max-w-xl text-base leading-relaxed">{body}</p>}
    </header>
  );
}

function IconBadge({ icon: Icon }: { icon: typeof Coins }) {
  return (
    <div
      className="inline-flex h-11 w-11 items-center justify-center rounded-full"
      style={{ background: "var(--brand-soft)" }}
    >
      <Icon className="h-5 w-5 text-brand" />
    </div>
  );
}

export default function PricingPage() {
  const { t } = useLang();

  const enterpriseFeatures = [
    t({
      fr: "Création, publication et exécution d'agents pour toute l'organisation",
      en: "Build, publish, and run agents across the organization",
    }),
    t({
      fr: "Utilisateurs sans tarification par siège, avec rôles et journal d'audit",
      en: "Users without per-seat pricing, with roles and an audit log",
    }),
    t({
      fr: "Authentification d'entreprise, sources de connaissances et workflows",
      en: "Enterprise authentication, knowledge sources, and workflows",
    }),
    t({
      fr: "Cloud mutualisé géré par Sovren et hébergé en France",
      en: "Sovren-managed shared cloud hosted in France",
    }),
    t({
      fr: "Connexion sécurisée à vos propres modèles via une API HTTPS publique",
      en: "Secure connection to your own models through a public HTTPS API",
    }),
  ];

  const creditRules = [
    {
      icon: Coins,
      title: t({ fr: "Modèles gérés par Sovren", en: "Sovren-managed models" }),
      body: t({
        fr: "Les crédits suivent l'usage réel du modèle : tokens d'entrée, tokens de sortie et modèle sélectionné. Un modèle moins coûteux utilise moins de crédits.",
        en: "Credits follow actual model usage: input tokens, output tokens, and the selected model. A lower-cost model uses fewer credits.",
      }),
    },
    {
      icon: Search,
      title: t({ fr: "Outils et services payants", en: "Paid tools and services" }),
      body: t({
        fr: "La recherche web, l'OCR, l'exécution de code, les embeddings et les autres services facturés par un fournisseur utilisent également des crédits.",
        en: "Web search, OCR, code execution, embeddings, and other provider-billed services also use credits.",
      }),
    },
    {
      icon: Cpu,
      title: t({ fr: "Vos propres modèles", en: "Your own models" }),
      body: t({
        fr: "Les tokens d'un modèle connecté et payé directement par votre entreprise ne consomment aucun crédit Sovren. Les outils payants fournis par Sovren restent facturés à l'usage.",
        en: "Tokens from a model connected and paid for directly by your company use no Sovren credits. Sovren-provided paid tools remain usage-billed.",
      }),
    },
  ];

  const dedicatedFeatures = [
    t({ fr: "Infrastructure réservée à une seule entreprise", en: "Infrastructure reserved for one company" }),
    t({
      fr: "Déploiement dans un environnement Sovren dédié ou dans votre cloud/VPC",
      en: "Deployment in a dedicated Sovren environment or in your cloud/VPC",
    }),
    t({ fr: "Réseaux privés vers vos modèles et vos données", en: "Private networking to your models and data" }),
    t({
      fr: "Capacité, rétention, support et engagements de service sur mesure",
      en: "Custom capacity, retention, support, and service commitments",
    }),
  ];

  return (
    <MarketingLayout>
      <Section className="!pt-16 sm:!pt-24">
        <div className="sov-reveal max-w-3xl">
          <p className="sov-mark">{t({ fr: "Tarification entreprise", en: "Enterprise pricing" })}</p>
          <h1 className="font-display mt-5 text-[2.5rem] leading-[1.08] tracking-tight text-primary sm:text-[3.25rem]">
            {t({
              fr: "Une plateforme pour toute l'entreprise. Un usage qui évolue avec vous.",
              en: "One platform for the whole company. Usage that scales with you.",
            })}
          </h1>
          <p className="sov-muted mt-7 max-w-2xl text-base leading-relaxed sm:text-lg">
            {t({
              fr: "Enterprise Cloud démarre à 2 000 € par mois et par organisation, avec 150 € d'usage IA inclus. Aucun tarif par utilisateur.",
              en: "Enterprise Cloud starts at €2,000 per month, per organization, with €150 of AI usage included. No per-user pricing.",
            })}
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-2.5">
            {[
              t({ fr: "15 000 crédits inclus", en: "15,000 credits included" }),
              t({ fr: "0,01 € = 1 crédit", en: "€0.01 = 1 credit" }),
              t({ fr: "Dépassement plafonné", en: "Capped overage" }),
            ].map((chip) => (
              <span
                key={chip}
                className="sov-card-quiet font-mark rounded-full px-3.5 py-1.5 text-[11px] uppercase tracking-[0.1em] text-primary"
              >
                {chip}
              </span>
            ))}
          </div>

          <div className="mt-9 flex flex-wrap items-center gap-3">
            <Link
              to="/request-access"
              className="group inline-flex items-center gap-2 rounded-full bg-action px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-action-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Parler à Sovren", en: "Talk to Sovren" })}
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>
        </div>
      </Section>

      <Section>
        <SectionHead
          mark="Enterprise Cloud"
          title={t({ fr: "Un abonnement pour toute l'organisation.", en: "One subscription for the organization." })}
          body={t({
            fr: "La plateforme et l'usage sont séparés : votre abonnement couvre le produit, la sécurité et l'exploitation ; les crédits couvrent les services IA consommés.",
            en: "Platform and usage are separated: your subscription covers the product, security, and operations; credits cover the AI services you consume.",
          })}
        />

        <div className="sov-card mt-10 grid overflow-hidden rounded-2xl lg:grid-cols-[0.9fr_1.1fr]">
          <div className="p-7 sm:p-9" style={{ background: "var(--sov-wash)" }}>
            <p className="sov-mark sov-seal-text">Enterprise Cloud</p>
            <div className="mt-5 flex items-end gap-2">
              <span className="font-display text-4xl text-primary">
                {t({ fr: "2 000 €", en: "€2,000" })}
              </span>
              <span className="sov-muted pb-1 text-sm">/{t({ fr: "mois", en: "month" })}</span>
            </div>
            <p className="sov-muted mt-2 text-sm">
              {t({ fr: "À partir de · hors TVA · par organisation", en: "Starting price · excluding tax · per organization" })}
            </p>

            <div className="sov-rule mt-7 pt-6">
              <p className="text-sm font-medium text-primary">
                {t({ fr: "150 € / 15 000 crédits inclus chaque mois", en: "€150 / 15,000 credits included each month" })}
              </p>
              <p className="sov-muted mt-2 text-sm leading-relaxed">
                {t({
                  fr: "Engagement annuel, avec facturation mensuelle, trimestrielle ou annuelle. Contrats américains à partir de 2 250 $ par mois.",
                  en: "Annual agreement with monthly, quarterly, or annual invoicing. US contracts start at $2,250 per month.",
                })}
              </p>
            </div>

            <Link
              to="/request-access"
              className="group mt-7 inline-flex items-center gap-2 rounded-full bg-action px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-action-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Demander une proposition", en: "Request a proposal" })}
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>

          <div className="p-7 sm:p-9">
            <h3 className="font-display text-xl text-primary">
              {t({ fr: "Inclus dans Enterprise Cloud", en: "Included with Enterprise Cloud" })}
            </h3>
            <ul className="mt-6 space-y-4">
              {enterpriseFeatures.map((feature) => (
                <li key={feature} className="flex items-start gap-3 text-sm leading-relaxed text-primary">
                  <Check className="mt-0.5 h-4 w-4 shrink-0 text-brand" aria-hidden="true" />
                  <span>{feature}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </Section>

      <Section>
        <SectionHead
          mark={t({ fr: "Crédits et usage", en: "Credits and usage" })}
          title={t({ fr: "Vous payez l'IA utilisée, avec une limite choisie.", en: "Pay for the AI you use, with a limit you choose." })}
          body={t({
            fr: "Les crédits sont une unité de facturation commune aux modèles et outils payants. Ils ne représentent pas un nombre fixe de messages.",
            en: "Credits are one billing unit across paid models and tools. They do not represent a fixed number of messages.",
          })}
        />

        <div className="mt-10 grid gap-6 md:grid-cols-3">
          {creditRules.map((rule) => (
            <article key={rule.title} className="sov-card rounded-2xl p-6">
              <IconBadge icon={rule.icon} />
              <h3 className="font-display mt-5 text-lg leading-snug text-primary">{rule.title}</h3>
              <p className="sov-muted mt-2 text-sm leading-relaxed">{rule.body}</p>
            </article>
          ))}
        </div>
      </Section>

      <Section>
        <SectionHead
          mark={t({ fr: "Exemple mensuel", en: "Monthly example" })}
          title={t({ fr: "Une facture lisible, même quand l'usage augmente.", en: "A clear invoice, even as usage grows." })}
          body={t({
            fr: "Voici le calcul pour une organisation qui utilise 1 000 € de services IA Sovren pendant le mois.",
            en: "Here is the calculation for an organization that uses €1,000 of Sovren AI services during the month.",
          })}
        />

        <div className="mt-10 grid gap-6 lg:grid-cols-[1fr_0.8fr]">
          <div className="sov-card overflow-hidden rounded-2xl">
            <dl className="p-7 sm:p-8">
              <div className="flex items-center justify-between gap-6 py-3 first:pt-0">
                <dt className="sov-muted text-sm">Enterprise Cloud</dt>
                <dd className="font-mark text-sm tabular-nums text-primary">
                  {t({ fr: "2 000 €", en: "€2,000" })}
                </dd>
              </div>
              <div className="sov-rule flex items-center justify-between gap-6 py-3">
                <dt className="sov-muted text-sm">{t({ fr: "Usage IA inclus", en: "Included AI usage" })}</dt>
                <dd className="font-mark text-sm tabular-nums text-primary">
                  {t({ fr: "150 €", en: "€150" })}
                </dd>
              </div>
              <div className="sov-rule flex items-center justify-between gap-6 py-3">
                <dt className="sov-muted text-sm">{t({ fr: "Usage supplémentaire facturé", en: "Additional usage billed" })}</dt>
                <dd className="font-mark text-sm tabular-nums text-primary">
                  {t({ fr: "850 €", en: "€850" })}
                </dd>
              </div>
              <div className="sov-rule mt-2 flex items-end justify-between gap-6 pt-5">
                <dt className="font-medium text-primary">{t({ fr: "Total mensuel", en: "Monthly total" })}</dt>
                <dd className="font-display text-3xl tabular-nums text-primary">
                  {t({ fr: "2 850 €", en: "€2,850" })}
                </dd>
              </div>
            </dl>
            <p className="sov-card-quiet sov-muted border-x-0 border-b-0 px-7 py-4 text-xs leading-relaxed sm:px-8">
              {t({
                fr: "Exemple hors TVA. Le montant réel dépend du modèle, des tokens, des outils utilisés et de votre plafond mensuel.",
                en: "Example excludes tax. The actual amount depends on the model, tokens, tools used, and your monthly cap.",
              })}
            </p>
          </div>

          <div className="sov-card rounded-2xl p-7 sm:p-8">
            <IconBadge icon={Gauge} />
            <h3 className="font-display mt-5 text-xl leading-snug text-primary">
              {t({ fr: "Le dépassement reste sous votre contrôle", en: "Overage stays under your control" })}
            </h3>
            <p className="sov-muted mt-3 text-sm leading-relaxed">
              {t({
                fr: "Le dépassement est désactivé par défaut. Une fois activé, vous définissez un plafond mensuel et recevez des alertes à 50 %, 80 % et 100 %. Au plafond, les nouveaux travaux payants sont mis en pause.",
                en: "Overage is off by default. Once enabled, you set a monthly cap and receive alerts at 50%, 80%, and 100%. At the cap, new paid work pauses.",
              })}
            </p>
            <div className="sov-card-quiet mt-5 flex items-start gap-3 rounded-xl p-4">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-brand" />
              <p className="text-sm leading-relaxed text-primary">
                {t({
                  fr: "Le dépassement reste au même taux de 0,01 € par crédit. Aucun tarif de pénalité.",
                  en: "Overage stays at the same €0.01-per-credit rate. No penalty rate.",
                })}
              </p>
            </div>
          </div>
        </div>
      </Section>

      <Section>
        <div className="sov-card grid overflow-hidden rounded-2xl lg:grid-cols-[0.75fr_1.25fr]">
          <div className="p-7 sm:p-9" style={{ background: "var(--sov-wash)" }}>
            <IconBadge icon={Server} />
            <p className="sov-mark sov-seal-text mt-6">
              {t({ fr: "Déploiement dédié", en: "Dedicated deployment" })}
            </p>
            <h2 className="font-display mt-4 text-3xl leading-[1.15] text-primary">
              {t({ fr: "Disponible sur devis.", en: "Available by custom quote." })}
            </h2>
            <p className="sov-muted mt-4 text-sm leading-relaxed">
              {t({
                fr: "Pour les entreprises qui ne peuvent pas utiliser notre cloud mutualisé. Le prix dépend de l'infrastructure, du réseau privé, du support et des engagements demandés.",
                en: "For organizations that cannot use our shared cloud. Pricing depends on the required infrastructure, private networking, support, and service commitments.",
              })}
            </p>
          </div>

          <div className="p-7 sm:p-9">
            <ul className="space-y-4">
              {dedicatedFeatures.map((feature) => (
                <li key={feature} className="flex items-start gap-3 text-sm leading-relaxed text-primary">
                  <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-brand" aria-hidden="true" />
                  <span>{feature}</span>
                </li>
              ))}
            </ul>
            <Link
              to="/request-access"
              className="sov-card mt-7 inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm text-primary transition-colors hover:border-brand-border hover:bg-brand-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Évaluer un déploiement dédié", en: "Discuss a dedicated deployment" })}
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </Section>

      <Section className="!pb-4">
        <div
          className="sov-card rounded-2xl px-8 py-14 text-center sm:px-12"
          style={{ background: "linear-gradient(180deg, var(--sov-wash), transparent), var(--sov-surface)" }}
        >
          <h2 className="font-display mx-auto max-w-2xl text-3xl leading-[1.15] text-primary sm:text-4xl">
            {t({ fr: "Construisons votre premier cas d'usage.", en: "Let’s scope your first use case." })}
          </h2>
          <p className="sov-muted mx-auto mt-4 max-w-xl text-sm leading-relaxed">
            {t({
              fr: "Nous cadrons les agents, les sources de données, les modèles, le volume attendu et les exigences de déploiement avant de vous proposer un contrat.",
              en: "We scope the agents, data sources, models, expected volume, and deployment requirements before proposing a contract.",
            })}
          </p>
          <Link
            to="/request-access"
            className="group mt-8 inline-flex items-center gap-2 rounded-full bg-action px-6 py-3 text-sm font-medium text-white transition-colors hover:bg-action-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            {t({ fr: "Demander une proposition", en: "Request a proposal" })}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
          </Link>
        </div>
      </Section>
    </MarketingLayout>
  );
}
