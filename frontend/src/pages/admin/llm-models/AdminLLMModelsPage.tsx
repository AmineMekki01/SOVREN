import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Cpu, Save, Loader2, Cloud, ShieldCheck, FlaskConical } from "lucide-react";
import { api, type LLMSettings, type ModelOption, type SovereigntyProfile, type TracingMode } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";


function getSovereigntyOptions(t: TFunction): {
  value: SovereigntyProfile;
  label: string;
  level: "L2" | "L3";
  models: string;
  claim: string;
}[] {
  return [
    {
      value: "eu_sovereign",
      label: t("llmModels.euSovereignLabel"),
      level: "L3",
      models: t("llmModels.euSovereignModels"),
      claim: t("llmModels.euSovereignClaim"),
    },
    {
      value: "frontier_eu_resident",
      label: t("llmModels.frontierLabel"),
      level: "L2",
      models: t("llmModels.frontierModels"),
      claim: t("llmModels.frontierClaim"),
    },
  ];
}

function getTracingOptions(t: TFunction): { value: TracingMode; label: string; description: string }[] {
  return [
    { value: "full", label: t("llmModels.tracingFullLabel"), description: t("llmModels.tracingFullDescription") },
    { value: "masked", label: t("llmModels.tracingMaskedLabel"), description: t("llmModels.tracingMaskedDescription") },
    { value: "off", label: t("llmModels.tracingOffLabel"), description: t("llmModels.tracingOffDescription") },
  ];
}

export default function AdminLLMModels() {
  const { t } = useTranslation("admin");
  const SOVEREIGNTY_OPTIONS = getSovereigntyOptions(t);
  const TRACING_OPTIONS = getTracingOptions(t);
  const [settings, setSettings] = useState<LLMSettings | null>(null);
  const [models, setModels] = useState<ModelOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");


  useEffect(() => {
    Promise.all([api.getLLMSettings(), api.listModels()])
      .then(([s, m]) => {
        setSettings(s);
        setModels(m);
        setLoading(false);
      })
      .catch(() => {
        setError(t("llmModels.loadFailed"));
        setLoading(false);
      });
  }, []);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center text-secondary">
        <Cpu className="mr-2 h-4 w-4 animate-spin" />
        {t("llmModels.loading")}
      </div>
    );
  }

  if (!settings) {
    return <div className="text-danger">{error || t("llmModels.unableToLoad")}</div>;
  }

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      const updated = await api.updateLLMSettings({
        tracing_mode: settings.tracing_mode,
        sovereignty_profile: settings.sovereignty_profile,
        include_sovereign_models: settings.include_sovereign_models,
        eval_judge_model: settings.eval_judge_model,
      });
      setSettings(updated);
      setSuccess(t("llmModels.saveSuccess"));
      setTimeout(() => setSuccess(""), 3000);
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : t("llmModels.saveFailed");
      setError(detail);
    } finally {
      setSaving(false);
    }
  }


  return (
    <div className="mx-auto max-w-3xl">
      <AdminPageHeader
        title={t("llmModels.title")}
        description={t("llmModels.description")}
        icon={Cpu}
        iconColor="text-brand"
        iconBg="bg-brand/10"
      />

      {error && (
        <div className="mb-4 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          {error}
        </div>
      )}
      {success && (
        <div className="mb-4 rounded-lg border border-success/30 bg-success-soft px-4 py-3 text-sm text-success">
          {success}
        </div>
      )}

      <form onSubmit={handleSave} className="space-y-6">
        {/* Sovereignty profile - which jurisdiction inference runs under */}
        <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm">
          <div className="flex items-center gap-3 mb-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10">
              <Cloud className="h-4 w-4 text-brand" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-primary">{t("llmModels.sovereigntyProfile")}</h2>
              <p className="text-xs text-tertiary">
                {t("llmModels.sovereigntyProfileHint")}
              </p>
            </div>
          </div>

          <div className="space-y-2">
            {SOVEREIGNTY_OPTIONS.map((opt) => {
              const selected = settings.sovereignty_profile === opt.value;
              return (
                <label
                  key={opt.value}
                  className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition ${
                    selected
                      ? "border-brand/50 bg-brand/5"
                      : "border-line/60 bg-canvas hover:border-line"
                  }`}
                >
                  <input
                    type="radio"
                    name="sovereignty_profile"
                    value={opt.value}
                    checked={selected}
                    onChange={() =>
                      setSettings((s) => (s ? { ...s, sovereignty_profile: opt.value } : s))
                    }
                    className="mt-0.5 accent-brand"
                  />
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-medium text-primary">{opt.label}</span>
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[10px] font-semibold tracking-wide ${
                          opt.level === "L3"
                            ? "bg-emerald-500/10 text-emerald-500"
                            : "bg-amber-500/10 text-amber-500"
                        }`}
                      >
                        {opt.level}
                      </span>
                    </div>
                    <p className="mt-0.5 text-[11px] text-tertiary">{opt.models}</p>
                    <p className="mt-1 text-[11px] text-secondary">{opt.claim}</p>
                  </div>
                </label>
              );
            })}
          </div>

          {settings.sovereignty_profile === "frontier_eu_resident" && (
            <label className="mt-3 flex cursor-pointer items-start gap-3 rounded-xl border border-line/60 bg-canvas p-3 hover:border-line transition">
              <input
                type="checkbox"
                checked={settings.include_sovereign_models}
                onChange={(e) =>
                  setSettings((s) => (s ? { ...s, include_sovereign_models: e.target.checked } : s))
                }
                className="mt-0.5 accent-brand"
              />
              <div className="min-w-0">
                <span className="text-xs font-medium text-primary">
                  {t("llmModels.includeSovereignModels")}
                </span>
                <p className="mt-0.5 text-[11px] text-tertiary">
                  {t("llmModels.includeSovereignModelsHint")}
                </p>
              </div>
            </label>
          )}

          <div className="mt-4 rounded-xl border border-line/60 bg-canvas px-4 py-3">
            <p className="text-[11px] font-medium uppercase tracking-wide text-tertiary">
              {t("llmModels.embeddingModel")}
            </p>
            <p className="mt-1 font-mono text-xs text-primary">
              qwen3-embedding-8b · 2048d · Scaleway 🇫🇷
            </p>
            <p className="mt-1 text-[11px] text-tertiary">
              {t("llmModels.embeddingModelHint")}
            </p>
          </div>
        </div>

        {/* Eval judge model - which model scores Ragas metrics during agent evals */}
        <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm">
          <div className="flex items-center gap-3 mb-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet-500/10">
              <FlaskConical className="h-4 w-4 text-violet-500" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-primary">{t("llmModels.evalJudgeModel")}</h2>
              <p className="text-xs text-tertiary">{t("llmModels.evalJudgeModelHint")}</p>
            </div>
          </div>

          <select
            value={settings.eval_judge_model || ""}
            onChange={(e) =>
              setSettings((s) => (s ? { ...s, eval_judge_model: e.target.value || null } : s))
            }
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
          >
            <option value="">{t("llmModels.evalJudgeModelDefault")}</option>
            {models.map((m) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
          <p className="mt-2 text-[11px] text-tertiary">
            {t("llmModels.evalJudgeModelFenceNote")}
          </p>
        </div>

        {/* Trace capture (privacy) section */}
        <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm">
          <div className="flex items-center gap-3 mb-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/10">
              <ShieldCheck className="h-4 w-4 text-emerald-500" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-primary">{t("llmModels.traceCapture")}</h2>
              <p className="text-xs text-tertiary">
                {t("llmModels.traceCaptureHint")}
              </p>
            </div>
          </div>

          <div className="space-y-2">
            {TRACING_OPTIONS.map((opt) => {
              const selected = settings.tracing_mode === opt.value;
              return (
                <label
                  key={opt.value}
                  className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 transition ${
                    selected
                      ? "border-brand/50 bg-brand/5"
                      : "border-line/60 bg-canvas hover:border-line"
                  }`}
                >
                  <input
                    type="radio"
                    name="tracing_mode"
                    value={opt.value}
                    checked={selected}
                    onChange={() =>
                      setSettings((s) => (s ? { ...s, tracing_mode: opt.value } : s))
                    }
                    className="mt-0.5 accent-brand"
                  />
                  <div>
                    <div className="text-xs font-medium text-primary">
                      {opt.label}
                      {opt.value === "full" && (
                        <span className="ml-2 text-[10px] font-normal text-tertiary">{t("llmModels.default")}</span>
                      )}
                    </div>
                    <div className="text-xs text-tertiary">{opt.description}</div>
                  </div>
                </label>
              );
            })}
          </div>
        </div>

        {/* Save */}
        <div className="flex items-center justify-end gap-3">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-br from-brand to-violet-600 px-4 py-2 text-sm font-medium text-white transition hover:from-brand-hover hover:to-violet-500 disabled:opacity-50 shadow-lg shadow-brand/15"
          >
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
            {saving ? t("llmModels.saving") : t("llmModels.saveSettings")}
          </button>
        </div>
      </form>
    </div>
  );
}
