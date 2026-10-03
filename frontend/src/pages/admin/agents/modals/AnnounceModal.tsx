import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Megaphone } from "lucide-react";
import Modal from "@/components/ui/Modal";
import Button from "@/components/ui/Button";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import RichTextEditor, { isRichTextEmpty } from "@/components/RichTextEditor";
import { api } from "@/lib/api";

interface AnnounceModalProps {
  agentSlug: string;
  agentName: string;
  onCancel: () => void;
  onSent: () => void;
}

export default function AnnounceModal({ agentSlug, agentName, onCancel, onSent }: AnnounceModalProps) {
  const { t } = useTranslation("adminAgents");
  const [title, setTitle] = useState(agentName);
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sendKey = useRef<string | null>(null);

  async function send() {
    if (!confirm(t("announceModal.confirm"))) return;
    setSending(true);
    setError(null);
    try {
      sendKey.current ??= crypto.randomUUID();
      await api.broadcastNotification({ title, body, agent_slug: agentSlug }, sendKey.current);
      window.dispatchEvent(new Event("notifications:changed"));
      onSent();
    } catch (e: any) {
      setError(e.message || t("announceModal.failed"));
    } finally {
      setSending(false);
    }
  }

  // Backdrop click, Escape, and the Cancel button all route through this --
  // silently dropping a half-written announcement because the mouse drifted
  // off the modal during a text selection is exactly the kind of "where did
  // my draft go" surprise a confirm here is meant to prevent. Untouched
  // (still-default) state closes immediately since there's nothing to lose.
  function handleClose() {
    const hasDraft = title.trim() !== agentName.trim() || !isRichTextEmpty(body);
    if (hasDraft && !confirm(t("announceModal.discardConfirm"))) return;
    onCancel();
  }

  return (
    <Modal open onClose={handleClose} ariaLabel={t("announceModal.title")} className="max-w-lg">
      <div className="space-y-4 p-6">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-full bg-brand/10">
            <Megaphone className="h-5 w-5 text-brand" />
          </div>
          <div>
            <h2 className="text-lg font-semibold text-primary">{t("announceModal.title")}</h2>
            <p className="text-xs text-tertiary">{t("announceModal.hint")}</p>
          </div>
        </div>

        <Field label={t("announceModal.titleLabel")} htmlFor="announce-modal-title">
          <Input id="announce-modal-title" value={title} onChange={(e) => { setTitle(e.target.value); sendKey.current = null; }} maxLength={200} />
        </Field>
        <Field label={t("announceModal.bodyLabel")} htmlFor="announce-modal-body">
          <RichTextEditor
            id="announce-modal-body"
            ariaLabel={t("announceModal.bodyLabel")}
            value={body}
            onChange={(value) => { setBody(value); sendKey.current = null; }}
            maxLength={10000}
            rows={5}
          />
        </Field>

        {error && <p className="text-xs text-danger">{error}</p>}

        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={handleClose}>{t("announceModal.cancel")}</Button>
          <Button onClick={send} disabled={sending || !title.trim() || isRichTextEmpty(body)}>{t("announceModal.send")}</Button>
        </div>
      </div>
    </Modal>
  );
}
