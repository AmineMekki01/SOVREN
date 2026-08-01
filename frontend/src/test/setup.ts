import "@testing-library/jest-dom";
import { vi } from "vitest";

vi.mock("react-i18next", () => ({
  // `lib/i18n.tsx` calls `i18next.use(initReactI18next)` at import time; any
  // test that transitively imports it (e.g. via stores/auth.ts) needs a
  // stand-in plugin object here, or i18next throws on the missing export.
  initReactI18next: { type: "3rdParty", init: () => {} },
  useTranslation: () => ({ t: (key: string) => key }),
}));
