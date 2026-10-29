import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Cpu, Save, Loader2, Cloud, ShieldCheck } from "lucide-react";
import { api, type LLMSettings, type ModelOption, type SovereigntyProfile, type TracingMode } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";
import Segmented from "@/components/ui/Segmented";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";
import LLMConnectionsPanel from "./LLMConnectionsPanel";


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

/** Compact "128K" / "1.05M" formatting for token counts -- these get large
 * and lose readability as raw integers in a table column. */
function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1)}M`;
  if (n >= 1_000) return `${Math.round(n / 1000)}K`;
  return String(n);
}

function formatCreditEstimate(credits: number, creditLabel: string): string {
  const formattedCredits = new Intl.NumberFormat(undefined, {
    maximumFractionDigits: credits < 10 ? 3 : 1,
  }).format(credits);
  const billedEur = credits * 0.01;
  const formattedEur = new Intl.NumberFormat(undefined, {
    style: "currency",
    currency: "EUR",
    minimumFractionDigits: billedEur < 0.01 ? 4 : 2,
    maximumFractionDigits: billedEur < 0.01 ? 4 : 2,
  }).format(billedEur);
  return `${formattedCredits} ${creditLabel} (${formattedEur})`;
}

function ModelGuide({ models, t }: { models: ModelOption[]; t: TFunction }) {
  const [withSearch, setWithSearch] = useState(false);

  return (
    <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm">
      <div className="flex items-center gap-3 mb-1">
        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10">
          <Cpu className="h-4 w-4 text-brand" />
        </div>
        <div>
          <h2 className="text-sm font-semibold text-primary">{t("llmModels.guideTab")}</h2>
          <p className="text-xs text-tertiary">{t("llmModels.guideDescription")}</p>
        </div>
      </div>

      <p className="mt-4 text-[11px] leading-relaxed text-tertiary">{t("llmModels.guideHint")}</p>
      <p className="mt-2 text-[11px] leading-relaxed text-tertiary">{t("llmModels.guideModesNote")}</p>
      <p className="mt-2 text-[11px] leading-relaxed text-tertiary">{t("llmModels.guideSelectableNote")}</p>

      <label className="mt-4 flex w-fit cursor-pointer items-center gap-2 rounded-lg border border-line/60 bg-canvas px-3 py-2 text-xs text-secondary hover:border-line">
        <input
          type="checkbox"
          checked={withSearch}
          onChange={(e) => setWithSearch(e.target.checked)}
          className="accent-brand"
        />
        {t("llmModels.includeSearchCost")}
      </label>

      <div className="mt-4 overflow-x-auto">
        <Table>
          <THead>
            <TH>{t("llmModels.colModel")}</TH>
            <TH>{t("llmModels.colJurisdiction")}</TH>
            <TH align="right">{t("llmModels.colContextWindow")}</TH>
            <TH align="right">{t("llmModels.colMaxOutput")}</TH>
            <TH align="right">{t("llmModels.colQuick")}</TH>
            <TH align="right">{t("llmModels.colMid")}</TH>
            <TH align="right">{t("llmModels.colDeep")}</TH>
          </THead>
          <tbody>
            {models.map((m) => {
              const est = m.cost_estimate;
              const quick = est ? (withSearch ? est.quick_with_search : est.quick) : null;
              const mid = est ? (withSearch ? est.mid_with_search : est.mid) : null;
              const deep = est ? (withSearch ? est.deep_with_search : est.deep) : null;
              const cr = t("llmModels.creditsShort");
              return (
                <TRow key={m.name} className={!m.selectable ? "opacity-50" : undefined}>
                  <TCell>
                    <span className="font-medium text-primary">{m.label}</span>
                    {!m.selectable && (
                      <span className="ml-2 rounded-full border border-line/60 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-tertiary">
                        {t(m.status === "deprecated" ? "llmModels.deprecated" : "llmModels.notSelectable")}
                      </span>
                    )}
                  </TCell>
                  <TCell>
                    <span className="text-xs text-tertiary">{m.jurisdiction}</span>
                  </TCell>
                  <TCell align="right" numeric>
                    {formatTokens(m.context_window)}
                  </TCell>
                  <TCell align="right" numeric>
                    {formatTokens(m.max_output_tokens)}
                  </TCell>
                  <TCell align="right" numeric>
                    {quick !== null ? formatCreditEstimate(quick, cr) : "—"}
                  </TCell>
                  <TCell align="right" numeric>
                    {mid !== null ? formatCreditEstimate(mid, cr) : "—"}
                  </TCell>
                  <TCell align="right" numeric>
                    {deep !== null ? formatCreditEstimate(deep, cr) : "—"}
                  </TCell>
                </TRow>
              );
            })}
          </tbody>
        </Table>
      </div>
    </div>
  );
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
  const [tab, setTab] = useState<"settings" | "guide">("settings");


  useEffect(() => {
    Promise.all([api.getLLMSettings(), api.listModels({ all: true })])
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
      });
      setSettings(updated);
      const [, freshModels] = await Promise.all([Promise.resolve(), api.listModels({ all: true })]);
      setModels(freshModels);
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
    <div className="mx-auto max-w-5xl">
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

      <div className="mb-5">
        <Segmented
          options={[
            { value: "settings", label: t("llmModels.settingsTab") },
            { value: "guide", label: t("llmModels.guideTab") },
          ]}
          value={tab}
          onChange={(v) => setTab(v as "settings" | "guide")}
        />
      </div>

      {tab === "settings" && (
        <LLMConnectionsPanel
          t={t}
          onModelsChanged={() => {
            void api.listModels({ all: true }).then(setModels);
          }}
        />
      )}

      {tab === "guide" ? (
        <ModelGuide models={models} t={t} />
      ) : (
        <form onSubmit={handleSave} className="max-w-3xl space-y-6">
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
                              ? "bg-success-soft text-success"
                              : "bg-warning-soft text-warning"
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
              className="inline-flex items-center gap-2 rounded-xl bg-action from-action to-violet-600 px-4 py-2 text-sm font-medium text-white transition hover:from-action-hover hover:to-violet-600 disabled:opacity-50 shadow-lg shadow-brand/15"
            >
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              {saving ? t("llmModels.saving") : t("llmModels.saveSettings")}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
