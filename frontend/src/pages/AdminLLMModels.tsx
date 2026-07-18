import { useEffect, useState } from "react";
import { Cpu, Save, Loader2, Cloud, ShieldCheck } from "lucide-react";
import { api, type LLMSettings, type SovereigntyProfile, type TracingMode } from "@/lib/api";
import AdminPageHeader from "@/components/admin/AdminPageHeader";


const SOVEREIGNTY_OPTIONS: {
  value: SovereigntyProfile;
  label: string;
  level: "L2" | "L3";
  models: string;
  claim: string;
}[] = [
  {
    value: "eu_sovereign",
    label: "EU Sovereign",
    level: "L3",
    models: "GLM-5.2, Mistral — hosted in France",
    claim: "EU jurisdiction. Beyond the reach of the US CLOUD Act.",
  },
  {
    value: "frontier_eu_resident",
    label: "Frontier (EU-resident)",
    level: "L2",
    models: "GPT-5.6, Claude",
    claim:
      "Data stored in the EU and never trained on — but the provider is a US company, so the CLOUD Act still applies.",
  },
];

const TRACING_OPTIONS: { value: TracingMode; label: string; description: string }[] = [
  {
    value: "full",
    label: "Full",
    description:
      "Record prompts and responses. Needed to debug answers and run evaluations.",
  },
  {
    value: "masked",
    label: "Masked",
    description:
      "Record timing, token counts, tool calls and errors, but redact the prompt and response text.",
  },
  {
    value: "off",
    label: "Off",
    description: "Record nothing. No trace data leaves the request.",
  },
];

export default function AdminLLMModels() {
  const [settings, setSettings] = useState<LLMSettings | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");


  useEffect(() => {
    api.getLLMSettings()
      .then((s) => {
        setSettings(s);
        setLoading(false);
      })
      .catch(() => {
        setError("Failed to load LLM settings");
        setLoading(false);
      });
  }, []);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center text-secondary">
        <Cpu className="mr-2 h-4 w-4 animate-spin" />
        Loading…
      </div>
    );
  }

  if (!settings) {
    return <div className="text-danger">{error || "Unable to load settings"}</div>;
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
      });
      setSettings(updated);
      setSuccess("Settings saved successfully");
      setTimeout(() => setSuccess(""), 3000);
    } catch (err: unknown) {
      const detail = err instanceof Error ? err.message : "Save failed";
      setError(detail);
    } finally {
      setSaving(false);
    }
  }


  return (
    <div className="mx-auto max-w-3xl">
      <AdminPageHeader
        title="LLM Models"
        description="Choose the jurisdiction your agents run under, and how much traffic is traced"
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
        {/* Sovereignty profile — which jurisdiction inference runs under */}
        <div className="rounded-2xl border border-line/60 bg-card p-5 shadow-sm backdrop-blur-sm">
          <div className="flex items-center gap-3 mb-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10">
              <Cloud className="h-4 w-4 text-brand" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-primary">Sovereignty profile</h2>
              <p className="text-xs text-tertiary">
                Which jurisdiction your prompts are processed under. This fences which
                models your agents can select.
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


          <div className="mt-4 rounded-xl border border-line/60 bg-canvas px-4 py-3">
            <p className="text-[11px] font-medium uppercase tracking-wide text-tertiary">
              Embedding model
            </p>
            <p className="mt-1 font-mono text-xs text-primary">
              qwen3-embedding-8b · 2048d · Scaleway 🇫🇷
            </p>
            <p className="mt-1 text-[11px] text-tertiary">
              Identical under both profiles — your documents are always indexed in France.
              Not configurable: changing it would require re-indexing everything.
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
              <h2 className="text-sm font-semibold text-primary">Trace capture</h2>
              <p className="text-xs text-tertiary">
                Traces record what your agents send to and receive from the model — including your
                documents. This controls how much of that is stored.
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
                        <span className="ml-2 text-[10px] font-normal text-tertiary">Default</span>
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
            {saving ? "Saving…" : "Save Settings"}
          </button>
        </div>
      </form>
    </div>
  );
}
