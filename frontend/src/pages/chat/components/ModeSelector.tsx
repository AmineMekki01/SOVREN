import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Bolt, Brain, Check, ChevronDown, Layers, Zap } from "lucide-react";

export type Mode = "auto" | "quick" | "mid" | "deep";

interface ModeOption {
  value: Mode;
  labelKey: string;
  descriptionKey: string;
  icon: React.ReactNode;
}

const MODES: ModeOption[] = [
  {
    value: "auto",
    labelKey: "chat.modes.autoLabel",
    descriptionKey: "chat.modes.autoDescription",
    icon: <Zap className="h-3.5 w-3.5 text-emerald-400" />,
  },
  {
    value: "quick",
    labelKey: "chat.modes.quickLabel",
    descriptionKey: "chat.modes.quickDescription",
    icon: <Bolt className="h-3.5 w-3.5 text-amber-400" />,
  },
  {
    value: "mid",
    labelKey: "chat.modes.midLabel",
    descriptionKey: "chat.modes.midDescription",
    icon: <Layers className="h-3.5 w-3.5 text-sky-400" />,
  },
  {
    value: "deep",
    labelKey: "chat.modes.deepLabel",
    descriptionKey: "chat.modes.deepDescription",
    icon: <Brain className="h-3.5 w-3.5 text-indigo-400" />,
  },
];

interface ModeSelectorProps {
  selected: Mode;
  onSelect: (mode: Mode) => void;
}

export default function ModeSelector({ selected, onSelect }: ModeSelectorProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const current = MODES.find((m) => m.value === selected) ?? MODES[0];

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1.5 rounded-xl border border-line/80 bg-card px-2.5 py-1.5 text-xs font-medium text-secondary transition-all hover:bg-hover hover:border-line"
      >
        {current.icon}
        {t(current.labelKey)}
        <ChevronDown className={`h-3 w-3 text-tertiary transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && (
        <div className="animate-scale-in absolute right-0 top-full z-10 mt-2 w-60 overflow-hidden rounded-2xl border border-line/80 bg-popover backdrop-blur-md shadow-2xl shadow-black/40">
          <div className="py-1">
            {MODES.map((m) => (
              <button
                key={m.value}
                onClick={() => {
                  onSelect(m.value);
                  setOpen(false);
                }}
                className={`flex w-full items-start gap-2.5 px-3 py-2.5 text-left transition ${
                  m.value === selected ? "bg-brand/10" : "hover:bg-hover"
                }`}
              >
                <div className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md ${
                  m.value === selected ? "bg-brand/15" : "bg-hover"
                }`}>
                  {m.icon}
                </div>
                <div className="min-w-0 flex-1">
                  <p className={`text-sm font-medium ${m.value === selected ? "text-brand" : "text-primary"}`}>{t(m.labelKey)}</p>
                  <p className="truncate text-[11px] text-tertiary">{t(m.descriptionKey)}</p>
                </div>
                {m.value === selected && (
                  <Check className="mt-1 h-3.5 w-3.5 shrink-0 text-brand" />
                )}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
