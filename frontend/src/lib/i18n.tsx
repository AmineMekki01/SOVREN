import { useEffect } from "react";
import i18next from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next, useTranslation } from "react-i18next";

import enCommon from "@/locales/en/common.json";
import frCommon from "@/locales/fr/common.json";
import enAdminAgents from "@/locales/en/adminAgents.json";
import frAdminAgents from "@/locales/fr/adminAgents.json";
import enAdmin from "@/locales/en/admin.json";
import frAdmin from "@/locales/fr/admin.json";
import enPlatform from "@/locales/en/platform.json";
import frPlatform from "@/locales/fr/platform.json";

export type Lang = "fr" | "en";

const STORAGE_KEY = "sovren.lang";

i18next
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources: {
      en: { common: enCommon, adminAgents: enAdminAgents, admin: enAdmin, platform: enPlatform },
      fr: { common: frCommon, adminAgents: frAdminAgents, admin: frAdmin, platform: frPlatform },
    },
    ns: ["common", "adminAgents", "admin", "platform"],
    fallbackLng: "fr",
    defaultNS: "common",
    supportedLngs: ["fr", "en"],
    nonExplicitSupportedLngs: true,
    detection: {
      order: ["localStorage", "navigator"],
      lookupLocalStorage: STORAGE_KEY,
      caches: ["localStorage"],
    },
    interpolation: { escapeValue: false },
  });

export default i18next;

/** Normalises i18next's language tag (which may carry a region, e.g. "en-US")
 * down to the two locales this app actually ships. */
function toLang(tag: string | undefined): Lang {
  return tag?.toLowerCase().startsWith("fr") ? "fr" : "en";
}

/**
 * Back-compat wrapper: every call site that pre-dates the react-i18next
 * migration (the marketing pages) uses `t({fr, en})` inline pairs rather than
 * catalog keys. Reimplemented on top of react-i18next's `useTranslation` so
 * both mechanisms share the same underlying language state (and therefore
 * the same persistence/detection) without forcing a rewrite of those pages.
 */
export function useLang(): { lang: Lang; setLang: (l: Lang) => void; t: <T>(pair: Record<Lang, T>) => T } {
  const { i18n } = useTranslation();
  const lang = toLang(i18n.language);

  return {
    lang,
    setLang: (l: Lang) => {
      void i18n.changeLanguage(l);
    },
    t: <T,>(pair: Record<Lang, T>): T => pair[lang],
  };
}

/** No longer holds state itself (i18next's instance above is the single
 * source of truth) -- kept so existing `<LangProvider>` usage in main.tsx
 * doesn't need to change, and to keep `<html lang>` in sync for a11y/SEO. */
export function LangProvider({ children }: { children: React.ReactNode }) {
  const { lang } = useLang();

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  return <>{children}</>;
}
