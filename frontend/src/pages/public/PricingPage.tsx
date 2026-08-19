import { Link } from "react-router-dom";
import { ArrowRight, CheckCircle2, Coins, Lock, MessageSquare, Search, ShieldCheck, Unlock } from "lucide-react";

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

  const consumers = [
    {
      icon: MessageSquare,
      title: t({ fr: "Messages", en: "Messages" }),
      body: t({
        fr: "Chaque message consomme des crédits selon le coût réel du modèle utilisé, pas un forfait fixe par message. Un modèle économique coûte une fraction d'un modèle frontier pour la même conversation.",
        en: "Each message spends credits based on the real cost of the model used, not a flat per-message fee. An economy model costs a fraction of a frontier model for the same conversation.",
      }),
    },
    {
      icon: Search,
      title: t({ fr: "Recherche web", en: "Web search" }),
      body: t({
        fr: "Un coût fixe et faible par recherche, quel que soit le modèle. C'est ce que notre fournisseur nous facture, répercuté sans marge cachée.",
        en: "A small, flat cost per search, regardless of model. That's what our search provider actually charges us, passed through with no hidden markup.",
      }),
    },
    {
      icon: ShieldCheck,
      title: t({ fr: "Tout le reste : gratuit", en: "Everything else: free" }),
      body: t({
        fr: "Naviguer, configurer des agents, consulter l'historique et gérer des utilisateurs ne consomment pas non plus de crédits.",
        en: "Browsing, configuring agents, viewing history, and managing users don't spend credits either.",
      }),
    },
  ];

  const budgetSteps = [
    { eur: 150, credits: "15 000" },
    { eur: 300, credits: "30 000" },
    { eur: 600, credits: "60 000" },
  ];

  const sovereigntyRanges = [
    { tier: t({ fr: "Souverain UE", en: "EU-Sovereign" }), min: 7, max: 77 },
    { tier: t({ fr: "Frontier", en: "Frontier" }), min: 52, max: 515 },
  ];
  const rangeScaleMax = Math.max(...sovereigntyRanges.map((r) => r.max));

  return (
    <MarketingLayout>
      {/* ── Hero ── */}
      <Section className="!pt-16 sm:!pt-24">
        <div className="sov-reveal max-w-3xl">
          <p className="sov-mark">{t({ fr: "Tarification", en: "Pricing" })}</p>
          <h1 className="font-display mt-5 text-[2.5rem] leading-[1.08] tracking-tight text-primary sm:text-[3.25rem]">
            {t({
              fr: "Vous payez ce que le modèle consomme réellement. Rien d'autre.",
              en: "You pay for what the model actually uses. Nothing else.",
            })}
          </h1>
          <p className="sov-muted mt-7 max-w-xl text-base leading-relaxed sm:text-lg">
            {t({
              fr: "Un abonnement du montant de votre choix, à partir de 150 € par mois. Aucun siège, aucun forfait par utilisateur.",
              en: "A subscription set to whatever amount you choose, starting from €150 a month. No seats, no per-user fees.",
            })}
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-2.5">
            {[
              t({ fr: "0,01 € = 1 crédit", en: "€0.01 = 1 credit" }),
              t({ fr: "À partir de 150 €/mois", en: "From €150/month" }),
              t({ fr: "Sans frais cachés", en: "No hidden fees" }),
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
              className="group inline-flex items-center gap-2 rounded-full bg-brand px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-brand-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Demander un accès", en: "Request access" })}
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>
        </div>
      </Section>

      {/* ── What spends credits ── */}
      <Section>
        <SectionHead
          mark={t({ fr: "Ce qui consomme des crédits", en: "What spends credits" })}
          title={t({ fr: "Trois choses. Rien de plus.", en: "Three things. Nothing more." })}
        />
        <div className="mt-10 grid gap-6 sm:grid-cols-3">
          {consumers.map((c) => (
            <div key={c.title} className="sov-card rounded-2xl p-6">
              <IconBadge icon={c.icon} />
              <h3 className="font-display mt-5 text-lg leading-snug text-primary">{c.title}</h3>
              <p className="sov-muted mt-2 text-sm leading-relaxed">{c.body}</p>
            </div>
          ))}
        </div>
      </Section>

      {/* ── Choose your budget ── */}
      <Section>
        <SectionHead
          mark={t({ fr: "Votre offre", en: "Your plan" })}
          title={t({
            fr: "Le montant mensuel de votre choix, à partir de 150 €.",
            en: "Any monthly amount you choose, starting at €150.",
          })}
          body={t({
            fr: "Pas de paliers imposés à comparer. Dites-nous combien vous voulez dépenser chaque mois, et nous fixons votre allocation de crédits en conséquence, au même taux de 0,01 € par crédit, que vous dépensiez 150 € ou 5 000 €.",
            en: "No fixed tiers to compare. Tell us what you want to spend each month and we set your credit allowance to match, at the same €0.01-per-credit rate whether you spend €150 or €5,000.",
          })}
        />

        <div className="mt-10 grid gap-5 sm:grid-cols-3">
          {budgetSteps.map((s, i) => (
            <div
              key={s.eur}
              className="sov-card rounded-2xl p-7"
              style={i === 0 ? { borderColor: "var(--sov-seal)", boxShadow: "0 1px 40px var(--sov-wash)" } : undefined}
            >
              {i === 0 && (
                <span
                  className="font-mark inline-block rounded-full px-2.5 py-1 text-[10px] uppercase tracking-[0.16em]"
                  style={{ background: "var(--sov-seal-soft)", color: "var(--sov-seal)" }}
                >
                  {t({ fr: "Point de départ", en: "Starting point" })}
                </span>
              )}
              <p className="font-display mt-4 text-3xl text-primary">
                <span>€{s.eur}</span>
                <span className="sov-muted text-base">/{t({ fr: "mois", en: "mo" })}</span>
              </p>
              <p className="sov-muted mt-2 text-sm">
                {t({ fr: `→ ${s.credits} crédits/mois`, en: `→ ${s.credits} credits/mo` })}
              </p>
            </div>
          ))}
        </div>
        <p className="sov-muted mt-5 text-sm">
          {t({
            fr: "…ou tout montant entre ces paliers, ou au-dessus. Le prix suit exactement ce que vous choisissez.",
            en: "…or anything in between, or above. The price follows exactly what you choose.",
          })}
        </p>
      </Section>

      {/* ── Overage ── */}
      <Section>
        <SectionHead
          mark={t({ fr: "Dépassement", en: "Running over" })}
          title={t({
            fr: "Vous décidez ce qui se passe une fois le plafond atteint.",
            en: "You decide what happens once you hit your cap.",
          })}
        />
        <div className="mt-10 grid gap-6 sm:grid-cols-2">
          <div className="sov-card rounded-2xl p-7">
            <IconBadge icon={Lock} />
            <h3 className="font-display mt-5 text-xl leading-snug text-primary">
              {t({ fr: "Dépassement désactivé par défaut", en: "Overage off by default" })}
            </h3>
            <p className="sov-muted mt-2.5 text-sm leading-relaxed">
              {t({
                fr: "Une fois vos crédits mensuels épuisés, les nouveaux messages sont mis en pause jusqu'au renouvellement, ou jusqu'à ce que vous augmentiez votre plan. Vous ne payez jamais un centime de plus que ce à quoi vous avez souscrit.",
                en: "Once your monthly credits run out, new messages pause until renewal, or until you raise your plan. You're never billed a cent more than you signed up for.",
              })}
            </p>
          </div>
          <div className="sov-card rounded-2xl p-7">
            <IconBadge icon={Unlock} />
            <h3 className="font-display mt-5 text-xl leading-snug text-primary">
              {t({ fr: "Dépassement activé quand vous le souhaitez", en: "Overage on, whenever you want" })}
            </h3>
            <p className="sov-muted mt-2.5 text-sm leading-relaxed">
              {t({
                fr: "Continuez à travailler au-delà de vos crédits mensuels. L'usage supplémentaire est suivi en temps réel et facturé en fin de mois, exactement au même taux de 0,01 € par crédit que votre plan. Aucun tarif de pénalité.",
                en: "Keep working past your monthly credits. Extra usage is tracked in real time and billed at the end of the month, at the exact same €0.01-per-credit rate as your plan. No penalty pricing.",
              })}
            </p>
          </div>
        </div>

        <div className="sov-card-quiet mt-6 flex items-start gap-3 rounded-2xl p-5">
          <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-brand" />
          <p className="text-sm leading-relaxed text-primary">
            {t({
              fr: "Sans frais cachés : le dépassement coûte exactement ce que votre plan coûte déjà, par crédit. Ce que vous voyez est ce que vous payez.",
              en: "No hidden fees: overage costs exactly what your plan already costs, per credit. What you see is what you pay.",
            })}
          </p>
        </div>
      </Section>

      {/* ── Illustrative cost by sovereignty tier ── */}
      <Section>
        <SectionHead
          mark={t({ fr: "À titre indicatif", en: "For illustration" })}
          title={t({
            fr: "Crédits pour 100 messages, par niveau de souveraineté.",
            en: "Credits per 100 messages, by sovereignty tier.",
          })}
          body={t({
            fr: "Chaque niveau va de son modèle le moins cher au plus cher : les modèles souverains UE restent économiques d'un bout à l'autre, tandis que les modèles frontier couvrent un éventail plus large. Le coût réel dans cette fourchette dépend aussi du mode de réponse (rapide, équilibré, approfondi) et de la configuration de chaque agent, visible en temps réel dans votre tableau de bord.",
            en: "Each tier spans its cheapest to priciest model: EU-Sovereign stays economical end to end, while Frontier covers a much wider range. Where you land in that range also depends on response mode (quick, balanced, deep) and how each agent is configured, visible in real time on your usage dashboard.",
          })}
        />

        <div className="mt-10 space-y-6">
          {sovereigntyRanges.map((r) => (
            <div key={r.tier}>
              <div className="mb-1.5 flex items-baseline justify-between gap-4">
                <span className="text-sm text-primary">{r.tier}</span>
                <span className="font-mark tabular-nums sov-muted text-xs">
                  ~{r.min}–{r.max} {t({ fr: "crédits", en: "credits" })}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full" style={{ background: "var(--sov-line)" }}>
                <div
                  className="h-full rounded-full bg-brand"
                  style={{
                    marginLeft: `${(r.min / rangeScaleMax) * 100}%`,
                    width: `${Math.max(((r.max - r.min) / rangeScaleMax) * 100, 3)}%`,
                  }}
                />
              </div>
            </div>
          ))}
        </div>
      </Section>

      {/* ── Close ── */}
      <Section className="!pb-4">
        <div
          className="sov-card rounded-2xl px-8 py-14 text-center sm:px-12"
          style={{ background: "linear-gradient(180deg, var(--sov-wash), transparent), var(--sov-surface)" }}
        >
          <h2 className="font-display mx-auto max-w-2xl text-3xl leading-[1.15] text-primary sm:text-4xl">
            {t({ fr: "Vous voyez votre solde avant d'en manquer.", en: "You see your balance before you run out." })}
          </h2>
          <p className="sov-muted mx-auto mt-4 max-w-xl text-sm leading-relaxed">
            {t({
              fr: "Chaque organisation dispose d'un tableau de bord de crédits en temps réel et d'alertes configurables avant l'épuisement.",
              en: "Every organisation gets a real-time credit dashboard and configurable alerts before running out.",
            })}
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link
              to="/request-access"
              className="group inline-flex items-center gap-2 rounded-full bg-brand px-6 py-3 text-sm font-medium text-white transition-colors hover:bg-brand-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Demander un accès", en: "Request access" })}
              <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
            </Link>
            <Link
              to="/home"
              className="sov-card rounded-full px-5 py-2.5 text-sm text-primary transition-colors hover:border-brand-border hover:bg-brand-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
            >
              {t({ fr: "Retour à l'accueil", en: "Back to home" })}
            </Link>
          </div>
        </div>
      </Section>
    </MarketingLayout>
  );
}
