import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router-dom";
import { ShieldCheck } from "lucide-react";

import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";

export default function AdminSso() {
  const { t } = useTranslation("admin");
  const auth = useAuth();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<"success" | "failure" | null>(null);

  const [providerName, setProviderName] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [clientSecretSet, setClientSecretSet] = useState(false);
  const [issuerUrl, setIssuerUrl] = useState("");
  const [enabled, setEnabled] = useState(false);

  useEffect(() => {
    api
      .getSsoSettings()
      .then((data) => {
        setProviderName(data.provider_name);
        setClientId(data.client_id);
        setClientSecretSet(data.client_secret_set);
        setIssuerUrl(data.issuer_url);
        setEnabled(data.enabled);
      })
      .catch(() => setError(t("sso.loadFailed")))
      .finally(() => setLoading(false));
  }, [t]);

  async function handleSave() {
    setSaving(true);
    setSaveMessage("");
    setError("");
    try {
      const updated = await api.updateSsoSettings({
        provider_name: providerName,
        client_id: clientId,
        client_secret: clientSecret || null,
        issuer_url: issuerUrl,
        enabled,
      });
      setClientSecretSet(updated.client_secret_set);
      setClientSecret("");
      setSaveMessage(t("sso.saveSuccess"));
    } catch {
      setError(t("sso.saveFailed"));
    } finally {
      setSaving(false);
    }
  }

  async function handleTest() {
    setTesting(true);
    setTestResult(null);
    try {
      const result = await api.testSsoConnection(issuerUrl);
      setTestResult(result.ok ? "success" : "failure");
    } catch {
      setTestResult("failure");
    } finally {
      setTesting(false);
    }
  }

  if (!auth.isAdmin()) {
    return <Navigate to="/admin" replace />;
  }

  if (loading) {
    return <div className="p-8 text-sm text-secondary">{t("users.loading")}</div>;
  }

  return (
    <div>
      <AdminPageHeader
        title={t("sso.title")}
        description={t("sso.description")}
        icon={ShieldCheck}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      />

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}
      {saveMessage && (
        <div className="mb-4 rounded-lg border border-success/30 bg-success-soft px-4 py-3 text-sm text-success">
          {saveMessage}
        </div>
      )}

      <div className="max-w-lg space-y-4 rounded-2xl border border-line/60 bg-card p-5 shadow-sm">
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium text-secondary">{t("sso.providerNameLabel")}</span>
          <input
            value={providerName}
            onChange={(e) => setProviderName(e.target.value)}
            placeholder={t("sso.providerNamePlaceholder")}
            className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none focus:ring-2 focus:ring-brand/30"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium text-secondary">{t("sso.clientIdLabel")}</span>
          <input
            value={clientId}
            onChange={(e) => setClientId(e.target.value)}
            className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none focus:ring-2 focus:ring-brand/30"
          />
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium text-secondary">{t("sso.clientSecretLabel")}</span>
          <input
            type="password"
            value={clientSecret}
            onChange={(e) => setClientSecret(e.target.value)}
            placeholder={t("sso.clientSecretPlaceholder")}
            className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none focus:ring-2 focus:ring-brand/30"
          />
          {clientSecretSet && (
            <span className="mt-1 block text-[11px] text-tertiary">{t("sso.clientSecretAlreadySet")}</span>
          )}
        </label>
        <label className="block">
          <span className="mb-1.5 block text-xs font-medium text-secondary">{t("sso.issuerUrlLabel")}</span>
          <input
            value={issuerUrl}
            onChange={(e) => setIssuerUrl(e.target.value)}
            placeholder="https://your-tenant.okta.com"
            className="w-full rounded-lg border border-line/60 bg-canvas px-3 py-2 text-sm text-primary outline-none focus:ring-2 focus:ring-brand/30"
          />
        </label>
        <label className="flex items-center gap-2 text-sm text-secondary">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          {t("sso.enabledLabel")}
        </label>

        <div className="flex items-center gap-3 pt-2">
          <button
            onClick={handleTest}
            disabled={testing || !issuerUrl}
            className="rounded-lg border border-line/60 bg-card px-3 py-2 text-xs text-secondary transition hover:bg-hover disabled:opacity-50"
          >
            {testing ? t("sso.testing") : t("sso.testConnection")}
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="rounded-lg bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand/90 disabled:opacity-50"
          >
            {saving ? t("sso.saving") : t("sso.save")}
          </button>
          {testResult === "success" && (
            <span className="text-xs text-success">{t("sso.testSuccess")}</span>
          )}
          {testResult === "failure" && (
            <span className="text-xs text-danger">{t("sso.testFailure")}</span>
          )}
        </div>
      </div>
    </div>
  );
}
