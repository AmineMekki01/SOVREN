import { useTranslation } from "react-i18next";
import { Workflow } from "lucide-react";
import type { AgentSetting, DbUser, ModelOption } from "@/lib/api";
import { formatUserLabel } from "../agentUtils";

interface Props {
  selected: AgentSetting;
  setSelected: (a: AgentSetting) => void;
  users: DbUser[];
  models: ModelOption[];
}

export default function OverviewTab({ selected, setSelected, users, models }: Props) {
  const { t } = useTranslation("adminAgents");
  const providers = [...new Set(models.map((m) => m.provider))];

  // Research models are a stricter subset: one run makes ~124 LLM calls, so the
  // backend caps them by cost and silently substitutes anything above it.
  // Offering a model here that the server will replace would be a lie.
  const researchModels = models.filter((m) => m.deep_research_allowed);
  const researchProviders = [...new Set(researchModels.map((m) => m.provider))];

  return (
    <>
      <div className="grid grid-cols-2 gap-4">
        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("overviewTab.name")}</span>
          <input
            value={selected.name || ""}
            onChange={(e) => setSelected({ ...selected, name: e.target.value })}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
          />
        </label>
        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("overviewTab.llmModel")}</span>
          <select
            value={selected.llm_model || models[0]?.name || ""}
            onChange={(e) => setSelected({ ...selected, llm_model: e.target.value })}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
          >
            {providers.map((prov) => (
              <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                {models.filter((m) => m.provider === prov).map((m) => (
                  <option key={m.name} value={m.name}>{m.label}</option>
                ))}
              </optgroup>
            ))}
          </select>
          {(() => {
            const current = models.find(
              (m) => m.name === (selected.llm_model || models[0]?.name),
            );
            return current?.jurisdiction ? (
              <span className="mt-1 block text-[11px] text-tertiary">
                {current.jurisdiction}
              </span>
            ) : null;
          })()}
        </label>
      </div>

      <label className="block">
        <span className="text-xs font-medium text-secondary">{t("overviewTab.description")}</span>
        <textarea
          value={selected.description || ""}
          onChange={(e) => setSelected({ ...selected, description: e.target.value })}
          rows={2}
          className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition resize-y"
        />
      </label>

      <label className="block">
        <span className="text-xs font-medium text-secondary">{t("overviewTab.owner")}</span>
        <select
          value={selected.created_by || ""}
          onChange={(e) => setSelected({ ...selected, created_by: e.target.value })}
          className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
        >
          <option value="">{t("overviewTab.keepExistingOwner")}</option>
          {users.map((u) => (
            <option key={u.id} value={u.email}>
              {formatUserLabel(u)} — {u.email}
            </option>
          ))}
        </select>
      </label>

      <label className="block">
        <span className="text-xs font-medium text-secondary">{t("overviewTab.agentType")}</span>
        <select
          value={selected.agent_type || "standard"}
          onChange={(e) => {
            const newType = e.target.value;
            const updates: Partial<AgentSetting> = { agent_type: newType };
            if (newType === "deep_research" && !selected.research_config) {
              updates.research_config = {
                max_researcher_iterations: 5,
                max_concurrent_research_units: 3,
                max_react_tool_calls: 8,
                clarification_model: researchModels[0]?.name ?? "",
                research_model: researchModels[0]?.name ?? "",
                compression_model: researchModels[0]?.name ?? "",
                final_report_model: researchModels[0]?.name ?? "",
                search_tools: ["web_search"],
                connected_sources: [],
              };
              updates.tools = ["web_search"];
              updates.web_search_enabled = true;
              updates.is_orchestrator = false;
              updates.is_router = false;
              updates.routes_to = [];
            }
            setSelected({ ...selected, ...updates });
          }}
          className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
        >
          <option value="standard">{t("overviewTab.standardAgent")}</option>
          <option value="deep_research">{t("overviewTab.deepResearchAgent")}</option>
        </select>
      </label>

      <label className="flex items-center gap-2 cursor-pointer rounded-lg border border-line bg-canvas px-3 py-2.5">
        <input
          type="checkbox"
          checked={selected.memory_enabled || false}
          onChange={(e) => setSelected({ ...selected, memory_enabled: e.target.checked })}
          className="accent-brand"
        />
        <span>
          <span className="block text-sm font-medium text-primary">{t("overviewTab.enableMemory")}</span>
          <span className="block text-xs text-tertiary">
            {t("overviewTab.enableMemoryDescription")}
          </span>
        </span>
      </label>

      <label className="flex items-center gap-2 cursor-pointer rounded-lg border border-line bg-canvas px-3 py-2.5">
        <input
          type="checkbox"
          checked={selected.emotions_enabled || false}
          onChange={(e) => {
            const emotionsEnabled = e.target.checked;
            setSelected({
              ...selected,
              emotions_enabled: emotionsEnabled,
              episodes_enabled: emotionsEnabled ? selected.episodes_enabled : false,
            });
          }}
          className="accent-brand"
        />
        <span>
          <span className="block text-sm font-medium text-primary">{t("overviewTab.enableEmotions")}</span>
          <span className="block text-xs text-tertiary">
            {t("overviewTab.enableEmotionsDescription")}
          </span>
        </span>
      </label>

      <label
        className={`ml-6 flex items-center gap-2 rounded-lg border border-line bg-canvas px-3 py-2.5 ${
          selected.emotions_enabled ? "cursor-pointer" : "cursor-not-allowed opacity-50"
        }`}
      >
        <input
          type="checkbox"
          checked={selected.episodes_enabled || false}
          disabled={!selected.emotions_enabled}
          onChange={(e) => setSelected({ ...selected, episodes_enabled: e.target.checked })}
          className="accent-brand"
        />
        <span>
          <span className="block text-sm font-medium text-primary">{t("overviewTab.rememberSignificantMoments")}</span>
          <span className="block text-xs text-tertiary">
            {t("overviewTab.rememberSignificantMomentsDescription")}
          </span>
        </span>
      </label>

      {selected.agent_type === "deep_research" && selected.research_config && (
        <div className="rounded-lg border border-brand/20 bg-brand/10 p-4 space-y-4">
          <div className="flex items-center gap-2 text-sm font-medium text-brand">
            <Workflow className="h-4 w-4" />
            {t("overviewTab.deepResearchConfiguration")}
          </div>

          <div>
            <span className="text-xs font-medium text-secondary">{t("overviewTab.searchTools")}</span>
            <div className="mt-2 flex flex-wrap gap-3">
              <label className="flex items-center gap-1.5 text-sm text-secondary cursor-pointer">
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
              <label className="flex items-center gap-1.5 text-sm text-secondary cursor-pointer">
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

          <div className="grid grid-cols-3 gap-4">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.maxResearchIterations")}</span>
              <input
                type="number"
                min={1}
                max={10}
                value={selected.research_config.max_researcher_iterations}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, max_researcher_iterations: parseInt(e.target.value) || 5 };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.maxConcurrentResearchers")}</span>
              <input
                type="number"
                min={1}
                max={10}
                value={selected.research_config.max_concurrent_research_units}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, max_concurrent_research_units: parseInt(e.target.value) || 3 };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.maxToolCallsPerResearcher")}</span>
              <input
                type="number"
                min={1}
                max={20}
                value={selected.research_config.max_react_tool_calls}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, max_react_tool_calls: parseInt(e.target.value) || 8 };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              />
            </label>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.clarificationModel")}</span>
              <select
                value={selected.research_config.clarification_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, clarification_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              >
                {researchProviders.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {researchModels.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.researchModel")}</span>
              <select
                value={selected.research_config.research_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, research_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              >
                {researchProviders.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {researchModels.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.compressionModel")}</span>
              <select
                value={selected.research_config.compression_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, compression_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              >
                {researchProviders.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {researchModels.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("overviewTab.finalReportModel")}</span>
              <select
                value={selected.research_config.final_report_model}
                onChange={(e) => {
                  const rc = { ...selected.research_config!, final_report_model: e.target.value };
                  setSelected({ ...selected, research_config: rc });
                }}
                className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition"
              >
                {researchProviders.map((prov) => (
                  <optgroup key={prov} label={prov.charAt(0).toUpperCase() + prov.slice(1)}>
                    {researchModels.filter((m) => m.provider === prov).map((m) => (
                      <option key={m.name} value={m.name}>{m.label}</option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </label>
          </div>
        </div>
      )}

      {selected.agent_type !== "deep_research" && (
        <label className="block">
          <span className="text-xs font-medium text-secondary">{t("overviewTab.instructionsSystemPrompt")}</span>
          <textarea
            value={selected.system_prompt || ""}
            onChange={(e) => setSelected({ ...selected, system_prompt: e.target.value })}
            rows={5}
            className="w-full bg-canvas border border-line rounded-lg px-3 py-2 text-sm mt-1 text-primary placeholder:text-tertiary focus:border-brand/50 focus:ring-2 focus:ring-brand/10 outline-none transition resize-y"
            placeholder={t("overviewTab.systemPromptPlaceholder")}
          />
        </label>
      )}
    </>
  );
}
