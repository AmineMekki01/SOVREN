import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Button from "@/components/ui/Button";
import Card from "@/components/ui/Card";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import RichTextEditor, { isRichTextEmpty } from "@/components/RichTextEditor";
import { api } from "@/lib/api";
import NotificationsList from "./NotificationsList";

export default function NotificationsPage() {
  const { t } = useTranslation("admin");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successCount, setSuccessCount] = useState<number | null>(null);
  const [previewCount, setPreviewCount] = useState<number | null>(null);
  const sendKey = useRef<string | null>(null);

  useEffect(() => {
    void api.previewBroadcast().then((result) => setPreviewCount(result.recipients)).catch(() => setPreviewCount(null));
  }, []);

  async function sendAnnouncement() {
    if (!confirm(t("notificationsPage.announceConfirm"))) return;
    setSending(true);
    setError(null);
    setSuccessCount(null);
    try {
      sendKey.current ??= crypto.randomUUID();
      const res = await api.broadcastNotification({ title, body }, sendKey.current);
      setSuccessCount(res.recipients);
      setTitle("");
      setBody("");
      sendKey.current = null;
      window.dispatchEvent(new Event("notifications:changed"));
    } catch (e: any) {
      setError(e.message || t("notificationsPage.announceFailed"));
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="space-y-6">
      <AdminPageHeader title={t("notificationsPage.title")} description={t("notificationsPage.description")} />

      <Card padding="sm" className="space-y-3">
        <h3 className="text-sm font-semibold text-primary">{t("notificationsPage.announceHeading")}</h3>
        <p className="text-xs text-tertiary">{t("notificationsPage.announceHint")}</p>
        <Field label={t("notificationsPage.announceTitleLabel")} htmlFor="announce-title">
          <Input id="announce-title" value={title} onChange={(e) => { setTitle(e.target.value); sendKey.current = null; }} maxLength={200} />
        </Field>
        <Field label={t("notificationsPage.announceBodyLabel")} htmlFor="announce-body">
          <RichTextEditor
            id="announce-body"
            ariaLabel={t("notificationsPage.announceBodyLabel")}
            value={body}
            onChange={(value) => { setBody(value); sendKey.current = null; }}
            maxLength={10000}
            rows={3}
          />
        </Field>
        {error && <p className="text-xs text-danger">{error}</p>}
        {successCount !== null && (
          <p className="text-xs text-success">{t("notificationsPage.announceSuccess", { count: successCount })}</p>
        )}
        {previewCount !== null && <p className="text-xs text-tertiary">{t("notificationsPage.announcePreview", { count: previewCount })}</p>}
        <div className="flex justify-end">
          <Button onClick={sendAnnouncement} disabled={sending || !title.trim() || isRichTextEmpty(body)}>
            {t("notificationsPage.announceSend")}
          </Button>
        </div>
      </Card>

      <NotificationsList category="admin" />
    </div>
  );
}
