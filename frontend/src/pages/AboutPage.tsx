import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";

import MarketingLayout from "@/components/marketing/MarketingChrome";
import { useLang } from "@/lib/i18n";

export default function AboutPage() {
  const { t } = useLang();

  const limits = [
    {
      title: t({ fr: "Les index du web sont américains", en: "The web's indexes are American" }),
      body: t({
        fr: "La recherche web passe par un fournisseur français, mais le web qu'elle interroge ne l'est pas. Vous pouvez la désactiver entièrement, agent par agent.",
        en: "Web search goes through a French provider, but the web it searches is not French. You can switch it off entirely, agent by agent.",
      }),
    },
    {
      title: t({
        fr: "Connecter Notion ne rend pas Notion souverain",
        en: "Connecting Notion does not make Notion sovereign",
      }),
      body: t({
        fr: "Nous lisons les outils que vous utilisez déjà. Ces données vivent chez eux, sous leurs contrats — pas les nôtres.",
        en: "We read the tools you already use. That data lives with them, under their contracts — not ours.",
      }),
    },
    {
      title: t({
        fr: "Les modèles les plus puissants sont américains",
        en: "The strongest models are American",
      }),
      body: t({
        fr: "Vous pouvez avoir la souveraineté juridique, ou le modèle de pointe. Aujourd'hui, pas les deux. Nous vous disons lequel vous utilisez.",
        en: "You can have jurisdictional sovereignty, or the frontier model. Today, not both. We tell you which one you are using.",
      }),
    },
  ];

  return (
    <MarketingLayout>
      {/* ── Position ── */}
      <section className="sov-section mx-auto max-w-3xl px-6 !pt-16 sm:!pt-24">
        <p className="sov-mark sov-reveal">{t({ fr: "Notre position", en: "Our position" })}</p>
        <h1 className="font-display sov-reveal mt-5 text-[2.5rem] leading-[1.08] tracking-tight text-primary sm:text-[3.25rem]">
          {t({
            fr: "La souveraineté est une question de droit, pas de géographie.",
            en: "Sovereignty is a question of law, not geography.",
          })}
        </h1>

        <div className="sov-muted mt-10 space-y-6 text-base leading-relaxed sm:text-lg">
          <p>
            {t({
              fr: "Un centre de données à Paris, exploité par une société américaine, reste accessible au titre du CLOUD Act. La carte dit « France ». Le droit dit autre chose.",
              en: "A datacentre in Paris, operated by an American company, remains reachable under the CLOUD Act. The map says France. The law says otherwise.",
            })}
          </p>
          <p>
            {t({
              fr: "C'est la distinction que la plupart des fournisseurs laissent floue : « données en Europe » et « hors de portée du droit américain » ne sont pas la même promesse. La première s'achète partout. La seconde exige un fournisseur sans société mère américaine.",
              en: "This is the distinction most vendors leave blurred: “data in Europe” and “beyond the reach of US law” are not the same promise. The first can be bought anywhere. The second requires a provider with no American parent company.",
            })}
          </p>
          <p className="text-primary">
            {t({
              fr: "Sovren est construit pour la seconde. Modèles français, infrastructure française, et tout ce qui peut rester chez nous y reste.",
              en: "Sovren is built for the second. French models, French infrastructure, and everything that can stay in-house does.",
            })}
          </p>
        </div>
      </section>

      {/* ── What we don't claim ── */}
      <section className="sov-section mx-auto max-w-3xl px-6">
        <div className="sov-card rounded-2xl p-8 sm:p-10" style={{ borderColor: "var(--sov-seal)" }}>
          <p className="sov-mark sov-seal-text">
            {t({ fr: "Ce que nous ne promettons pas", en: "What we do not claim" })}
          </p>
          <h2 className="font-display mt-4 text-3xl leading-[1.15] text-primary">
            {t({
              fr: "Trois choses que nous ne pouvons pas rendre souveraines.",
              en: "Three things we cannot make sovereign.",
            })}
          </h2>
          <p className="sov-muted mt-4 max-w-xl text-sm leading-relaxed">
            {t({
              fr: "Vous entendrez « pleinement souverain » de la part de plusieurs fournisseurs. Voici où le nôtre s'arrête.",
              en: "You will hear “fully sovereign” from several vendors. Here is where ours stops.",
            })}
          </p>

          <div className="mt-9 space-y-7">
            {limits.map((l) => (
              <article key={l.title} className="sov-rule pt-6 first:border-t-0 first:pt-0">
                <h3 className="font-display text-xl leading-snug text-primary">{l.title}</h3>
                <p className="sov-muted mt-2 text-sm leading-relaxed">{l.body}</p>
              </article>
            ))}
          </div>
        </div>
      </section>

      {/* ── Where we are ── */}
      <section className="sov-section mx-auto max-w-3xl px-6 !pb-4">
        <p className="sov-mark">{t({ fr: "Où nous sommes", en: "Where we are" })}</p>
        <h2 className="font-display mt-4 text-3xl leading-[1.15] text-primary sm:text-4xl">
          {t({ fr: "En France, et cela compte.", en: "In France, and it matters." })}
        </h2>
        <p className="sov-muted mt-5 max-w-xl text-base leading-relaxed">
          {t({
            fr: "Nous sommes une société française. Nos serveurs, nos fournisseurs de modèles et nos recours juridiques le sont aussi. Quand vous demandez sous quelle juridiction vivent vos données, la réponse tient en un mot.",
            en: "We are a French company. Our servers, our model providers and our legal recourse are French too. When you ask which jurisdiction holds your data, the answer is one word.",
          })}
        </p>

        <div className="mt-10 flex flex-wrap items-center gap-3">
          <Link
            to="/request-access"
            className="group inline-flex items-center gap-2 rounded-full bg-brand px-5 py-2.5 text-sm font-medium text-white transition-colors hover:bg-brand-hover focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            {t({ fr: "Demander un accès", en: "Request access" })}
            <ArrowRight className="h-4 w-4 transition-transform group-hover:translate-x-0.5" />
          </Link>
          <Link
            to="/"
            className="sov-card rounded-full px-5 py-2.5 text-sm text-primary transition-colors hover:border-brand-border hover:bg-brand-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand"
          >
            {t({ fr: "Retour à l'accueil", en: "Back to home" })}
          </Link>
        </div>
      </section>
    </MarketingLayout>
  );
}
