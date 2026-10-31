import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { HardDrive, Save } from "lucide-react";
import { api, type Connector, type UploadSettings } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Modal from "@/components/ui/Modal";

export default function AdminUploadSettings() {
  const { t } = useTranslation("admin");
  const [settings, setSettings] = useState<UploadSettings | null>(null);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [disableConfirmOpen, setDisableConfirmOpen] = useState(false);
  const [disableConfirmed, setDisableConfirmed] = useState(false);

  useEffect(() => {
    Promise.all([
      api.getUploadSettings(),
      api.listConnectors(),
    ])
      .then(([s, c]) => {
        setSettings(s);
        setConnectors(c.filter((x) => x.connector_type === "s3"));
        setLoading(false);
      })
      .catch(() => {
        setError(t("uploadSettings.loadFailed"));
        setLoading(false);
      });
  }, []);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center text-secondary">
        <HardDrive className="mr-2 h-4 w-4 animate-spin" />
        {t("uploadSettings.loading")}
      </div>
    );
  }

  if (!settings) {
    return <div className="text-danger">{error || t("uploadSettings.unableToLoad")}</div>;
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateUploadSettings({
        enabled: settings.enabled,
        confirm_disable: disableConfirmed || undefined,
        s3_connector_id: settings.s3_connector_id,
        s3_bucket: settings.s3_bucket,
        s3_base_prefix: settings.s3_base_prefix,
        retention_days: settings.retention_days,
        max_file_size_mb: settings.max_file_size_mb,
        encryption: settings.encryption,
      });
      setSettings(updated);
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : t("uploadSettings.saveFailed");
      setError(detail);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto max-w-2xl">
      <AdminPageHeader
        title={t("uploadSettings.title")}
        description={t("uploadSettings.description")}
        icon={HardDrive}
        iconColor="text-success"
        iconBg="bg-success-soft"
      />

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}

      <form onSubmit={handleSave} className="space-y-6">
        <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm transition hover:border-line/60">
          <label className="flex cursor-pointer items-center gap-3">
            <input
              type="checkbox"
              checked={settings.enabled}
              onChange={(e) => {
                if (e.target.checked) {
                  setSettings((s) => (s ? { ...s, enabled: true } : s));
                  setDisableConfirmed(false);
                } else if (settings.enabled) {
                  setDisableConfirmOpen(true);
                }
              }}
              className="h-4 w-4 rounded border-line bg-hover text-brand focus:ring-brand"
            />
            <div>
              <span className="block text-sm font-medium text-primary">{t("uploadSettings.enableUploads")}</span>
              <span className="block text-xs text-tertiary">
                {t("uploadSettings.enableUploadsHint")}
              </span>
            </div>
          </label>
        </div>

        <div className="rounded-2xl border border-line/60 bg-card p-5 space-y-4 shadow-sm backdrop-blur-sm transition hover:border-line/60">
          <h2 className="text-sm font-semibold text-primary">{t("uploadSettings.s3Destination")}</h2>

          <div>
            <label className="mb-1.5 block text-xs font-medium text-secondary">
              {t("uploadSettings.s3Connector")}
            </label>
            <select
              value={settings.s3_connector_id ?? ""}
              onChange={(e) =>
                setSettings((s) =>
                  s ? { ...s, s3_connector_id: e.target.value || null } : s
                )
              }
              className="w-full rounded-xl border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
            >
              <option value="">{t("uploadSettings.selectS3Connector")}</option>
              {connectors.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.slug})
                </option>
              ))}
            </select>
            {connectors.length === 0 && (
              <p className="mt-1 text-xs text-danger">
                {t("uploadSettings.noS3Connectors")}
              </p>
            )}
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-secondary">{t("uploadSettings.bucket")}</label>
              <input
                type="text"
                value={settings.s3_bucket}
                onChange={(e) =>
                  setSettings((s) => (s ? { ...s, s3_bucket: e.target.value } : s))
                }
                placeholder={t("uploadSettings.bucketPlaceholder")}
                className="w-full rounded-xl border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-secondary">
                {t("uploadSettings.basePrefix")}
              </label>
              <input
                type="text"
                value={settings.s3_base_prefix}
                onChange={(e) =>
                  setSettings((s) => (s ? { ...s, s3_base_prefix: e.target.value } : s))
                }
                placeholder={t("uploadSettings.basePrefixPlaceholder")}
                className="w-full rounded-xl border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
              />
            </div>
          </div>
        </div>

        <div className="rounded-2xl border border-line/60 bg-card p-5 space-y-4 shadow-sm backdrop-blur-sm transition hover:border-line/60">
          <h2 className="text-sm font-semibold text-primary">{t("uploadSettings.policy")}</h2>

          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="mb-1.5 block text-xs font-medium text-secondary">
                {t("uploadSettings.retentionDays")}
              </label>
              <input
                type="number"
                min={0}
                max={365}
                value={settings.retention_days}
                onChange={(e) =>
                  setSettings((s) =>
                    s ? { ...s, retention_days: parseInt(e.target.value, 10) || 0 } : s
                  )
                }
                className="w-full rounded-xl border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
              />
              <p className="mt-1 text-[11px] text-tertiary">{t("uploadSettings.keepForever")}</p>
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-secondary">
                {t("uploadSettings.maxFileSizeMb")}
              </label>
              <input
                type="number"
                min={1}
                max={500}
                value={settings.max_file_size_mb}
                onChange={(e) =>
                  setSettings((s) =>
                    s ? { ...s, max_file_size_mb: parseInt(e.target.value, 10) || 25 } : s
                  )
                }
                className="w-full rounded-xl border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-secondary">
                {t("uploadSettings.encryption")}
              </label>
              <select
                value={settings.encryption}
                onChange={(e) =>
                  setSettings((s) => (s ? { ...s, encryption: e.target.value } : s))
                }
                className="w-full rounded-xl border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 focus:ring-2 focus:ring-brand/10"
              >
                <option value="AES256">SSE-S3 (AES256)</option>
                <option value="aws:kms">SSE-KMS</option>
              </select>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-end gap-3">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-br from-action to-violet-600 px-4 py-2 text-sm font-medium text-white transition hover:from-action-hover hover:to-violet-600 disabled:opacity-50 shadow-lg shadow-brand/15"
          >
            <Save className="h-4 w-4" />
            {saving ? t("uploadSettings.saving") : t("uploadSettings.saveSettings")}
          </button>
        </div>
      </form>
      <Modal open={disableConfirmOpen} onClose={() => setDisableConfirmOpen(false)} title={t("uploadSettings.disableTitle")}>
        <div className="space-y-4 p-4">
          <p className="m-0 text-sm text-secondary">{t("uploadSettings.disableWarning")}</p>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" className="rounded-lg border border-line px-3 py-2 text-sm text-secondary" onClick={() => setDisableConfirmOpen(false)}>{t("uploadSettings.cancel")}</button>
            <button type="button" className="rounded-lg bg-danger px-3 py-2 text-sm font-medium text-white" onClick={() => {
              setSettings((s) => (s ? { ...s, enabled: false } : s));
              setDisableConfirmed(true);
              setDisableConfirmOpen(false);
            }}>{t("uploadSettings.disableConfirm")}</button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
