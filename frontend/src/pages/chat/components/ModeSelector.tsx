import { useTranslation } from "react-i18next";
import Segmented from "@/components/ui/Segmented";

export type Mode = "auto" | "quick" | "mid" | "deep";

interface ModeSelectorProps {
  selected: Mode;
  onSelect: (mode: Mode) => void;
}

export default function ModeSelector({ selected, onSelect }: ModeSelectorProps) {
  const { t } = useTranslation();

  const options = [
    { value: "auto", label: t("chat.modes.autoLabel") },
    { value: "quick", label: t("chat.modes.quickLabel") },
    { value: "mid", label: t("chat.modes.midLabel") },
    { value: "deep", label: t("chat.modes.deepLabel") },
  ];

  return (
    <Segmented
      options={options}
      value={selected}
      onChange={(v) => onSelect(v as Mode)}
      aria-label={t("chat.modes.ariaLabel")}
    />
  );
}
