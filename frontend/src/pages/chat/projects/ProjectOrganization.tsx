import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import Modal from "@/components/ui/Modal";
import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";
import type { Conversation, ConversationFolder, Project } from "../api";

export function ProjectFolderEditor({
  folder,
  onSave,
  onClose,
}: {
  folder?: ConversationFolder;
  onSave: (name: string) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [name, setName] = useState(folder?.name ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    input.current?.focus();
  }, []);
  return (
    <Modal
      open
      initialFocusRef={input}
      title={t(folder ? "projects.renameFolder" : "projects.createFolder")}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          try {
            await onSave(name.trim());
            onClose();
          } catch (e) {
            setError(e instanceof Error ? e.message : t("projects.failed"));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-3 p-5">
          <label className="block text-sm font-medium text-primary">
            {t("projects.folderName")}
            <Input
              ref={input}
              required
              maxLength={100}
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-2 h-10"
            />
          </label>
          <p className="text-xs leading-relaxed text-secondary">
            {t("projects.folderContextHint")}
          </p>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <Button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="min-h-10"
          >
            {t("projects.cancel")}
          </Button>
          <Button
            type="submit"
            variant="primary"
            disabled={busy || !name.trim()}
            className="min-h-10"
          >
            {t(busy ? "projects.saving" : "projects.save")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export function ProjectTransferDialog({
  conversation,
  projects,
  onConfirm,
  onClose,
}: {
  conversation: Conversation;
  projects: Project[];
  onConfirm: (projectId: string) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const choices = projects.filter(
    (project) => project.id !== conversation.project_id,
  );
  const [destination, setDestination] = useState(choices[0]?.id ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const cancel = useRef<HTMLButtonElement>(null);
  return (
    <Modal
      open
      initialFocusRef={cancel}
      title={t(
        conversation.project_id
          ? "projects.moveProject"
          : "projects.addToProject",
      )}
      onClose={() => {
        if (!busy) onClose();
      }}
    >
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          setBusy(true);
          setError("");
          try {
            await onConfirm(destination);
            onClose();
          } catch (e) {
            setError(e instanceof Error ? e.message : t("projects.failed"));
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="space-y-4 p-5">
          <p className="break-words text-sm font-medium text-primary">
            {conversation.title || t("projects.untitled")}
          </p>
          <label className="block text-sm text-primary">
            {t("projects.destination")}
            <select
              required
              value={destination}
              onChange={(event) => setDestination(event.target.value)}
              className="mt-2 min-h-10 w-full rounded-lg border border-line bg-card px-3 text-sm"
            >
              {choices.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </label>
          <p className="text-sm leading-relaxed text-secondary">
            {t("projects.transferHint")}
          </p>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-line px-5 py-3">
          <button
            ref={cancel}
            type="button"
            disabled={busy}
            onClick={onClose}
            className="min-h-10 rounded-lg border border-line px-3 text-sm text-primary disabled:opacity-50"
          >
            {t("projects.cancel")}
          </button>
          <Button
            type="submit"
            variant="primary"
            disabled={busy || !destination}
            className="min-h-10"
          >
            {t(busy ? "projects.working" : "projects.moveChat")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
