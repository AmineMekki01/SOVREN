import { createContext, useCallback, useContext, useEffect, useState } from "react";

export type Lang = "fr" | "en";

const STORAGE_KEY = "sovren.lang";

type Ctx = { lang: Lang; setLang: (l: Lang) => void; t: <T>(pair: Record<Lang, T>) => T };

const LangContext = createContext<Ctx | null>(null);

function initialLang(): Lang {
  if (typeof window === "undefined") return "fr";
  const saved = window.localStorage.getItem(STORAGE_KEY);
  if (saved === "fr" || saved === "en") return saved;
  return navigator.language?.toLowerCase().startsWith("fr") ? "fr" : "en";
}

export function LangProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);

  useEffect(() => {
    window.localStorage.setItem(STORAGE_KEY, lang);
    document.documentElement.lang = lang;
  }, [lang]);

  const setLang = useCallback((l: Lang) => setLangState(l), []);
  const t = useCallback(<T,>(pair: Record<Lang, T>): T => pair[lang], [lang]);

  return <LangContext.Provider value={{ lang, setLang, t }}>{children}</LangContext.Provider>;
}

export function useLang(): Ctx {
  const ctx = useContext(LangContext);
  if (!ctx) throw new Error("useLang must be used inside <LangProvider>");
  return ctx;
}