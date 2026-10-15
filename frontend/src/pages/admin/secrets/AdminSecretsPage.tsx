import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { KeyRound, Loader2, Pencil, Plus, RefreshCw, Save, Trash2, X } from "lucide-react";
import { api, type Secret, type SecretCreate } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Textarea from "@/components/ui/Textarea";
import { SECRET_TYPES, SECRET_TYPE_LABELS, SECRET_TYPE_SCHEMAS, type SecretType } from "@/lib/secretSchemas";

function SecretTypeBadge({ type }: { type: string }) {
  const colors: Record<string, string> = {
    notion: "bg-brand/10 text-brand border-brand/20",
    jira: "bg-sky-500/10 text-sky-800 dark:text-sky-300 border-sky-500/20",
    s3: "bg-warning-soft text-warning border-warning/20",
    gdrive: "bg-green-500/10 text-green-800 dark:text-green-300 border-green-500/20",
    slack: "bg-fuchsia-500/10 text-fuchsia-800 dark:text-fuchsia-300 border-fuchsia-500/20",
    snowflake: "bg-cyan-500/10 text-cyan-800 dark:text-cyan-300 border-cyan-500/20",
    custom: "bg-hover text-secondary border-line",
  };
  return (
    <span
      className={
        "text-[10px] uppercase font-semibold tracking-wide rounded-md px-2 py-0.5 border " +
        (colors[type.toLowerCase()] || "bg-hover text-secondary border-line")
      }
    >
      {SECRET_TYPE_LABELS[type as SecretType] || type}
    </span>
  );
}

const inputClass =
  "w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition";

interface CustomField {
  key: string;
  value: string;
}

function CredentialFields({
  secretType,
  values,
  onChange,
  customFields,
  onCustomFieldsChange,
  isEdit,
  t,
}: {
  secretType: SecretType;
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
  customFields: CustomField[];
  onCustomFieldsChange: (fields: CustomField[]) => void;
  isEdit: boolean;
  t: TFunction;
}) {
  const schema = SECRET_TYPE_SCHEMAS[secretType];

  if (!schema) {
    // custom type: freeform key/value rows
    return (
      <div className="space-y-2">
        {customFields.map((f, i) => (
          <div key={i} className="flex items-end gap-2">
            <label className="flex-1 block">
              <span className="text-xs font-medium text-secondary">{t("secrets.key")}</span>
              <input
                value={f.key}
                onChange={(e) => {
                  const next = [...customFields];
                  next[i] = { ...next[i], key: e.target.value };
                  onCustomFieldsChange(next);
                }}
                className={`${inputClass} mt-1`}
              />
            </label>
            <label className="flex-1 block">
              <span className="text-xs font-medium text-secondary">{t("secrets.value")}</span>
              <input
                value={f.value}
                onChange={(e) => {
                  const next = [...customFields];
                  next[i] = { ...next[i], value: e.target.value };
                  onCustomFieldsChange(next);
                }}
                placeholder={isEdit ? t("secrets.leaveBlankToKeep") : undefined}
                type="password"
                className={`${inputClass} mt-1`}
              />
            </label>
            <button
              type="button"
              onClick={() => onCustomFieldsChange(customFields.filter((_, idx) => idx !== i))}
              className="shrink-0 rounded-md p-2 text-tertiary hover:text-danger hover:bg-danger-soft transition"
              aria-label={t("secrets.removeField")}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={() => onCustomFieldsChange([...customFields, { key: "", value: "" }])}
          className="flex items-center gap-1.5 text-xs text-brand hover:underline"
        >
          <Plus className="h-3 w-3" />
          {t("secrets.addField")}
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {schema.map((field) => (
        <label key={field.key} className="block">
          <span className="text-xs font-medium text-secondary">
            {field.label}
            {!field.required && ` ${t("secrets.optional")}`}
          </span>
          {field.key === "private_key" ? (
            <Textarea
              value={values[field.key] ?? ""}
              onChange={(e) => onChange(field.key, e.target.value)}
              placeholder={isEdit ? t("secrets.leaveBlankToKeepShort") : "-----BEGIN PRIVATE KEY-----"}
              className="mt-1 min-h-32"
            />
          ) : (
            <input
              value={values[field.key] ?? ""}
              onChange={(e) => onChange(field.key, e.target.value)}
              placeholder={isEdit && field.sensitive ? t("secrets.leaveBlankToKeepShort") : undefined}
              type={field.sensitive ? "password" : "text"}
              className={`${inputClass} mt-1`}
            />
          )}
        </label>
      ))}
    </div>
  );
}

export default function AdminSecrets() {
  const { t } = useTranslation("admin");
  const [secrets, setSecrets] = useState<Secret[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [showForm, setShowForm] = useState(false);
  const [form, setForm] = useState({ slug: "", name: "", secret_type: "jira" as SecretType });
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [formCustomFields, setFormCustomFields] = useState<CustomField[]>([]);

  const [editingSlug, setEditingSlug] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editValues, setEditValues] = useState<Record<string, string>>({});
  const [editCustomFields, setEditCustomFields] = useState<CustomField[]>([]);
  const [editSecretType, setEditSecretType] = useState<SecretType>("jira");

  const refresh = async () => {
    setLoading(true);
    setError(null);
    try {
      setSecrets(await api.listSecrets());
    } catch (e: any) {
      setError(e.message || t("secrets.loadFailed"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  const resetForm = () => {
    setForm({ slug: "", name: "", secret_type: "jira" });
    setFormValues({});
    setFormCustomFields([]);
  };

  const buildCredentials = (values: Record<string, string>, customFields: CustomField[], secretType: SecretType) => {
    if (!SECRET_TYPE_SCHEMAS[secretType]) {
      return Object.fromEntries(customFields.filter((f) => f.key.trim()).map((f) => [f.key.trim(), f.value]));
    }
    return Object.fromEntries(Object.entries(values).filter(([, v]) => v !== ""));
  };

  const create = async () => {
    if (!form.slug.trim() || !form.name.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const body: SecretCreate = {
        slug: form.slug,
        name: form.name,
        secret_type: form.secret_type,
        credentials: buildCredentials(formValues, formCustomFields, form.secret_type),
      };
      await api.createSecret(body);
      setShowForm(false);
      resetForm();
      await refresh();
    } catch (e: any) {
      setError(e.message || t("secrets.createFailed"));
    } finally {
      setSaving(false);
    }
  };

  const startEdit = async (secret: Secret) => {
    setError(null);
    try {
      const detail = await api.getSecret(secret.slug);
      setEditingSlug(secret.slug);
      setEditName(detail.name);
      setEditSecretType(detail.secret_type as SecretType);
      setEditValues(detail.non_sensitive_credentials as Record<string, string>);
      setEditCustomFields([]);
    } catch (e: any) {
      setError(e.message || t("secrets.loadDetailFailed"));
    }
  };

  const saveEdit = async () => {
    if (!editingSlug) return;
    setSaving(true);
    setError(null);
    try {
      await api.updateSecret(editingSlug, {
        name: editName,
        credentials: buildCredentials(editValues, editCustomFields, editSecretType),
      });
      setEditingSlug(null);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("secrets.updateFailed"));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (slug: string) => {
    if (!confirm(t("secrets.deleteConfirm"))) return;
    setError(null);
    try {
      await api.deleteSecret(slug);
      await refresh();
    } catch (e: any) {
      setError(e.message || t("secrets.deleteFailed"));
    }
  };

  return (
    <div>
      <AdminPageHeader
        title={t("secrets.title")}
        description={t("secrets.description")}
        icon={KeyRound}
        iconColor="text-amber-400"
        iconBg="bg-amber-500/10"
      >
        <button
          onClick={() => {
            setShowForm((s) => !s);
            setEditingSlug(null);
          }}
          className="flex items-center gap-1.5 text-sm bg-action from-action to-violet-600 hover:from-action-hover hover:to-violet-600 px-3 py-2 rounded-lg font-medium text-white transition shadow-lg shadow-brand/15"
        >
          <Plus className="h-3.5 w-3.5" />
          {showForm ? t("secrets.cancel") : t("secrets.addSecret")}
        </button>
        <button
          onClick={refresh}
          className="flex items-center gap-1.5 text-sm bg-card hover:bg-hover border border-line/60 px-3 py-2 rounded-lg transition"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          {t("secrets.refresh")}
        </button>
      </AdminPageHeader>

      {error && (
        <div className="flex items-center gap-3 rounded-lg border border-danger/30 bg-danger-soft text-danger text-sm px-4 py-2.5 mb-4">
          <span className="flex-1">{error}</span>
          <button
            onClick={refresh}
            className="shrink-0 rounded-md border border-danger/30 px-2.5 py-1 text-xs font-medium transition hover:bg-danger/10"
          >
            {t("secrets.retry")}
          </button>
        </div>
      )}

      {showForm && (
        <div className="rounded-2xl border border-line/60 bg-card p-5 mb-6 space-y-3 max-w-lg shadow-sm">
          <h2 className="font-medium text-primary">{t("secrets.newSecret")}</h2>
          <input
            value={form.slug}
            onChange={(e) => setForm({ ...form, slug: e.target.value })}
            placeholder={t("secrets.slugPlaceholder")}
            className={inputClass}
          />
          <input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder={t("secrets.namePlaceholder")}
            className={inputClass}
          />
          <select
            value={form.secret_type}
            onChange={(e) => {
              setForm({ ...form, secret_type: e.target.value as SecretType });
              setFormValues({});
              setFormCustomFields([]);
            }}
            className={inputClass}
          >
            {SECRET_TYPES.map((t) => (
              <option key={t} value={t}>
                {SECRET_TYPE_LABELS[t]}
              </option>
            ))}
          </select>
          <CredentialFields
            secretType={form.secret_type}
            values={formValues}
            onChange={(key, value) => setFormValues({ ...formValues, [key]: value })}
            customFields={formCustomFields}
            onCustomFieldsChange={setFormCustomFields}
            isEdit={false}
            t={t}
          />
          <button
            onClick={create}
            disabled={saving}
            className="flex items-center gap-1.5 bg-success-action hover:bg-success-action disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition shadow-lg shadow-success/15"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {t("secrets.saveSecret")}
          </button>
        </div>
      )}

      {loading && (
        <div className="flex items-center gap-2 text-tertiary text-sm py-2">
          <Loader2 className="h-4 w-4 animate-spin" />
          {t("secrets.loadingSecrets")}
        </div>
      )}

      <div className="space-y-2">
        {secrets.map((s) => (
          <div key={s.id} className="bg-card border border-line rounded-xl px-4 py-3 transition hover:border-line">
            {editingSlug === s.slug ? (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-medium text-primary">{t("secrets.editing", { name: s.name })}</span>
                  <button aria-label={t("common:actions.close")} onClick={() => setEditingSlug(null)} className="rounded-md p-1.5 text-tertiary hover:bg-hover transition">
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <input value={editName} onChange={(e) => setEditName(e.target.value)} placeholder={t("secrets.name")} className={inputClass} />
                <CredentialFields
                  secretType={editSecretType}
                  values={editValues}
                  onChange={(key, value) => setEditValues({ ...editValues, [key]: value })}
                  customFields={editCustomFields}
                  onCustomFieldsChange={setEditCustomFields}
                  isEdit={true}
                  t={t}
                />
                <button
                  onClick={saveEdit}
                  disabled={saving}
                  className="flex items-center gap-1.5 bg-success-action hover:bg-success-action disabled:opacity-50 px-4 py-2 rounded-lg text-sm font-medium text-white transition"
                >
                  {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
                  {t("secrets.saveChanges")}
                </button>
              </div>
            ) : (
              <div className="flex min-w-0 flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-canvas border border-line">
                    <KeyRound className="h-5 w-5 text-tertiary" />
                  </div>
                  <div className="min-w-0 [overflow-wrap:anywhere]">
                    <div className="font-medium text-primary flex flex-wrap items-center gap-2">
                      <span className="min-w-0">{s.name}</span>
                      <SecretTypeBadge type={s.secret_type} />
                    </div>
                    <div className="text-xs text-tertiary">
                      {s.slug} · {t("secrets.usedByConnectors", { count: s.connector_count })}
                    </div>
                  </div>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-1 self-end sm:self-auto">
                  <button aria-label={t("secrets.edit")}
                    onClick={() => startEdit(s)}
                    className="rounded-md p-2 text-tertiary hover:text-brand hover:bg-brand/10 transition"
                    title={t("secrets.edit")}
                  >
                    <Pencil className="h-4 w-4" />
                  </button>
                  <button aria-label={t("secrets.delete")}
                    onClick={() => remove(s.slug)}
                    className="rounded-md p-2 text-tertiary hover:text-danger hover:bg-danger-soft transition"
                    title={t("secrets.delete")}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            )}
          </div>
        ))}
        {!loading && !error && secrets.length === 0 && (
          <div className="flex flex-col items-center justify-center py-12 text-tertiary">
            <KeyRound className="h-10 w-10 text-tertiary mb-3" />
            <p className="text-sm">{t("secrets.noSecretsConfigured")}</p>
          </div>
        )}
      </div>
    </div>
  );
}
