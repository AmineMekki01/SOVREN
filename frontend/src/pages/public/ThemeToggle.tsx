import { Moon, Sun } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useTheme } from "@/stores/theme";

export default function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const { t } = useTranslation();

  return (
    <button
      onClick={toggle}
      className="flex h-8 w-8 items-center justify-center rounded-lg text-tertiary transition hover:bg-hover hover:text-secondary"
      aria-label={theme === "dark" ? t("theme.switchToLightMode") : t("theme.switchToDarkMode")}
      title={theme === "dark" ? t("theme.lightMode") : t("theme.darkMode")}
    >
      {theme === "dark" ? (
        <Sun className="h-4 w-4" />
      ) : (
        <Moon className="h-4 w-4" />
      )}
    </button>
  );
}
