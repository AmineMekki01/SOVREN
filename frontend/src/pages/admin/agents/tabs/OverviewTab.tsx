import CodingRepositories from "./CodingRepositories";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { FileText, Scale, Workflow } from "lucide-react";
import { api } from "@/lib/api";
import type { AgentSetting, DbUser, LegalConfig, ModelOption } from "@/lib/api";
import { formatUserLabel } from "../agentUtils";
import Field from "@/components/ui/Field";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Select from "@/components/ui/Select";
import type { MemoryVerificationPolicy } from "../api";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  users: DbUser[];
  models: ModelOption[];
}

export default function OverviewTab({ selected, setSelected, users, models }: Props) {
  const { t } = useTranslation("adminAgents");
  const providers = [...new Set(models.map((m) => m.provider))];

  return (
    <div className="max-w-[720px] space-y-4">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-[14px] border border-line bg-card p-4">
          <Field label={t("overviewTab.name")}>
            <Input
              value={selected.name || ""}
              onChange={(e) => setSelected({ ...selected, name: e.target.value })}
            />
          </Field>
        </div>
        <div className="rounded-[14px] border border-line bg-card p-4">
          <Field label={t("overviewTab.llmModel")}>
            <Select
              value={selected.llm_model || ""}
              onChange={(e) => setSelected({ ...selected, llm_model: e.target.value || null })}
            >
              <option value="">{t("overviewTab.llmModelNotSet")}</option>
              {providers.map((prov) => (
                <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                  {models.filter((m) => m.provider === prov).map((m) => (
                    <option key={m.name} value={m.name}>{m.label}</option>
                  ))}
                </optgroup>
              ))}
            </Select>
            {(() => {
              if (!selected.llm_model) {
                return (
                  <span className="mt-1 block text-[11px] text-tertiary">
                    {t("overviewTab.llmModelNotSetHint")}
                  </span>
                );
              }
              const current = models.find((m) => m.name === selected.llm_model);
              return current?.jurisdiction ? (
                <span className="mt-1 block text-[11px] text-tertiary">
                  {current.jurisdiction}
                </span>
              ) : null;
            })()}
          </Field>
        </div>
      </div>

      <div className="rounded-[14px] border border-line bg-card p-4">
        <Field label={t("overviewTab.description")}>
          <Textarea
            value={selected.description || ""}
            onChange={(e) => setSelected({ ...selected, description: e.target.value })}
            rows={2}
          />
        </Field>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-[14px] border border-line bg-card p-4">
          <p className="eyebrow">{t("overviewTab.owner")}</p>
          <p className="mt-1 text-sm text-primary">
            {(() => {
              const owner = users.find((u) => u.email === selected.created_by);
              if (owner) return `${formatUserLabel(owner)} — ${owner.email}`;
              return selected.created_by || t("overviewTab.ownerUnknown");
            })()}
          </p>
          <p className="mt-0.5 text-[11px] text-tertiary">{t("overviewTab.ownerLocked")}</p>
        </div>
        <div className="rounded-[14px] border border-line bg-card p-4">
          <p className="eyebrow">{t("overviewTab.agentType")}</p>
          <p className="mt-1 text-sm text-primary">
            {selected.agent_type === "deep_research"
              ? t("overviewTab.deepResearchAgent")
              : selected.agent_type === "data_analysis"
              ? t("overviewTab.dataAnalysisAgent")
              : selected.agent_type === "coding"
              ? "Coding Agent"
              : selected.agent_type === "legal"
              ? t("overviewTab.legalAgent")
              : t("overviewTab.standardAgent")}
          </p>
          <p className="mt-0.5 text-[11px] text-tertiary">{t("overviewTab.agentTypeLocked")}</p>
        </div>
      </div>

      {selected.agent_type === "coding" && <CodingRepositories selected={selected} setSelected={setSelected} />}
      <label className="flex cursor-pointer items-start gap-3 rounded-[14px] border border-line bg-card px-4 py-3.5">
        <input
          type="checkbox"
          checked={selected.memory_enabled || false}
          onChange={(e) => setSelected({ ...selected, memory_enabled: e.target.checked })}
          className="mt-0.5 accent-brand"
        />
        <span>
          <span className="block text-sm font-semibold text-primary">{t("overviewTab.enableMemory")}</span>
          <span className="mt-0.5 block text-xs text-tertiary">
            {t("overviewTab.enableMemoryDescription")}
          </span>
        </span>
      </label>

      {selected.memory_enabled && selected.agent_type !== "deep_research" && (
        <div className="rounded-[14px] border border-line bg-card p-4">
          <Field
            label={t("overviewTab.memoryVerification")}
            htmlFor="memory-verification-policy"
            hint={t("overviewTab.memoryVerificationDescription")}
          >
            <Select
              id="memory-verification-policy"
              value={selected.memory_verification_policy || "always"}
              onChange={(e) => setSelected({
                ...selected,
                memory_verification_policy: e.target.value as MemoryVerificationPolicy,
              })}
            >
              <option value="always">{t("overviewTab.memoryVerificationAlways")}</option>
              <option value="skip_quick">{t("overviewTab.memoryVerificationSkipQuick")}</option>
              <option value="deep_only">{t("overviewTab.memoryVerificationDeepOnly")}</option>
            </Select>
          </Field>
        </div>
      )}

      {selected.agent_type === "deep_research" && selected.research_config && (
        <div className="space-y-4 rounded-[14px] border border-brand-border bg-brand-soft p-4">
          <div className="flex items-center gap-2 text-sm font-semibold text-brand">
            <Workflow className="h-4 w-4" />
            {t("overviewTab.deepResearchConfiguration")}
          </div>

          <div>
            <p className="eyebrow mb-2">{t("overviewTab.searchTools")}</p>
            <div className="flex flex-wrap gap-4">
              <label className="flex cursor-pointer items-center gap-1.5 text-sm text-secondary">
                <input
                  type="checkbox"
                  checked={selected.research_config.search_tools.includes("web_search")}
                  onChange={() => {
                    const rc = { ...selected.research_config! };
                    const has = rc.search_tools.includes("web_search");
                    rc.search_tools = has
                      ? rc.search_tools.filter((t) => t !== "web_search")
                      : [...rc.search_tools, "web_search"];
                    setSelected({ ...selected, research_config: rc });
                  }}
                  className="accent-brand"
                />
                <span>{t("overviewTab.webSearchTavily")}</span>
              </label>
              <label className="flex cursor-pointer items-center gap-1.5 text-sm text-secondary">
                <input
                  type="checkbox"
                  checked={selected.research_config.search_tools.includes("retrieve")}
                  onChange={() => {
                    const rc = { ...selected.research_config! };
                    const has = rc.search_tools.includes("retrieve");
                    rc.search_tools = has
                      ? rc.search_tools.filter((t) => t !== "retrieve")
                      : [...rc.search_tools, "retrieve"];
                    setSelected({ ...selected, research_config: rc });
                  }}
                  className="accent-brand"
                />
                <span>{t("overviewTab.internalKnowledgeBase")}</span>
              </label>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            <Field label={t("overviewTab.maxResearchIterations")}>
              <Input
                type="number"
                min={1}
                max={10}
                value={selected.research_config.max_researcher_iterations}
                onChange={(e) => {
                  const parsed = parseInt(e.target.value, 10);
                  const clamped = Math.min(10, Math.max(1, Number.isNaN(parsed) ? 5 : parsed));
                  const rc = { ...selected.research_config!, max_researcher_iterations: clamped };
                  setSelected({ ...selected, research_config: rc });
                }}
              />
            </Field>
            <Field label={t("overviewTab.maxConcurrentResearchers")}>
              <Input
                type="number"
                min={1}
                max={10}
                value={selected.research_config.max_concurrent_research_units}
                onChange={(e) => {
                  const parsed = parseInt(e.target.value, 10);
                  const clamped = Math.min(10, Math.max(1, Number.isNaN(parsed) ? 3 : parsed));
                  const rc = { ...selected.research_config!, max_concurrent_research_units: clamped };
                  setSelected({ ...selected, research_config: rc });
                }}
              />
            </Field>
            <Field label={t("overviewTab.maxToolCallsPerResearcher")}>
              <Input
                type="number"
                min={1}
                max={20}
                value={selected.research_config.max_react_tool_calls}
                onChange={(e) => {
                  const parsed = parseInt(e.target.value, 10);
                  const clamped = Math.min(20, Math.max(1, Number.isNaN(parsed) ? 8 : parsed));
                  const rc = { ...selected.research_config!, max_react_tool_calls: clamped };
                  setSelected({ ...selected, research_config: rc });
                }}
              />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label={t("overviewTab.clarificationModel")}>
              <Select
                value={selected.research_config.clarification_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, clarification_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
              >
                {providers.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {models.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </Select>
            </Field>
            <Field label={t("overviewTab.researchModel")}>
              <Select
                value={selected.research_config.research_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, research_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
              >
                {providers.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {models.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </Select>
            </Field>
            <Field label={t("overviewTab.compressionModel")}>
              <Select
                value={selected.research_config.compression_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, compression_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
              >
                {providers.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {models.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </Select>
            </Field>
            <Field label={t("overviewTab.finalReportModel")}>
              <Select
                value={selected.research_config.final_report_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, final_report_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
              >
                {providers.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {models.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </Select>
            </Field>
          </div>
        </div>
      )}

      {selected.agent_type === "legal" && (
        <LegalConfigSection selected={selected} setSelected={setSelected} />
      )}

      {selected.agent_type !== "deep_research" && (
        <div className="rounded-[14px] border border-line bg-card p-4">
          <div className="flex flex-col gap-1.5">
            <div className="flex items-baseline justify-between">
            <span className="eyebrow">{t("overviewTab.instructionsSystemPrompt")}</span>
            <span className="text-xs text-tertiary tabular-nums">
              {(() => {
                const approxTok = selected.system_prompt
                  ? Math.max(1, Math.round(selected.system_prompt.length / 4))
                  : 0;
                return approxTok > 0
                  ? t("detailPanel.metaTokens", { count: approxTok })
                  : t("detailPanel.metaEmpty");
              })()}
            </span>
          </div>
          <Textarea
            value={selected.system_prompt || ""}
            onChange={(e) => setSelected({ ...selected, system_prompt: e.target.value })}
            rows={10}
            className="font-mono text-[13px] leading-relaxed"
            placeholder={t("overviewTab.systemPromptPlaceholder")}
          />
          </div>
        </div>
      )}
    </div>
  );
}

const EMPTY_LEGAL_CONFIG: LegalConfig = {
  guidelines_text: "", guidelines_filename: "", template_text: "", template_filename: "",
};

interface LegalConfigSectionProps {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
}

function LegalConfigSection({ selected, setSelected }: LegalConfigSectionProps) {
  const { t } = useTranslation("adminAgents");
  const legalConfig = selected.legal_config || EMPTY_LEGAL_CONFIG;
  const [uploadingField, setUploadingField] = useState<"guidelines" | "template" | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const handleFileChange = async (
    field: "guidelines" | "template",
    e: React.ChangeEvent<HTMLInputElement>
  ) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploadError(null);
    setUploadingField(field);
    try {
      const { text, filename } = await api.parseLegalConfigUpload(file);
      setSelected({
        ...selected,
        legal_config: {
          ...legalConfig,
          [`${field}_text`]: text,
          [`${field}_filename`]: filename,
        },
      });
    } catch (err: any) {
      setUploadError(err?.message || t("overviewTab.legalUploadFailed"));
    } finally {
      setUploadingField(null);
    }
  };

  const renderUploadField = (
    field: "guidelines" | "template",
    label: string,
    hint: string,
    filename: string
  ) => {
    const isUploading = uploadingField === field;
    return (
      <Field label={label}>
        <p className="mb-2 text-[11px] text-tertiary">{hint}</p>
        <div className="flex flex-wrap items-center gap-3">
          <label className={`flex items-center gap-1.5 border border-line bg-canvas px-3 py-1.5 text-xs font-medium text-primary transition hover:bg-hover ${isUploading ? "opacity-50" : "cursor-pointer"}`}>
            <FileText className="h-3.5 w-3.5" />
            {isUploading
              ? t("overviewTab.legalUploading")
              : filename ? t("overviewTab.legalReplaceFile") : t("overviewTab.legalUploadFile")}
            <input
              type="file"
              accept=".pdf,.docx,.doc,.txt,.md"
              className="hidden"
              disabled={isUploading}
              onChange={(e) => handleFileChange(field, e)}
            />
          </label>
          <span className="text-xs text-secondary">
            {filename || t("overviewTab.legalNoFileUploaded")}
          </span>
        </div>
      </Field>
    );
  };

  return (
    <div className="space-y-4 rounded-[14px] border border-brand-border bg-brand-soft p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-brand">
        <Scale className="h-4 w-4" />
        {t("overviewTab.legalConfiguration")}
      </div>
      {uploadError && (
        <p className="text-xs text-danger">{uploadError}</p>
      )}
      {renderUploadField(
        "guidelines",
        t("overviewTab.legalGuidelinesDocument"),
        t("overviewTab.legalGuidelinesHint"),
        legalConfig.guidelines_filename
      )}
      {renderUploadField(
        "template",
        t("overviewTab.legalTemplateDocument"),
        t("overviewTab.legalTemplateHint"),
        legalConfig.template_filename
      )}
    </div>
  );
}
