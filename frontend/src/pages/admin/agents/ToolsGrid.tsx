import { useTranslation } from "react-i18next";
import { Wrench } from "lucide-react";
import { AVAILABLE_TOOLS, TOOL_GROUPS, getToolInfo, toolGroupLabel } from "./agentUtils";
import Tag from "@/components/ui/Tag";

interface Props {
  selectedTools: string[];
  values: Partial<Record<string, number>>;
  onToggle: (tool: string) => void;
  onValueChange: (key: string, value: number) => void;
}

// The only tool that changes something outside this app; everything else only reads.
const WRITES_TOOLS = new Set(["create_jira_ticket"]);

function ToggleSwitch({ enabled, onClick, label }: { enabled: boolean; onClick: () => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-label={label}
      aria-checked={enabled}
      onClick={onClick}
      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors duration-200 ${
        enabled ? "bg-brand" : "bg-line"
      }`}
    >
      <span
        className={`inline-block h-[18px] w-[18px] transform rounded-full bg-white shadow-sm transition-transform duration-200 ${
          enabled ? "translate-x-[22px]" : "translate-x-1"
        }`}
      />
    </button>
  );
}

export default function ToolsGrid({ selectedTools, values, onToggle, onValueChange }: Props) {
  const { t } = useTranslation("adminAgents");
  const toolInfo = getToolInfo(t);
  const groups = TOOL_GROUPS.map((group) => ({
    group,
    tools: AVAILABLE_TOOLS.filter((tool) => (toolInfo[tool]?.group ?? "General") === group),
  })).filter((g) => g.tools.length > 0);

  return (
    <div className="space-y-6">
      {groups.map(({ group, tools }) => (
        <div key={group}>
          <div className="mb-2.5 flex items-center gap-2.5">
            <span className="eyebrow">{toolGroupLabel(t, group)}</span>
            <div className="h-px flex-1 bg-line" />
          </div>
          <div className="border border-line">
            {tools.map((tool) => {
              const info = toolInfo[tool];
              const Icon = info?.icon ?? Wrench;
              const label = info?.label ?? tool.replace(/_/g, " ");
              const enabled = selectedTools.includes(tool);
              const config = info?.config;
              const writes = WRITES_TOOLS.has(tool);
              return (
                <div
                  key={tool}
                  className={`flex flex-col gap-3 border-t border-line px-4 py-3.5 transition first:border-t-0 sm:flex-row sm:items-center ${
                    enabled ? "bg-brand-soft" : ""
                  }`}
                >
                  <div className="flex min-w-0 flex-1 items-start gap-3">
                    <div
                      className={`flex h-9 w-9 shrink-0 items-center justify-center transition ${
                        enabled ? "bg-action text-white" : "bg-hover text-tertiary"
                      }`}
                    >
                      <Icon className="h-4 w-4" />
                    </div>
                    <div className="min-w-0 flex-1 pt-0.5">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-primary">{label}</span>
                        <Tag variant={writes ? "accent" : "neutral"}>
                          {writes ? t("toolsTab.writesTag") : t("toolsTab.readOnlyTag")}
                        </Tag>
                      </div>
                      {info?.description && <p className="mt-0.5 text-xs leading-relaxed text-tertiary">{info.description}</p>}
                    </div>
                  </div>

                  <div className="flex shrink-0 items-center gap-3 pl-[48px] sm:pl-0">
                    {enabled && config && (
                      <div className="flex items-center gap-1.5 border border-line bg-card py-1.5 pl-2.5 pr-1.5">
                        <span className="whitespace-nowrap text-[11px] text-tertiary">{config.label}</span>
                        <input
                          type="number"
                          aria-label={`${label}: ${config.label}`}
                          min={config.min}
                          max={config.max}
                          value={values[config.key] ?? config.default}
                          onChange={(e) => {
                            const parsed = parseInt(e.target.value, 10);
                            const clamped = Math.min(config.max, Math.max(config.min, Number.isNaN(parsed) ? config.default : parsed));
                            onValueChange(config.key, clamped);
                          }}
                          className="w-9 bg-transparent text-right text-xs font-medium text-primary outline-none [-moz-appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
                        />
                      </div>
                    )}
                    <ToggleSwitch enabled={enabled} label={label} onClick={() => onToggle(tool)} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}
