import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { LockKeyhole } from "lucide-react";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Modal from "@/components/ui/Modal";
import type { ProjectInput } from "../api";

export default function ProjectEditor({
  initial,
  onSave,
  onClose,
}: {
  initial?: ProjectInput;
  onSave: (value: ProjectInput) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const nameRef = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState<ProjectInput>(
    initial ?? {
      name: "",
      instructions: "",
      context: "",
      memory_enabled: true,
    },
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Mobile drawer cleanup can restore focus after the dialog layout effect.
  useEffect(() => {
    nameRef.current?.focus();
  }, []);
  return (
    <Modal
      open
      initialFocusRef={nameRef}
      onClose={() => {
        if (!busy) onClose();
      }}
      title={t(initial ? "projects.settings" : "projects.create")}
    >
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try {
            await onSave(value);
            onClose();
          } catch (e) {
            setError(e instanceof Error ? e.message : t("projects.failed"));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-5 px-5 py-5 sm:px-6">
          <p className="text-sm leading-relaxed text-secondary">
            {t("projects.editorIntro")}
          </p>
          <div>
            <label
              htmlFor="project-name"
              className="mb-1.5 block text-xs font-medium text-primary"
            >
              {t("projects.name")}
            </label>
            <Input
              id="project-name"
              ref={nameRef}
              required
              maxLength={100}
              placeholder={t("projects.namePlaceholder")}
              value={value.name}
              onChange={(e) => setValue({ ...value, name: e.target.value })}
              className="h-10"
            />
          </div>
          <div>
            <label
              htmlFor="project-instructions"
              className="mb-1.5 block text-xs font-medium text-primary"
            >
              {t("projects.instructions")}
            </label>
            <Textarea
              id="project-instructions"
              rows={3}
              maxLength={6000}
              placeholder={t("projects.instructionsPlaceholder")}
              value={value.instructions}
              onChange={(e) =>
                setValue({ ...value, instructions: e.target.value })
              }
              aria-describedby="project-instructions-hint"
              className="min-h-22 resize-y"
            />
            <p
              id="project-instructions-hint"
              className="mt-1.5 text-xs leading-relaxed text-secondary"
            >
              {t("projects.instructionsHint")}
            </p>
          </div>
          <div>
            <label
              htmlFor="project-context"
              className="mb-1.5 block text-xs font-medium text-primary"
            >
              {t("projects.context")}
            </label>
            <Textarea
              id="project-context"
              rows={3}
              maxLength={12000}
              placeholder={t("projects.contextPlaceholder")}
              value={value.context}
              onChange={(e) => setValue({ ...value, context: e.target.value })}
              aria-describedby="project-context-hint"
              className="min-h-22 resize-y"
            />
            <p
              id="project-context-hint"
              className="mt-1.5 text-xs leading-relaxed text-secondary"
            >
              {t("projects.contextHint")}
            </p>
          </div>
          <div className="rounded-xl border border-line bg-hover p-3">
            <label className="flex items-start gap-2.5 text-sm font-medium leading-5 text-primary">
              <input
                type="checkbox"
                className="mt-0.5 h-4 w-4 shrink-0 accent-brand"
                checked={value.memory_enabled}
                onChange={(e) =>
                  setValue({ ...value, memory_enabled: e.target.checked })
                }
              />
              {t("projects.memoryEnabled")}
            </label>
            <p className="mt-1.5 pl-6.5 text-xs leading-relaxed text-secondary">
              {t("projects.editorMemoryHint")}
            </p>
          </div>
          <p className="flex items-start gap-2 text-xs leading-relaxed text-secondary">
            <LockKeyhole
              aria-hidden="true"
              className="mt-0.5 h-3.5 w-3.5 shrink-0"
            />
            {t("projects.private")}
          </p>
          {error && (
            <p
              role="alert"
              className="rounded-lg bg-danger-soft p-3 text-sm text-danger"
            >
              {error}
            </p>
          )}
        </div>
        <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3.5 sm:px-6">
          <Button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="min-h-9"
          >
            {t("projects.cancel")}
          </Button>
          <Button
            type="submit"
            variant="primary"
            disabled={busy || !value.name.trim()}
            className="min-h-9"
          >
            {t(busy ? "projects.saving" : "projects.save")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
