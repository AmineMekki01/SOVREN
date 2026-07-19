import { useLang } from "@/lib/i18n";

/** FR | EN toggle. Shared by the marketing chrome and the authenticated
 * admin/platform consoles -- all backed by the same i18next instance. */
export default function LangSwitch({ onChange }: { onChange?: (lang: "fr" | "en") => void }) {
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
            onClick={() => {
              setLang(code);
              onChange?.(code);
            }}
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
