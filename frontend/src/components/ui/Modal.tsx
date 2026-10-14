import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";
import { cn } from "./cn";
import { useTranslation } from "react-i18next";

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title?: string;
  ariaLabel?: string;
  children: ReactNode;
  className?: string;
  overlayClassName?: string;
}

export default function Modal({ open, onClose, title, ariaLabel, children, className, overlayClassName }: ModalProps) {
  const { t } = useTranslation();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className={cn("viewport-overlay fixed inset-0 z-70 flex items-center justify-center overflow-y-auto bg-black/50 p-3 sm:p-4", overlayClassName)}
      onClick={onClose}
    >
      <div
        className={cn("viewport-dialog min-w-0 w-full max-w-lg overflow-y-auto rounded-2xl border border-line bg-card shadow-2xl", className)}
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-label={title ?? ariaLabel}
      >
        {title && (
          <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-3.5">
            <h2 className="text-sm font-semibold text-primary">{title}</h2>
            <button
              onClick={onClose}
              className="p-1 text-tertiary transition hover:bg-hover hover:text-secondary"
              aria-label={t("actions.close")}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        )}
        {children}
      </div>
    </div>
  );
}
