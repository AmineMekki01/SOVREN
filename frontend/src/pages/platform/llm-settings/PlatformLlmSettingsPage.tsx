import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, Cpu, Eye, FlaskConical, Loader2, Save } from "lucide-react";
import { api, type PlatformModelOption, type PlatformModelOptions } from "@/lib/api";
import AdminPageHeader from "@/pages/admin/shared/AdminPageHeader";

export default function PlatformLlmSettingsPage() {
  const { t } = useTranslation("platform");
  const [euSovereignModel, setEuSovereignModel] = useState("");
  const [frontierModel, setFrontierModel] = useState("");
  const [judgeEuSovereignModel, setJudgeEuSovereignModel] = useState("");
  const [judgeFrontierModel, setJudgeFrontierModel] = useState("");
  const [visionEuSovereignModel, setVisionEuSovereignModel] = useState("");
  const [visionFrontierModel, setVisionFrontierModel] = useState("");
  const [options, setOptions] = useState<PlatformModelOptions | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    (async () => {
      setLoading(true);
      setLoadError(null);
      try {
        const [settings, models] = await Promise.all([
          api.getPlatformLlmSettings(),
          api.listPlatformLlmModels(),
        ]);
        setEuSovereignModel(settings.internal_model_eu_sovereign);
        setFrontierModel(settings.internal_model_frontier || "");
        setJudgeEuSovereignModel(settings.eval_judge_model_eu_sovereign);
        setJudgeFrontierModel(settings.eval_judge_model_frontier || "");
        setVisionEuSovereignModel(settings.vision_model_eu_sovereign);
        setVisionFrontierModel(settings.vision_model_frontier || "");
        setOptions(models);
      } catch (e: any) {
        setLoadError(e.message || t("llmSettings.loadFailed"));
      } finally {
        setLoading(false);
      }
    })();
    // Fetch once on mount only -- `t` is not memoized by the i18n hook, so
    // depending on it here would refire this effect (and clobber the user's
    // in-progress selection) on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSave() {
    setSaving(true);
    setSaveError(null);
    setSaved(false);
    try {
      await api.updatePlatformLlmSettings({
        internal_model_eu_sovereign: euSovereignModel,
        internal_model_frontier: frontierModel || null,
        eval_judge_model_eu_sovereign: judgeEuSovereignModel,
        eval_judge_model_frontier: judgeFrontierModel || null,
        vision_model_eu_sovereign: visionEuSovereignModel,
        vision_model_frontier: visionFrontierModel || null,
      });
      setSaved(true);
    } catch (e: any) {
      setSaveError(e.message || t("llmSettings.saveFailed"));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20">
        <Loader2 className="h-5 w-5 animate-spin text-tertiary" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <AdminPageHeader title={t("llmSettings.title")} description={t("llmSettings.description")} />

      {loadError && (
        <div className="flex items-center gap-2 rounded-lg border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          {loadError}
        </div>
      )}

      <div className="max-w-xl space-y-5 rounded-xl border border-line/60 bg-card p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-primary">
          <Cpu className="h-4 w-4 text-tertiary" />
          {t("llmSettings.internalSectionTitle")}
        </div>
        <p className="-mt-3 text-xs text-tertiary">{t("llmSettings.internalSectionHint")}</p>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-primary">
            {t("llmSettings.euSovereignLabel")}
          </label>
          <p className="mb-2 text-xs text-tertiary">{t("llmSettings.euSovereignHint")}</p>
          <select
            value={euSovereignModel}
            onChange={(e) => setEuSovereignModel(e.target.value)}
            className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary"
          >
            {options?.eu_sovereign.map((m: PlatformModelOption) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-primary">
            {t("llmSettings.frontierLabel")}
          </label>
          <p className="mb-2 text-xs text-tertiary">{t("llmSettings.frontierHint")}</p>
          <select
            value={frontierModel}
            onChange={(e) => setFrontierModel(e.target.value)}
            className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary"
          >
            <option value="">{t("llmSettings.frontierNone")}</option>
            {options?.frontier.map((m: PlatformModelOption) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="max-w-xl space-y-5 rounded-xl border border-line/60 bg-card p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-primary">
          <FlaskConical className="h-4 w-4 text-tertiary" />
          {t("llmSettings.judgeSectionTitle")}
        </div>
        <p className="-mt-3 text-xs text-tertiary">{t("llmSettings.judgeSectionHint")}</p>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-primary">
            {t("llmSettings.euSovereignLabel")}
          </label>
          <p className="mb-2 text-xs text-tertiary">{t("llmSettings.judgeEuSovereignHint")}</p>
          <select
            value={judgeEuSovereignModel}
            onChange={(e) => setJudgeEuSovereignModel(e.target.value)}
            className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary"
          >
            {options?.eu_sovereign.map((m: PlatformModelOption) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-primary">
            {t("llmSettings.frontierLabel")}
          </label>
          <p className="mb-2 text-xs text-tertiary">{t("llmSettings.frontierHint")}</p>
          <select
            value={judgeFrontierModel}
            onChange={(e) => setJudgeFrontierModel(e.target.value)}
            className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary"
          >
            <option value="">{t("llmSettings.frontierNone")}</option>
            {options?.frontier.map((m: PlatformModelOption) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="max-w-xl space-y-5 rounded-xl border border-line/60 bg-card p-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-primary">
          <Eye className="h-4 w-4 text-tertiary" />
          {t("llmSettings.visionSectionTitle")}
        </div>
        <p className="-mt-3 text-xs text-tertiary">{t("llmSettings.visionSectionHint")}</p>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-primary">
            {t("llmSettings.euSovereignLabel")}
          </label>
          <p className="mb-2 text-xs text-tertiary">{t("llmSettings.visionEuSovereignHint")}</p>
          <select
            value={visionEuSovereignModel}
            onChange={(e) => setVisionEuSovereignModel(e.target.value)}
            className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary"
          >
            {options?.eu_sovereign.map((m: PlatformModelOption) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1.5 block text-sm font-medium text-primary">
            {t("llmSettings.frontierLabel")}
          </label>
          <p className="mb-2 text-xs text-tertiary">{t("llmSettings.frontierHint")}</p>
          <select
            value={visionFrontierModel}
            onChange={(e) => setVisionFrontierModel(e.target.value)}
            className="w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary"
          >
            <option value="">{t("llmSettings.frontierNone")}</option>
            {options?.frontier.map((m: PlatformModelOption) => (
              <option key={m.name} value={m.name}>
                {m.label} ({m.jurisdiction})
              </option>
            ))}
          </select>
        </div>
      </div>

      {saveError && <p className="max-w-xl text-sm text-danger">{saveError}</p>}
      {saved && !saveError && <p className="max-w-xl text-sm text-success">{t("llmSettings.saved")}</p>}

      <button
        onClick={handleSave}
        disabled={saving}
        className="flex items-center gap-2 rounded-lg bg-action px-4 py-2 text-sm font-medium text-white transition hover:bg-action-hover disabled:opacity-60"
      >
        {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
        {saving ? t("llmSettings.saving") : t("llmSettings.save")}
      </button>
    </div>
  );
}
