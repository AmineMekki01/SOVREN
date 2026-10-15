import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import { Loader2, Plus, Rocket, Settings, Trash2, Calendar, Clock, Power, ChevronDown, ChevronRight, Pencil } from "lucide-react";
import type { AgentEvalAssertions, EvalToolArgumentAssertions, AgentEvalTestSetDetail, AgentEvalRun, AgentEvalSchedule, AgentEvalScheduleCreate, AgentEvalTestCreate, KnowledgeSource, SyncDocumentStatus } from "@/lib/api";
import { api } from "@/lib/api";
import { formatElapsedDuration } from "../agentUtils";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import Input from "@/components/ui/Input";
import Textarea from "@/components/ui/Textarea";
import Select from "@/components/ui/Select";
import Field from "@/components/ui/Field";
import Tag from "@/components/ui/Tag";
import { Table, THead, TH, TRow, TCell } from "@/components/ui/Table";

interface AssignedToolOption {
  slug: string;
  label: string;
}

interface Props {
  assignedTools: AssignedToolOption[];
  connectedSources: KnowledgeSource[];
  evalTestSets: AgentEvalTestSetDetail[];
  evalRuns: AgentEvalRun[];
  evalLoading: boolean;
  evalSubTab: "tests" | "runs" | "schedules";
  setEvalSubTab: (t: "tests" | "runs" | "schedules") => void;
  agentSlug: string;
  evalSchedules: AgentEvalSchedule[];
  onSchedulesChanged: () => void;
  onTestDataChanged: () => void;
  onLaunchRun: () => void;
  onViewRun: (run: AgentEvalRun) => void;
  onDeleteRun: (run: AgentEvalRun) => void;
}

function getFrequencies(t: TFunction) {
  return [
    { label: t("evalTab.freqMinutes"), value: "minutes", singular: t("evalTab.freqMinutesSingular"), plural: t("evalTab.freqMinutesPlural") },
    { label: t("evalTab.freqHours"), value: "hours", singular: t("evalTab.freqHoursSingular"), plural: t("evalTab.freqHoursPlural") },
    { label: t("evalTab.freqDays"), value: "days", singular: t("evalTab.freqDaysSingular"), plural: t("evalTab.freqDaysPlural") },
    { label: t("evalTab.freqWeeks"), value: "weeks", singular: t("evalTab.freqWeeksSingular"), plural: t("evalTab.freqWeeksPlural") },
    { label: t("evalTab.freqMonths"), value: "months", singular: t("evalTab.freqMonthsSingular"), plural: t("evalTab.freqMonthsPlural") },
    { label: t("evalTab.freqYears"), value: "years", singular: t("evalTab.freqYearsSingular"), plural: t("evalTab.freqYearsPlural") },
  ];
}

function timeAgo(t: TFunction, iso: string | null): string {
  if (!iso) return t("evalTab.never");
  const diff = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return t("evalTab.justNow");
  if (mins < 60) return t("evalTab.minsAgo", { count: mins });
  const hours = Math.floor(mins / 60);
  if (hours < 24) return t("evalTab.hoursAgo", { count: hours });
  const days = Math.floor(hours / 24);
  return t("evalTab.daysAgo", { count: days });
}

function formatFrequency(t: TFunction, freq: string, interval: number): string {
  const frequencies = getFrequencies(t);
  const f = frequencies.find((x) => x.value === freq);
  if (interval === 1) return t("evalTab.everyUnit", { unit: f ? f.singular : freq });
  return t("evalTab.everyNUnit", { n: interval, unit: f ? f.plural : freq });
}

function toLocalDatetime(dt: string): string {
  const d = new Date(dt);
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 16);
}

const STATUS_TAG: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  completed: "success",
  running: "warning",
  failed: "danger",
  pending: "neutral",
};

type SourceAssertionKey = "allowedDocumentIds" | "requiredDocumentIds" | "forbiddenDocumentIds";

interface EvalDocumentOption extends SyncDocumentStatus {
  knowledgeSourceName: string;
  knowledgeSourceSlug: string;
}

interface AssertionFormDraft {
  exactAnswer: string;
  mustContain: string;
  mustNotContain: string;
  regex: string;
  requiredTools: string;
  forbiddenTools: string;
  toolArguments: Record<string, string>;
  allowedDocumentIds: string;
  requiredDocumentIds: string;
  forbiddenDocumentIds: string;
  requireCitations: boolean;
}

const splitLines = (value: string) => value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);

function makeAssertionDraft(assertions?: AgentEvalAssertions | null): AssertionFormDraft {
  return {
    exactAnswer: assertions?.output?.exact ?? "",
    mustContain: (assertions?.output?.must_contain ?? []).join("\n"),
    mustNotContain: (assertions?.output?.must_not_contain ?? []).join("\n"),
    regex: (assertions?.output?.regex ?? []).join("\n"),
    requiredTools: (assertions?.tools?.required ?? []).join("\n"),
    forbiddenTools: (assertions?.tools?.forbidden ?? []).join("\n"),
    toolArguments: Object.fromEntries(
      Object.entries(assertions?.tools?.arguments ?? {}).map(([slug, spec]) => [slug, JSON.stringify(spec, null, 2)])
    ),
    allowedDocumentIds: (assertions?.sources?.allowed_document_ids ?? assertions?.sources?.allowed_ids ?? []).join("\n"),
    requiredDocumentIds: (assertions?.sources?.required_document_ids ?? assertions?.sources?.required_ids ?? []).join("\n"),
    forbiddenDocumentIds: (assertions?.sources?.forbidden_document_ids ?? assertions?.sources?.forbidden_ids ?? []).join("\n"),
    requireCitations: assertions?.sources?.require_citations ?? false,
  };
}

function parseJsonObject(value: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(value);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Expected a JSON object");
  }
  return parsed as Record<string, unknown>;
}

interface ToolAssertionOption extends AssignedToolOption {
  assigned: boolean;
}

function ToolAssertionPicker({
  label,
  options,
  selected,
  emptyText,
  onChange,
}: {
  label: string;
  options: ToolAssertionOption[];
  selected: string[];
  emptyText: string;
  onChange: (slug: string, checked: boolean) => void;
}) {
  return (
    <Field label={label}>
      <div className="max-h-36 space-y-1 overflow-y-auto rounded-lg border border-line bg-canvas p-2">
        {options.length ? options.map((tool) => {
          const checked = selected.includes(tool.slug);
          return (
            <label key={tool.slug} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-xs text-secondary hover:bg-hover">
              <input
                type="checkbox"
                checked={checked}
                disabled={!tool.assigned && !checked}
                aria-label={`${label}: ${tool.label}`}
                onChange={(e) => onChange(tool.slug, e.target.checked)}
                className="h-3.5 w-3.5 accent-brand"
              />
              <span className="truncate">{tool.label}</span>
              {!tool.assigned && <span className="ml-auto text-[10px] text-tertiary">{emptyText}</span>}
            </label>
          );
        }) : <p className="px-2 py-2 text-xs text-tertiary">{emptyText}</p>}
      </div>
    </Field>
  );
}

function DocumentAssertionField({
  label,
  documentIds,
  documents,
  emptyText,
  removedText,
  chooseText,
  onOpen,
}: {
  label: string;
  documentIds: string[];
  documents: EvalDocumentOption[];
  emptyText: string;
  removedText: string;
  chooseText: string;
  onOpen: () => void;
}) {
  const documentsById = new Map(documents.map((document) => [document.source_id, document]));
  return (
    <Field label={label}>
      <div className="space-y-2 rounded-lg border border-line bg-card p-2.5">
        {documentIds.length ? (
          <div className="flex flex-wrap gap-1.5">
            {documentIds.map((id) => {
              const document = documentsById.get(id);
              return (
                <span key={id} title={document ? `${document.knowledgeSourceName}: ${document.title}` : id} className="max-w-full truncate rounded bg-canvas px-2 py-1 text-[11px] text-secondary">
                  {document ? document.title : `${id} · ${removedText}`}
                </span>
              );
            })}
          </div>
        ) : <p className="text-xs text-tertiary">{emptyText}</p>}
        <button type="button" aria-label={`${label}: ${chooseText}`} onClick={onOpen} className="flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-brand hover:bg-hover">
          <Plus className="h-3.5 w-3.5" />
          {chooseText}
        </button>
      </div>
    </Field>
  );
}

function buildAssertions(draft: AssertionFormDraft): AgentEvalAssertions {
  const toolArguments: Record<string, EvalToolArgumentAssertions> = {};
  for (const [toolSlug, text] of Object.entries(draft.toolArguments)) {
    if (!text.trim()) continue;
    const spec = parseJsonObject(text) as EvalToolArgumentAssertions;
    if (spec.required_keys?.length || Object.keys(spec.equals ?? {}).length) {
      toolArguments[toolSlug] = spec;
    }
  }
  const mustContain = splitLines(draft.mustContain);
  const mustNotContain = splitLines(draft.mustNotContain);
  const regexPatterns = splitLines(draft.regex);
  const requiredTools = splitLines(draft.requiredTools);
  const forbiddenTools = splitLines(draft.forbiddenTools);
  const requiredDocumentIds = splitLines(draft.requiredDocumentIds);
  const allowedDocumentIds = splitLines(draft.allowedDocumentIds);
  const forbiddenDocumentIds = splitLines(draft.forbiddenDocumentIds);
  const output: NonNullable<AgentEvalAssertions["output"]> = {};
  if (draft.exactAnswer.length) output.exact = draft.exactAnswer;
  if (mustContain.length) output.must_contain = mustContain;
  if (mustNotContain.length) output.must_not_contain = mustNotContain;
  if (regexPatterns.length) output.regex = regexPatterns;
  const tools: NonNullable<AgentEvalAssertions["tools"]> = {};
  if (requiredTools.length) tools.required = requiredTools;
  if (forbiddenTools.length) tools.forbidden = forbiddenTools;
  if (Object.keys(toolArguments).length) tools.arguments = toolArguments;
  const sources: NonNullable<AgentEvalAssertions["sources"]> = {};
  if (allowedDocumentIds.length) sources.allowed_document_ids = allowedDocumentIds;
  if (requiredDocumentIds.length) sources.required_document_ids = requiredDocumentIds;
  if (forbiddenDocumentIds.length) sources.forbidden_document_ids = forbiddenDocumentIds;
  if (draft.requireCitations) sources.require_citations = true;
  const assertions: AgentEvalAssertions = {};
  if (Object.keys(output).length) assertions.output = output;
  if (Object.keys(tools).length) assertions.tools = tools;
  if (Object.keys(sources).length) assertions.sources = sources;
  return assertions;
}

export default function EvalTab({
  assignedTools, connectedSources, evalTestSets, evalRuns, evalLoading, evalSubTab, setEvalSubTab,
  agentSlug, evalSchedules, onSchedulesChanged, onTestDataChanged,
  onLaunchRun, onViewRun, onDeleteRun,
}: Props) {
  const { t } = useTranslation("adminAgents");
  const FREQUENCIES = getFrequencies(t);
  const [expandedSets, setExpandedSets] = useState<Set<string>>(new Set());
  const [expandedAnswers, setExpandedAnswers] = useState<Set<string>>(new Set());
  const [showTestSetForm, setShowTestSetForm] = useState(false);
  const [editingTestSet, setEditingTestSet] = useState<string | null>(null);
  const [testSetForm, setTestSetForm] = useState({ name: "", description: "" });
  const [showTestForm, setShowTestForm] = useState<string | null>(null);
  const [editingTest, setEditingTest] = useState<{ testSetId: string; testId: string } | null>(null);
  const [testForm, setTestForm] = useState<AgentEvalTestCreate>({ question: "", expected_answer: "" });
  const [assertionDraft, setAssertionDraft] = useState<AssertionFormDraft>(() => makeAssertionDraft());
  const [toolArgumentJsonError, setToolArgumentJsonError] = useState(false);
  const [toolArgumentSlug, setToolArgumentSlug] = useState(assignedTools[0]?.slug ?? "");
  const checkedToolSlugs = new Set([
    ...splitLines(assertionDraft.requiredTools),
    ...splitLines(assertionDraft.forbiddenTools),
    ...Object.keys(assertionDraft.toolArguments),
  ]);
  const assignedToolSlugs = new Set(assignedTools.map((tool) => tool.slug));
  const toolAssertionOptions: ToolAssertionOption[] = [
    ...assignedTools.map((tool) => ({ ...tool, assigned: true })),
    ...Array.from(checkedToolSlugs)
      .filter((slug) => !assignedToolSlugs.has(slug))
      .map((slug) => ({ slug, label: slug, assigned: false })),
  ];
  const activeToolArgumentSlug = toolAssertionOptions.some((tool) => tool.slug === toolArgumentSlug)
    ? toolArgumentSlug
    : toolAssertionOptions[0]?.slug ?? "";
  const [sourcePickerTarget, setSourcePickerTarget] = useState<SourceAssertionKey | null>(null);
  const [sourcePickerSelection, setSourcePickerSelection] = useState<Set<string>>(new Set());
  const [sourceSearch, setSourceSearch] = useState("");
  const [sourceDocuments, setSourceDocuments] = useState<EvalDocumentOption[]>([]);
  const [sourcePickerLoading, setSourcePickerLoading] = useState(false);
  const [sourcePickerError, setSourcePickerError] = useState(false);
  const currentConnectedSlugs = new Set(connectedSources.map((source) => source.slug));
  const currentSourceDocuments = sourceDocuments.filter((document) => currentConnectedSlugs.has(document.knowledgeSourceSlug));
  const sourceDocumentsById = new Map(currentSourceDocuments.map((document) => [document.source_id, document]));
  const sourceQuery = sourceSearch.trim().toLowerCase();
  const filteredDocuments = currentSourceDocuments.filter((document) =>
    [document.title, document.file_name, document.knowledgeSourceName, document.knowledgeSourceSlug, document.source_type]
      .some((value) => typeof value === "string" && value.toLowerCase().includes(sourceQuery))
  );
  const unavailableSelectedDocumentIds = Array.from(sourcePickerSelection).filter((id) => !sourceDocumentsById.has(id));
  const filteredUnavailableDocumentIds = unavailableSelectedDocumentIds.filter((id) => id.toLowerCase().includes(sourceQuery));

  const [showScheduleForm, setShowScheduleForm] = useState(false);
  const [editingSchedule, setEditingSchedule] = useState<AgentEvalSchedule | null>(null);
  const [scheduleForm, setScheduleForm] = useState<AgentEvalScheduleCreate>({
    name: "",
    frequency: "days",
    interval: 1,
    start_date: new Date().toISOString().slice(0, 16),
    end_date: null,
    test_set_ids: [],
    thresholds: { answer_correctness: 0.5, faithfulness: 0.5, answer_relevancy: 0.5 },
    enabled: true,
  });

  const totalTests = evalTestSets.reduce((sum, ts) => sum + ts.tests.length, 0);

  const toggleToolAssertion = (
    kind: "requiredTools" | "forbiddenTools",
    slug: string,
    checked: boolean,
  ) => {
    const otherKind = kind === "requiredTools" ? "forbiddenTools" : "requiredTools";
    const selected = new Set(splitLines(assertionDraft[kind]));
    const other = new Set(splitLines(assertionDraft[otherKind]));
    if (checked) {
      selected.add(slug);
      other.delete(slug);
    } else {
      selected.delete(slug);
    }
    setAssertionDraft({
      ...assertionDraft,
      [kind]: Array.from(selected).join("\n"),
      [otherKind]: Array.from(other).join("\n"),
    });
  };

  const setToolArgumentDraft = (slug: string, value: string) => {
    setAssertionDraft({
      ...assertionDraft,
      toolArguments: { ...assertionDraft.toolArguments, [slug]: value },
    });
    setToolArgumentJsonError(false);
  };

  const loadConnectedDocuments = async () => {
    setSourcePickerLoading(true);
    setSourcePickerError(false);
    setSourceDocuments([]);
    try {
      const statuses = await Promise.all(connectedSources.map((source) => api.getSyncStatus(source.slug)));
      const documents = statuses.flatMap((status) => {
        const knowledgeSource = connectedSources.find((source) => source.slug === status.slug);
        return status.documents.map((document) => ({
          ...document,
          knowledgeSourceName: knowledgeSource?.name ?? status.slug,
          knowledgeSourceSlug: status.slug,
        }));
      });
      setSourceDocuments(documents.sort((a, b) =>
        a.knowledgeSourceName.localeCompare(b.knowledgeSourceName) || a.title.localeCompare(b.title)
      ));
    } catch {
      setSourcePickerError(true);
    } finally {
      setSourcePickerLoading(false);
    }
  };

  const openSourcePicker = (target: SourceAssertionKey) => {
    setSourcePickerTarget(target);
    setSourcePickerSelection(new Set(splitLines(assertionDraft[target])));
    setSourceSearch("");
    void loadConnectedDocuments();
  };

  const toggleSourcePickerSelection = (id: string, checked: boolean) => {
    setSourcePickerSelection((previous) => {
      const next = new Set(previous);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  };

  const applySourcePickerSelection = () => {
    if (sourcePickerTarget) {
      setAssertionDraft({
        ...assertionDraft,
        [sourcePickerTarget]: Array.from(sourcePickerSelection).join("\n"),
      });
    }
    setSourcePickerTarget(null);
  };

  const toggleSet = (id: string) => {
    setExpandedSets((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const toggleAnswer = (id: string) => {
    setExpandedAnswers((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleEditTestSet = (id: string | null) => {
    if (id) {
      const ts = evalTestSets.find((x) => x.id === id);
      if (ts) {
        setTestSetForm({ name: ts.name, description: ts.description ?? "" });
        setEditingTestSet(id);
      }
    } else {
      setTestSetForm({ name: "", description: "" });
      setEditingTestSet(null);
    }
    setShowTestSetForm(true);
  };

  const handleSaveTestSet = async () => {
    if (!testSetForm.name.trim()) return;
    try {
      if (editingTestSet) {
        await api.updateEvalTestSet(agentSlug, editingTestSet, testSetForm);
      } else {
        await api.createEvalTestSet(agentSlug, testSetForm);
      }
      setShowTestSetForm(false);
      onTestDataChanged();
    } catch (err) {
      alert(err instanceof Error ? err.message : t("evalTab.saveTestSetFailed"));
    }
  };

  const handleDeleteTestSet = async (id: string) => {
    if (!confirm(t("evalTab.deleteTestSetConfirm"))) return;
    try {
      await api.deleteEvalTestSet(agentSlug, id);
      onTestDataChanged();
    } catch {
      alert(t("evalTab.deleteTestSetFailed"));
    }
  };

  const handleAddTest = (testSetId: string) => {
    setTestForm({ question: "", expected_answer: "" });
    setAssertionDraft(makeAssertionDraft());
    setToolArgumentJsonError(false);
    setToolArgumentSlug(assignedTools[0]?.slug ?? "");
    setEditingTest(null);
    setShowTestForm(testSetId);
  };

  const handleEditTest = (
    testSetId: string,
    testId: string,
    question: string,
    expected_answer: string,
    assertions?: AgentEvalAssertions | null,
  ) => {
    setTestForm({ question, expected_answer });
    setAssertionDraft(makeAssertionDraft(assertions));
    setToolArgumentJsonError(false);
    setToolArgumentSlug(Object.keys(assertions?.tools?.arguments ?? {})[0] ?? assignedTools[0]?.slug ?? "");
    setEditingTest({ testSetId, testId });
    setShowTestForm(testSetId);
  };

  const handleSaveTest = async () => {
    if (!testForm.question.trim() || !testForm.expected_answer.trim() || !showTestForm) return;
    let assertions: AgentEvalAssertions;
    try {
      assertions = buildAssertions(assertionDraft);
      setToolArgumentJsonError(false);
    } catch {
      setToolArgumentJsonError(true);
      return;
    }
    const payload = { ...testForm, assertions };
    try {
      if (editingTest) {
        await api.updateEvalTest(agentSlug, editingTest.testSetId, editingTest.testId, payload);
      } else {
        await api.createEvalTest(agentSlug, showTestForm, payload);
      }
      setShowTestForm(null);
      setEditingTest(null);
      onTestDataChanged();
    } catch (err) {
      alert(err instanceof Error ? err.message : t("evalTab.saveTestFailed"));
    }
  };

  const handleDeleteTest = async (testSetId: string, testId: string) => {
    if (!confirm(t("evalTab.deleteTestConfirm"))) return;
    try {
      await api.deleteEvalTest(agentSlug, testSetId, testId);
      onTestDataChanged();
    } catch {
      alert(t("evalTab.deleteTestFailed"));
    }
  };

  const handleEditSchedule = (s: AgentEvalSchedule | null) => {
    setEditingSchedule(s);
    setScheduleForm(s ? {
      name: s.name,
      frequency: s.frequency,
      interval: s.interval,
      start_date: toLocalDatetime(s.start_date),
      end_date: s.end_date ? toLocalDatetime(s.end_date) : null,
      test_set_ids: s.test_set_ids ?? [],
      thresholds: s.thresholds ?? { answer_correctness: 0.5, faithfulness: 0.5, answer_relevancy: 0.5 },
      enabled: s.enabled,
    } : {
      name: "",
      frequency: "days",
      interval: 1,
      start_date: new Date().toISOString().slice(0, 16),
      end_date: null,
      test_set_ids: [],
      thresholds: { answer_correctness: 0.5, faithfulness: 0.5, answer_relevancy: 0.5 },
      enabled: true,
    });
    setShowScheduleForm(true);
  };

  const handleSaveSchedule = async () => {
    if (!scheduleForm.name.trim()) return;
    try {
      const payload = {
        ...scheduleForm,
        start_date: new Date(scheduleForm.start_date).toISOString(),
        end_date: scheduleForm.end_date ? new Date(scheduleForm.end_date).toISOString() : null,
      };
      if (editingSchedule) {
        await api.updateEvalSchedule(agentSlug, editingSchedule.id, payload);
      } else {
        await api.createEvalSchedule(agentSlug, payload);
      }
      setShowScheduleForm(false);
      onSchedulesChanged();
    } catch (err) {
      alert(err instanceof Error ? err.message : t("evalTab.saveScheduleFailed"));
    }
  };

  const handleDeleteSchedule = async (s: AgentEvalSchedule) => {
    if (!confirm(t("evalTab.deleteScheduleConfirm"))) return;
    try {
      await api.deleteEvalSchedule(agentSlug, s.id);
      onSchedulesChanged();
    } catch {
      alert(t("evalTab.toggleScheduleFailed"));
    }
  };

  const handleToggleSchedule = async (s: AgentEvalSchedule) => {
    try {
      await api.updateEvalSchedule(agentSlug, s.id, { enabled: !s.enabled });
      onSchedulesChanged();
    } catch {
      alert(t("evalTab.toggleScheduleFailed"));
    }
  };

  return (
    <div className="w-full min-w-0 space-y-5">
      <div className="flex items-center gap-1 border-b border-line">
        {(
          [
            ["tests", "evalTab.tabTestSets"],
            ["runs", "evalTab.tabRuns"],
            ["schedules", "evalTab.tabSchedules"],
          ] as const
        ).map(([tab, labelKey]) => (
          <button
            key={tab}
            onClick={() => setEvalSubTab(tab)}
            className={`border-b-2 px-3 py-2 text-sm font-medium transition ${
              evalSubTab === tab
                ? "border-brand text-primary"
                : "border-transparent text-tertiary hover:text-secondary"
            }`}
          >
            {t(labelKey)}
          </button>
        ))}
      </div>

      {evalLoading ? (
        <div className="flex items-center justify-center py-12">
          <Loader2 className="h-5 w-5 animate-spin text-tertiary" />
        </div>
      ) : evalSubTab === "tests" ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                <h3 className="text-base font-semibold text-primary">{t("evalTab.testSetsHeading")}</h3>
                <span className="text-xs tabular-nums text-tertiary">{t("evalTab.testSetSummary", { sets: evalTestSets.length, total: totalTests })}</span>
              </div>
              <p className="mt-0.5 text-xs text-tertiary">{t("evalTab.testSetsIntro")}</p>
            </div>
            <Button variant="secondary" size="sm" onClick={() => handleEditTestSet(null)}>
              <Plus className="h-3.5 w-3.5" /> {t("evalTab.newTestSet")}
            </Button>
          </div>

          {showTestSetForm && (
            <div className="space-y-4 rounded-lg border border-line bg-card p-4 sm:p-5">
              <div>
                <h4 className="text-sm font-semibold text-primary">{editingTestSet ? t("evalTab.editTestSet") : t("evalTab.newTestSet")}</h4>
                <p className="mt-0.5 text-xs text-tertiary">{t("evalTab.testSetFormIntro")}</p>
              </div>
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Field label={t("evalTab.testSetNameLabel")} htmlFor="eval-test-set-name">
                  <Input
                    id="eval-test-set-name"
                    value={testSetForm.name}
                    onChange={(e) => setTestSetForm({ ...testSetForm, name: e.target.value })}
                    placeholder={t("evalTab.testSetNamePlaceholder")}
                  />
                </Field>
                <Field label={t("evalTab.descriptionLabel")} htmlFor="eval-test-set-description">
                  <Input
                    id="eval-test-set-description"
                    value={testSetForm.description}
                    onChange={(e) => setTestSetForm({ ...testSetForm, description: e.target.value })}
                    placeholder={t("evalTab.descriptionOptionalPlaceholder")}
                  />
                </Field>
              </div>
              <div className="flex justify-end gap-2 border-t border-line pt-3">
                <Button variant="secondary" size="sm" onClick={() => setShowTestSetForm(false)}>
                  {t("evalTab.cancel")}
                </Button>
                <Button variant="primary" size="sm" onClick={handleSaveTestSet} disabled={!testSetForm.name.trim()}>
                  {editingTestSet ? t("evalTab.update") : t("evalTab.create")}
                </Button>
              </div>
            </div>
          )}

          {evalTestSets.length === 0 && !showTestSetForm ? (
            <div className="border border-dashed border-line px-6 py-8 text-center">
              <p className="text-sm text-tertiary">{t("evalTab.noTestSetsYet")}</p>
              <p className="mt-1 text-xs text-tertiary">{t("evalTab.createTestSetHint")}</p>
            </div>
          ) : (
            <div className="space-y-3">
              {evalTestSets.map((ts) => (
                <section key={ts.id} className="overflow-hidden rounded-lg border border-line bg-card">
                  <div className="flex items-center justify-between gap-3 px-4 py-3">
                    <button
                      type="button"
                      aria-expanded={expandedSets.has(ts.id)}
                      onClick={() => toggleSet(ts.id)}
                      className="flex min-w-0 flex-1 items-center gap-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand"
                    >
                      {expandedSets.has(ts.id) ? (
                        <ChevronDown className="h-4 w-4 shrink-0 text-tertiary" />
                      ) : (
                        <ChevronRight className="h-4 w-4 shrink-0 text-tertiary" />
                      )}
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                          <span className="text-sm font-semibold text-primary">{ts.name}</span>
                          <span className="rounded bg-canvas px-1.5 py-0.5 text-[10px] text-tertiary">{t("evalTab.testsCount", { count: ts.tests.length })}</span>
                        </span>
                        {ts.description && <span className="mt-0.5 block truncate text-xs text-tertiary">{ts.description}</span>}
                      </span>
                    </button>
                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        onClick={() => handleAddTest(ts.id)}
                        className="flex items-center gap-1 rounded px-2 py-1 text-xs text-secondary transition hover:bg-hover hover:text-brand"
                        title={t("evalTab.addTest")}
                      >
                        <Plus className="h-3.5 w-3.5" /> {t("evalTab.addTestButton")}
                      </button>
                      <button aria-label={t("evalTab.edit")}
                        onClick={() => handleEditTestSet(ts.id)}
                        className="text-tertiary transition hover:text-secondary"
                        title={t("evalTab.edit")}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button aria-label={t("evalTab.delete")}
                        onClick={() => handleDeleteTestSet(ts.id)}
                        className="text-tertiary transition hover:text-danger"
                        title={t("evalTab.delete")}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {expandedSets.has(ts.id) && (
                    <div className="border-t border-line">
                      {showTestForm === ts.id && (
                        <div className="space-y-4 border-b border-line bg-canvas/50 px-4 py-4 sm:px-5">
                          <div>
                            <h4 className="text-sm font-semibold text-primary">
                              {editingTest ? t("evalTab.editTest") : t("evalTab.addTestButton")}
                            </h4>
                            <p className="mt-0.5 text-xs text-tertiary">{t("evalTab.testFormIntro")}</p>
                          </div>
                          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                            <Field label={t("evalTab.questionLabel")} htmlFor="eval-test-question">
                              <Textarea
                                id="eval-test-question"
                                value={testForm.question}
                                onChange={(e) => setTestForm({ ...testForm, question: e.target.value })}
                                placeholder={t("evalTab.questionPlaceholder")}
                                rows={3}
                              />
                            </Field>
                            <Field label={t("evalTab.expectedAnswerLabel")} htmlFor="eval-test-answer">
                              <Textarea
                                id="eval-test-answer"
                                value={testForm.expected_answer}
                                onChange={(e) => setTestForm({ ...testForm, expected_answer: e.target.value })}
                                placeholder={t("evalTab.expectedAnswerPlaceholder")}
                                rows={3}
                              />
                            </Field>
                          </div>
                          <details className="rounded-lg border border-line bg-card">
                            <summary className="flex cursor-pointer items-center justify-between gap-3 px-3 py-2.5 text-sm font-medium text-secondary">
                              <span>{t("evalTab.deterministicChecks")}</span>
                              <span className="text-[10px] font-normal uppercase tracking-wide text-tertiary">{t("evalTab.optional")}</span>
                            </summary>
                            <div className="grid gap-4 border-t border-line p-3 lg:grid-cols-3">
                              <div className="space-y-3">
                                <h5 className="text-xs font-semibold text-primary">{t("evalTab.outputChecks")}</h5>
                                <Field label={t("evalTab.exactAnswer")} hint={t("evalTab.exactAnswerHint")} htmlFor="eval-assert-exact-answer">
                                  <Textarea id="eval-assert-exact-answer" rows={2} value={assertionDraft.exactAnswer} onChange={(e) => setAssertionDraft({ ...assertionDraft, exactAnswer: e.target.value })} />
                                </Field>
                                <Field label={t("evalTab.mustContain")} htmlFor="eval-assert-must-contain">
                                  <Textarea id="eval-assert-must-contain" rows={2} value={assertionDraft.mustContain} placeholder={t("evalTab.onePerLine")} onChange={(e) => setAssertionDraft({ ...assertionDraft, mustContain: e.target.value })} />
                                </Field>
                                <Field label={t("evalTab.mustNotContain")} htmlFor="eval-assert-must-not-contain">
                                  <Textarea id="eval-assert-must-not-contain" rows={2} value={assertionDraft.mustNotContain} placeholder={t("evalTab.onePerLine")} onChange={(e) => setAssertionDraft({ ...assertionDraft, mustNotContain: e.target.value })} />
                                </Field>
                                <Field label={t("evalTab.regexPatterns")} hint={t("evalTab.regexHint")} htmlFor="eval-assert-regex">
                                  <Textarea id="eval-assert-regex" rows={2} value={assertionDraft.regex} placeholder={t("evalTab.onePerLine")} onChange={(e) => setAssertionDraft({ ...assertionDraft, regex: e.target.value })} />
                                </Field>
                              </div>
                              <div className="space-y-3">
                                <h5 className="text-xs font-semibold text-primary">{t("evalTab.toolChecks")}</h5>
                                <ToolAssertionPicker
                                  label={t("evalTab.requiredTools")}
                                  options={toolAssertionOptions}
                                  selected={splitLines(assertionDraft.requiredTools)}
                                  emptyText={t("evalTab.noAssignedTools")}
                                  onChange={(slug, checked) => toggleToolAssertion("requiredTools", slug, checked)}
                                />
                                <ToolAssertionPicker
                                  label={t("evalTab.forbiddenTools")}
                                  options={toolAssertionOptions}
                                  selected={splitLines(assertionDraft.forbiddenTools)}
                                  emptyText={t("evalTab.noAssignedTools")}
                                  onChange={(slug, checked) => toggleToolAssertion("forbiddenTools", slug, checked)}
                                />
                                <Field label={t("evalTab.toolArgumentChecks")} hint={t("evalTab.toolArgumentsHint")}>
                                  {toolAssertionOptions.length > 0 ? (
                                    <div className="space-y-2">
                                      <Select
                                        aria-label={t("evalTab.toolArgumentChecks")}
                                        value={activeToolArgumentSlug}
                                        onChange={(e) => setToolArgumentSlug(e.target.value)}
                                      >
                                        {toolAssertionOptions.map((tool) => (
                                          <option key={tool.slug} value={tool.slug}>
                                            {tool.label}{tool.assigned ? "" : ` (${t("evalTab.toolNoLongerAssigned")})`}
                                          </option>
                                        ))}
                                      </Select>
                                      <Textarea
                                        id="eval-assert-tool-arguments"
                                        rows={4}
                                        value={assertionDraft.toolArguments[activeToolArgumentSlug] ?? ""}
                                        placeholder={'{"required_keys":["query"]}'}
                                        aria-label={`${t("evalTab.toolArgumentChecks")}: ${activeToolArgumentSlug}`}
                                        onChange={(e) => setToolArgumentDraft(activeToolArgumentSlug, e.target.value)}
                                      />
                                    </div>
                                  ) : <p className="text-xs text-tertiary">{t("evalTab.noAssignedTools")}</p>}
                                </Field>
                              </div>
                              <div className="space-y-3">
                                <h5 className="text-xs font-semibold text-primary">{t("evalTab.sourceChecks")}</h5>
                                <DocumentAssertionField
                                  label={t("evalTab.allowedSources")}
                                  documentIds={splitLines(assertionDraft.allowedDocumentIds)}
                                  documents={currentSourceDocuments}
                                  emptyText={t("evalTab.noSourcesSelected")}
                                  removedText={t("evalTab.sourceNoLongerAttached")}
                                  chooseText={t("evalTab.chooseSources")}
                                  onOpen={() => openSourcePicker("allowedDocumentIds")}
                                />
                                <DocumentAssertionField
                                  label={t("evalTab.requiredSources")}
                                  documentIds={splitLines(assertionDraft.requiredDocumentIds)}
                                  documents={currentSourceDocuments}
                                  emptyText={t("evalTab.noSourcesSelected")}
                                  removedText={t("evalTab.sourceNoLongerAttached")}
                                  chooseText={t("evalTab.chooseSources")}
                                  onOpen={() => openSourcePicker("requiredDocumentIds")}
                                />
                                <DocumentAssertionField
                                  label={t("evalTab.forbiddenSources")}
                                  documentIds={splitLines(assertionDraft.forbiddenDocumentIds)}
                                  documents={currentSourceDocuments}
                                  emptyText={t("evalTab.noSourcesSelected")}
                                  removedText={t("evalTab.sourceNoLongerAttached")}
                                  chooseText={t("evalTab.chooseSources")}
                                  onOpen={() => openSourcePicker("forbiddenDocumentIds")}
                                />
                                <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-line bg-canvas px-3 py-2.5 text-xs text-secondary">
                                  <input type="checkbox" checked={assertionDraft.requireCitations} onChange={(e) => setAssertionDraft({ ...assertionDraft, requireCitations: e.target.checked })} className="h-3.5 w-3.5 accent-brand" />
                                  {t("evalTab.requireCitations")}
                                </label>
                              </div>
                            </div>
                            {sourcePickerTarget && (
                              <Modal
                                open
                                onClose={() => setSourcePickerTarget(null)}
                                title={t(sourcePickerTarget === "allowedDocumentIds" ? "evalTab.allowedSources" : sourcePickerTarget === "requiredDocumentIds" ? "evalTab.requiredSources" : "evalTab.forbiddenSources")}
                                className="!max-w-2xl max-h-[85vh] overflow-hidden"
                              >
                                <div className="space-y-3 p-4">
                                  <p className="text-xs text-tertiary">{t("evalTab.sourcePickerHint")}</p>
                                  <Input
                                    value={sourceSearch}
                                    onChange={(e) => setSourceSearch(e.target.value)}
                                    placeholder={t("evalTab.searchSources")}
                                    autoFocus
                                  />
                                  <p className="text-[11px] text-tertiary">{t("evalTab.selectedSourcesCount", { count: sourcePickerSelection.size })}</p>
                                  <div className="max-h-[50vh] space-y-1 overflow-y-auto rounded-lg border border-line bg-canvas p-2">
                                    {sourcePickerLoading ? (
                                      <div className="flex items-center justify-center gap-2 py-8 text-sm text-tertiary">
                                        <Loader2 className="h-4 w-4 animate-spin" />{t("evalTab.loadingDocuments")}
                                      </div>
                                    ) : sourcePickerError ? (
                                      <div className="flex flex-col items-center gap-2 py-8 text-sm text-tertiary">
                                        <span>{t("evalTab.documentsLoadFailed")}</span>
                                        <Button variant="secondary" size="sm" onClick={loadConnectedDocuments}>{t("evalTab.retryDocuments")}</Button>
                                      </div>
                                    ) : (
                                      <>
                                        {filteredDocuments.map((document) => (
                                          <label key={document.source_id} className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 hover:bg-hover">
                                            <input
                                              type="checkbox"
                                              checked={sourcePickerSelection.has(document.source_id)}
                                              aria-label={`${document.title} (${document.knowledgeSourceName})`}
                                              onChange={(e) => toggleSourcePickerSelection(document.source_id, e.target.checked)}
                                              className="h-3.5 w-3.5 accent-brand"
                                            />
                                            <span className="min-w-0 flex-1">
                                              <span className="block truncate text-sm font-medium text-primary">{document.title}</span>
                                              <span className="mt-0.5 block text-[10px] text-tertiary">
                                                {document.knowledgeSourceName} · {document.source_type || document.knowledgeSourceSlug} · {t("evalTab.documentChunks", { count: document.chunk_count })}
                                              </span>
                                            </span>
                                          </label>
                                        ))}
                                        {filteredUnavailableDocumentIds.map((id) => (
                                          <label key={id} className="flex cursor-pointer items-center gap-3 rounded-lg px-3 py-2 hover:bg-hover">
                                            <input
                                              type="checkbox"
                                              checked={sourcePickerSelection.has(id)}
                                              aria-label={id}
                                              onChange={(e) => toggleSourcePickerSelection(id, e.target.checked)}
                                              className="h-3.5 w-3.5 accent-brand"
                                            />
                                            <span className="min-w-0 flex-1">
                                              <span className="block truncate text-xs font-mono text-secondary">{id}</span>
                                              <span className="mt-0.5 block text-[10px] text-warning">{t("evalTab.sourceNoLongerAttached")}</span>
                                            </span>
                                          </label>
                                        ))}
                                        {!filteredDocuments.length && !filteredUnavailableDocumentIds.length && (
                                          <p className="px-3 py-8 text-center text-sm text-tertiary">
                                            {connectedSources.length ? t("evalTab.noSourcesFound") : t("evalTab.noConnectedSources")}
                                          </p>
                                        )}
                                      </>
                                    )}
                                  </div>
                                  <div className="flex justify-end gap-2 border-t border-line pt-3">
                                    <Button variant="secondary" size="sm" onClick={() => setSourcePickerTarget(null)}>
                                      {t("evalTab.cancel")}
                                    </Button>
                                    <Button variant="primary" size="sm" onClick={applySourcePickerSelection} disabled={sourcePickerLoading || sourcePickerError}>
                                      {t("evalTab.applySources")}
                                    </Button>
                                  </div>
                                </div>
                              </Modal>
                            )}
                            {toolArgumentJsonError && <p className="border-t border-line px-3 py-2 text-xs text-danger">{t("evalTab.toolArgumentJsonInvalid")}</p>}
                          </details>
                          <div className="flex justify-end gap-2 border-t border-line pt-3">
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => { setShowTestForm(null); setEditingTest(null); }}
                            >
                              {t("evalTab.cancel")}
                            </Button>
                            <Button
                              variant="primary"
                              size="sm"
                              onClick={handleSaveTest}
                              disabled={!testForm.question.trim() || !testForm.expected_answer.trim()}
                            >
                              {editingTest ? t("evalTab.update") : t("evalTab.add")}
                            </Button>
                          </div>
                        </div>
                      )}

                      {ts.tests.length === 0 && showTestForm !== ts.id ? (
                        <p className="px-4 py-3 text-xs text-tertiary">{t("evalTab.noTestsInSet")}</p>
                      ) : (
                        ts.tests.map((tst, index) => {
                          const answerExpanded = expandedAnswers.has(tst.id);
                          const answerIsLong = tst.expected_answer.length > 240;
                          return (
                            <article key={tst.id} className="flex items-start gap-4 border-t border-line px-4 py-4 first:border-t-0 sm:px-5">
                              <span className="mt-0.5 hidden h-6 w-6 shrink-0 items-center justify-center rounded-full bg-canvas text-[10px] font-medium tabular-nums text-tertiary sm:flex">
                                {index + 1}
                              </span>
                              <div className="min-w-0 flex-1">
                                <p className="eyebrow mb-1">{t("evalTab.qLabel")}</p>
                                <p className="text-sm font-medium leading-relaxed text-primary">{tst.question}</p>
                                <div className="mt-3 max-w-5xl border-l-2 border-brand/20 pl-3">
                                  <p className="text-[10px] font-medium uppercase tracking-wide text-tertiary">{t("evalTab.expectedAnswerLabel")}</p>
                                  <p className={`mt-1 whitespace-pre-wrap text-sm leading-relaxed text-secondary ${answerIsLong && !answerExpanded ? "line-clamp-3" : ""}`}>
                                    {tst.expected_answer}
                                  </p>
                                  {answerIsLong && (
                                    <button
                                      type="button"
                                      onClick={() => toggleAnswer(tst.id)}
                                      aria-expanded={answerExpanded}
                                      className="mt-1 text-xs font-medium text-brand hover:underline"
                                    >
                                      {t(answerExpanded ? "evalTab.showLessAnswer" : "evalTab.showFullAnswer")}
                                    </button>
                                  )}
                                </div>
                              </div>
                              <div className="flex shrink-0 items-center gap-1">
                                <button
                                  type="button"
                                  onClick={() => handleEditTest(ts.id, tst.id, tst.question, tst.expected_answer, tst.assertions)}
                                  className="rounded p-1.5 text-tertiary transition hover:bg-hover hover:text-secondary"
                                  title={t("evalTab.edit")}
                                  aria-label={t("evalTab.edit")}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteTest(ts.id, tst.id)}
                                  className="rounded p-1.5 text-tertiary transition hover:bg-hover hover:text-danger"
                                  title={t("evalTab.delete")}
                                  aria-label={t("evalTab.delete")}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </button>
                              </div>
                            </article>
                          );
                        })
                      )}
                    </div>
                  )}
                </section>
              ))}
            </div>
          )}
        </div>
      ) : evalSubTab === "runs" ? (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="eyebrow">{t("evalTab.evaluationRunsHeading", { count: evalRuns.length })}</p>
            <Button variant="secondary" size="sm" onClick={onLaunchRun} disabled={totalTests === 0}>
              <Rocket className="h-3.5 w-3.5" /> {t("evalTab.launchRun")}
            </Button>
          </div>
          {evalRuns.length === 0 ? (
            <div className="border border-dashed border-line px-6 py-8 text-center">
              <p className="text-sm text-tertiary">{t("evalTab.noRunsYet")}</p>
              <p className="mt-1 text-xs text-tertiary">{t("evalTab.launchRunHint")}</p>
            </div>
          ) : (
            <div className="border border-line bg-card">
              <Table>
                <THead>
                  <TH>{t("evalTab.colName")}</TH>
                  <TH>{t("evalTab.colStatus")}</TH>
                  <TH>{t("evalTab.colConfig")}</TH>
                  <TH>{t("evalTab.colPassRate")}</TH>
                  <TH>{t("evalTab.colDuration")}</TH>
                  <TH>{t("evalTab.colDate")}</TH>
                  <TH align="right"></TH>
                </THead>
                <tbody>
                  {evalRuns.map((r) => (
                    <TRow key={r.id} className="cursor-pointer hover:bg-hover" onClick={() => onViewRun(r)}>
                      <TCell className="font-medium text-primary">{r.name}</TCell>
                      <TCell>
                        <Tag variant={STATUS_TAG[r.status] ?? "neutral"}>
                          {r.status === "running" && <Loader2 className="mr-1 inline h-3 w-3 animate-spin" />}
                          {t(`evalTab.status${r.status.charAt(0).toUpperCase()}${r.status.slice(1)}`, { defaultValue: r.status })}
                        </Tag>
                      </TCell>
                      <TCell>
                        <Tag variant={r.config_source === "draft" ? "warning" : "success"}>
                          {r.config_source === "draft" ? t("evalModals.draft") : t("evalModals.published")}
                        </Tag>
                      </TCell>
                      <TCell>
                        {r.total_tests > 0 ? (
                          <div className="flex items-center gap-2">
                            <div className="h-1.5 w-20 bg-hover">
                              <div className="h-full bg-success" style={{ width: `${(r.pass_count / r.total_tests) * 100}%` }} />
                            </div>
                            <span className="text-xs text-secondary">{r.pass_count}/{r.total_tests}</span>
                          </div>
                        ) : (
                          <span className="text-xs text-tertiary">—</span>
                        )}
                      </TCell>
                      <TCell className="whitespace-nowrap font-mono text-xs text-secondary">
                        {formatElapsedDuration(r.started_at, r.completed_at) ?? <span className="text-tertiary">—</span>}
                      </TCell>
                      <TCell className="whitespace-nowrap text-secondary">{new Date(r.created_at).toLocaleString()}</TCell>
                      <TCell align="right">
                        <button aria-label={t("evalTab.delete")}
                          onClick={(e) => { e.stopPropagation(); onDeleteRun(r); }}
                          className="text-tertiary transition hover:text-danger"
                          title={t("evalTab.delete")}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </TCell>
                    </TRow>
                  ))}
                </tbody>
              </Table>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <p className="eyebrow">{t("evalTab.evaluationSchedulesHeading", { count: evalSchedules.length })}</p>
            <Button variant="secondary" size="sm" onClick={() => handleEditSchedule(null)} disabled={evalTestSets.length === 0}>
              <Plus className="h-3.5 w-3.5" /> {t("evalTab.newSchedule")}
            </Button>
          </div>

          {showScheduleForm && (
            <div className="space-y-4 rounded-lg border border-line bg-card p-4 sm:p-5">
              <div>
                <h4 className="text-sm font-semibold text-primary">{editingSchedule ? t("evalTab.editSchedule") : t("evalTab.newSchedule")}</h4>
                <p className="mt-0.5 text-xs text-tertiary">{t("evalTab.scheduleFormIntro")}</p>
              </div>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <Field label={t("evalTab.scheduleNameLabel")} htmlFor="eval-schedule-name">
                  <Input
                    id="eval-schedule-name"
                    value={scheduleForm.name}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, name: e.target.value })}
                    placeholder={t("evalTab.scheduleNamePlaceholder")}
                  />
                </Field>
                <Field label={t("evalTab.repeatEvery")}>
                  <div className="flex gap-2">
                    <Input
                      type="number"
                      min={1}
                      value={scheduleForm.interval}
                      onChange={(e) => setScheduleForm({ ...scheduleForm, interval: parseInt(e.target.value) || 1 })}
                      className="w-20 shrink-0"
                    />
                    <Select
                      value={scheduleForm.frequency}
                      onChange={(e) => setScheduleForm({ ...scheduleForm, frequency: e.target.value })}
                      className="flex-1"
                    >
                      {FREQUENCIES.map((f) => (
                        <option key={f.value} value={f.value}>{f.label}</option>
                      ))}
                    </Select>
                  </div>
                </Field>
                <Field label={t("evalTab.startDate")} htmlFor="eval-schedule-start">
                  <Input
                    id="eval-schedule-start"
                    type="datetime-local"
                    value={scheduleForm.start_date}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, start_date: e.target.value })}
                  />
                </Field>
                <Field label={t("evalTab.endDateOptional")} htmlFor="eval-schedule-end">
                  <Input
                    id="eval-schedule-end"
                    type="datetime-local"
                    value={scheduleForm.end_date ?? ""}
                    onChange={(e) => setScheduleForm({ ...scheduleForm, end_date: e.target.value || null })}
                  />
                </Field>
              </div>
              <Field label={t("evalTab.testSetsToRun")}>
                <div className="max-h-40 space-y-1 overflow-y-auto rounded-lg border border-line bg-canvas p-2">
                  {evalTestSets.map((ts) => (
                    <label key={ts.id} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-sm text-secondary transition hover:bg-hover">
                      <input
                        type="checkbox"
                        checked={scheduleForm.test_set_ids?.includes(ts.id) ?? false}
                        onChange={(e) => {
                          const ids = new Set(scheduleForm.test_set_ids ?? []);
                          if (e.target.checked) ids.add(ts.id);
                          else ids.delete(ts.id);
                          setScheduleForm({ ...scheduleForm, test_set_ids: Array.from(ids) });
                        }}
                        className="h-3.5 w-3.5 accent-brand"
                      />
                      <span className="truncate">{ts.name} <span className="text-xs text-tertiary">({ts.tests.length})</span></span>
                    </label>
                  ))}
                </div>
              </Field>
              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-line bg-canvas px-3 py-2.5 text-sm text-secondary">
                <input
                  type="checkbox"
                  checked={scheduleForm.enabled}
                  onChange={(e) => setScheduleForm({ ...scheduleForm, enabled: e.target.checked })}
                  className="h-3.5 w-3.5 accent-brand"
                />
                {t("evalTab.enabled")}
              </label>
              <div className="flex justify-end gap-2 border-t border-line pt-3">
                <Button variant="secondary" size="sm" onClick={() => setShowScheduleForm(false)}>
                  {t("evalTab.cancel")}
                </Button>
                <Button variant="primary" size="sm" onClick={handleSaveSchedule}>
                  {editingSchedule ? t("evalTab.update") : t("evalTab.create")}
                </Button>
              </div>
            </div>
          )}

          {evalSchedules.length === 0 && !showScheduleForm ? (
            <div className="border border-dashed border-line px-6 py-8 text-center">
              <Calendar className="mx-auto mb-2 h-8 w-8 text-tertiary" />
              <p className="text-sm text-tertiary">{t("evalTab.noSchedulesYet")}</p>
              <p className="mt-1 text-xs text-tertiary">{t("evalTab.noSchedulesHint")}</p>
            </div>
          ) : (
            evalSchedules.length > 0 && (
              <div className="border border-line bg-card">
                <Table>
                  <THead>
                    <TH>{t("evalTab.colName")}</TH>
                    <TH>{t("evalTab.colFrequency")}</TH>
                    <TH>{t("evalTab.colStatus")}</TH>
                    <TH>{t("evalTab.colLastRun")}</TH>
                    <TH align="right"></TH>
                  </THead>
                  <tbody>
                    {evalSchedules.map((s) => (
                      <TRow key={s.id} className="hover:bg-hover">
                        <TCell className="font-medium text-primary">{s.name}</TCell>
                        <TCell className="text-xs text-secondary">{formatFrequency(t, s.frequency, s.interval)}</TCell>
                        <TCell>
                          <Tag variant={s.enabled ? "success" : "neutral"}>
                            {s.enabled ? t("evalTab.active") : t("evalTab.disabled")}
                          </Tag>
                        </TCell>
                        <TCell className="text-xs text-tertiary">
                          <span className="flex items-center gap-1">
                            <Clock className="h-3 w-3" />
                            {timeAgo(t, s.last_triggered_at)}
                          </span>
                        </TCell>
                        <TCell align="right">
                          <div className="flex items-center justify-end gap-2">
                            <button aria-label={s.enabled ? t("evalTab.disable") : t("evalTab.enable")}
                              onClick={() => handleToggleSchedule(s)}
                              className={`transition ${s.enabled ? "text-success hover:text-warning" : "text-tertiary hover:text-success"}`}
                              title={s.enabled ? t("evalTab.disable") : t("evalTab.enable")}
                            >
                              <Power className="h-3.5 w-3.5" />
                            </button>
                            <button aria-label={t("evalTab.edit")}
                              onClick={() => handleEditSchedule(s)}
                              className="text-tertiary transition hover:text-secondary"
                              title={t("evalTab.edit")}
                            >
                              <Settings className="h-3.5 w-3.5" />
                            </button>
                            <button aria-label={t("evalTab.delete")}
                              onClick={() => handleDeleteSchedule(s)}
                              className="text-tertiary transition hover:text-danger"
                              title={t("evalTab.delete")}
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </TCell>
                      </TRow>
                    ))}
                  </tbody>
                </Table>
              </div>
            )
          )}
        </div>
      )}
    </div>
  );
}
