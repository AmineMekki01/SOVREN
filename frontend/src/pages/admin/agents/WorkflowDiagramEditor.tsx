import ViewportPopover from "@/components/ui/ViewportPopover";
import { type CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";
import {
  addEdge,
  applyEdgeChanges,
  applyNodeChanges,
  Background,
  BaseEdge,
  Controls,
  Edge,
  EdgeChange,
  EdgeLabelRenderer,
  type EdgeProps,
  Handle,
  MarkerType,
  MiniMap,
  Node,
  NodeChange,
  Panel,
  Position,
  reconnectEdge,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  useUpdateNodeInternals,
  type XYPosition,
  type Connection,
} from "@xyflow/react";
import {
  AlertCircle,
  ArrowRight,
  Bot,
  CheckCircle2,
  FileCode,
  Globe,
  HelpCircle,
  LogIn,
  LogOut,
  Loader2,
  Maximize2,
  Minimize2,
  Pencil,
  Play,
  Plus,
  Shuffle,
  SkipForward,
  Sparkles,
  Trash2,
  WandSparkles,
  Wrench,
  X,
  XCircle,
} from "lucide-react";
import {
  api,
  type AgentSetting,
  type AgentWorkflowUpsert,
  type Secret,
  type WorkflowAskUserConfig,
  type WorkflowCondition,
  type WorkflowDefinition,
  type WorkflowEdge,
  type WorkflowHttpAuth,
  type WorkflowHttpConfig,
  type WorkflowInput,
  type WorkflowInputConfig,
  type WorkflowNode,
  type WorkflowOutput,
  type WorkflowOutputConfig,
  type WorkflowPosition,
  type WorkflowStepTrace,
  type WorkflowSummarizeConfig,
  type WorkflowTestRunResult,
  type WorkflowTransformConfig,
  type ToolDefinition,
} from "@/lib/api";
import "@xyflow/react/dist/style.css";
import AskUserCard from "@/pages/chat/components/AskUserCard";
import Button from "@/components/ui/Button";
import Modal from "@/components/ui/Modal";
import YamlEditorPanel from "./YamlEditorPanel";
import WorkflowStepTraceCard from "./WorkflowStepTraceCard";
import { computeTopologicalLevels, createDefaultPosition, graphToYaml, mergeEdgeWaypoints, mergeNodePositions, synthesizeInputOutputNodes, WorkflowYamlError, yamlToGraph } from "./workflowYaml";

export type WorkflowDraft = AgentWorkflowUpsert;

// Must match backend/app/domains/agents/workflow_validation.py's MAX_WORKFLOW_NODES.
const MAX_WORKFLOW_NODES = 15;

interface Props {
  workflowKey: string;
  agentSlug: string;
  agents: AgentSetting[];
  workflow: WorkflowDraft | null;
  onChange: (next: WorkflowDraft) => void;
  onTestRun: (input: Record<string, string>) => Promise<WorkflowTestRunResult>;
  onTestRunContinue?: (token: string, answer: string) => Promise<WorkflowTestRunResult>;
}

export type CanvasNodeData = {
  nodeType: "agent" | "tool" | "http" | "transform" | "input" | "output" | "summarize" | "ask_user";
  label: string;
  agentSlug: string;
  agentName: string;
  toolSlug?: string;
  toolName?: string;
  instructions: string;
  inputs: WorkflowInput[];
  outputs: WorkflowOutput[];
  outputVar: string;
  responseFormat: "text" | "json";
  httpConfig: WorkflowHttpConfig;
  transformConfig: WorkflowTransformConfig;
  inputConfig: WorkflowInputConfig;
  outputConfig: WorkflowOutputConfig;
  summarizeConfig: WorkflowSummarizeConfig;
  askUserConfig: WorkflowAskUserConfig;
  traceStatus?: "ok" | "skipped" | "failed" | null;
  sourceEdgeIds?: string[];
  targetEdgeIds?: string[];
} & Record<string, unknown>;


export const edgeHandleId = (edgeId: string, side: "source" | "target"): string => `${edgeId}__${side}`;
export const handleSpacing = (count: number): number[] => {
  const n = Math.max(count, 1);
  return Array.from({ length: n }, (_, i) => ((i + 1) / (n + 1)) * 100);
};

export interface ElbowGeometry {
  colX: number;
  rail1Y: number;
  rail2Y: number;
  path: string;
}

export const computeElbowGeometry = (
  sourceX: number,
  sourceY: number,
  targetX: number,
  targetY: number,
  waypoints: Array<{ x: number; y: number }> | null | undefined
): ElbowGeometry => {
  const wp0 = waypoints?.[0];
  const wp1 = waypoints?.[1];
  const colX = wp0?.x ?? wp1?.x ?? (sourceX + targetX) / 2;
  const rail1Y = wp0?.y ?? sourceY;
  const rail2Y = wp1?.y ?? targetY;
  return {
    colX,
    rail1Y,
    rail2Y,
    path: `M ${sourceX},${sourceY} L ${sourceX},${rail1Y} L ${colX},${rail1Y} L ${colX},${rail2Y} L ${targetX},${rail2Y} L ${targetX},${targetY}`,
  };
};

export type ElbowSegmentRole = "rail1" | "col" | "rail2";

const distanceToSegment = (px: number, py: number, x1: number, y1: number, x2: number, y2: number): number => {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const lengthSq = dx * dx + dy * dy;
  const t = lengthSq === 0 ? 0 : Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / lengthSq));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
};

export const closestElbowSegment = (
  px: number,
  py: number,
  sourceX: number,
  targetX: number,
  geometry: ElbowGeometry
): ElbowSegmentRole => {
  const { colX, rail1Y, rail2Y } = geometry;
  const dRail1 = distanceToSegment(px, py, sourceX, rail1Y, colX, rail1Y);
  const dCol = distanceToSegment(px, py, colX, rail1Y, colX, rail2Y);
  const dRail2 = distanceToSegment(px, py, colX, rail2Y, targetX, rail2Y);
  if (dCol <= dRail1 && dCol <= dRail2) return "col";
  return dRail1 <= dRail2 ? "rail1" : "rail2";
};

export const nextElbowWaypoints = (
  role: ElbowSegmentRole,
  x: number,
  y: number,
  geometry: ElbowGeometry
): Array<{ x: number; y: number }> => {
  const { colX, rail1Y, rail2Y } = geometry;
  if (role === "col") return [{ x, y: rail1Y }, { x, y: rail2Y }];
  if (role === "rail1") return [{ x: colX, y }, { x: colX, y: rail2Y }];
  return [{ x: colX, y: rail1Y }, { x: colX, y }];
};

const DEFAULT_HTTP_CONFIG: WorkflowHttpConfig = {
  method: "GET", url: "", query_params: [], headers: [], body_type: "none", body: null,
  auth: { type: "none" }, timeout_seconds: 30, outputs: [], allowed_hosts: [],
};

const DEFAULT_INPUT_CONFIG: WorkflowInputConfig = { fields: [] };
const DEFAULT_OUTPUT_CONFIG: WorkflowOutputConfig = { source: "" };
const DEFAULT_SUMMARIZE_CONFIG: WorkflowSummarizeConfig = { instructions: "" };
const DEFAULT_ASK_USER_CONFIG: WorkflowAskUserConfig = { question: "", answer_type: "text", options: null };

const DEFAULT_TRANSFORM_CONFIG: WorkflowTransformConfig = {
  outputs: [{ name: "result", path: "" }],
};

const makeDefaultNode = (
  t: TFunction,
  index: number,
  agents: AgentSetting[],
  ownerSlug: string,
  prevOutputVar?: string,
): WorkflowNode => {
  const agentSlug = agents.find((agent) => agent.slug !== ownerSlug)?.slug ?? "";
  const outputVar = index === 0 ? "result" : `result_${index + 1}`;
  return {
    id: `step_${index + 1}`,
    agent_slug: agentSlug,
    label: t("workflowEditor.stepLabel", { n: index + 1 }),
    instructions:
      index === 0
        ? t("workflowEditor.canvasFirstStepInstructions")
        : t("workflowEditor.canvasNextStepInstructions"),
    inputs:
      index === 0
        ? [
            {
              name: "query",
              source: "input.query",
              description: t("workflowEditor.canvasQueryInputDescription"),
            },
          ]
        : [
            {
              name: "context",
              source: `step_${index}.${prevOutputVar ?? "result"}`,
              description: t("workflowEditor.canvasContextInputDescription"),
            },
          ],
    outputs: [
      {
        name: outputVar,
        description: t("workflowEditor.canvasOutputDescription"),
      },
    ],
    prompt_template: null,
    output_var: outputVar,
    response_format: "text",
    position: createDefaultPosition(index),
  };
};

const makeDefaultToolNode = (t: TFunction, index: number): WorkflowNode => ({
  id: `step_${index + 1}`,
  type: "tool",
  label: t("workflowEditor.nodeTypeTool"),
  tool_slug: "",
  inputs: [{ name: "input", source: "input.query" }],
  outputs: [{ name: "result", description: "" }],
  output_var: "result",
  position: createDefaultPosition(index),
});

const makeDefaultHttpNode = (t: TFunction, index: number): WorkflowNode => ({
  id: `step_${index + 1}`,
  type: "http",
  label: t("workflowEditor.stepLabel", { n: index + 1 }),
  http_config: { ...DEFAULT_HTTP_CONFIG },
  output_var: "output",
  position: createDefaultPosition(index),
});

const makeDefaultTransformNode = (t: TFunction, index: number): WorkflowNode => ({
  id: `step_${index + 1}`,
  type: "transform",
  label: t("workflowEditor.stepLabel", { n: index + 1 }),
  transform_config: { outputs: [{ name: "result", path: "" }] },
  output_var: "result",
  position: createDefaultPosition(index),
});

const makeDefaultSummarizeNode = (t: TFunction, index: number): WorkflowNode => ({
  id: `step_${index + 1}`,
  type: "summarize",
  label: t("workflowEditor.stepLabel", { n: index + 1 }),
  summarize_config: { instructions: "" },
  output_var: "output",
  position: createDefaultPosition(index),
});

const makeDefaultAskUserNode = (t: TFunction, index: number): WorkflowNode => ({
  id: `step_${index + 1}`,
  type: "ask_user",
  label: t("workflowEditor.stepLabel", { n: index + 1 }),
  ask_user_config: { question: "", answer_type: "text", options: null },
  output_var: "output",
  position: createDefaultPosition(index),
});

/** Declared arguments a tool definition advertises via input_schema.fields,
 * used to prefill labeled input rows on a Tool node (e.g. send_email's
 * to/subject/body) instead of the single generic input. */
function toolSchemaInputFields(definition: ToolDefinition | undefined): { name: string; description: string }[] {
  const fields = (definition?.input_schema as { fields?: unknown } | null | undefined)?.fields;
  if (!Array.isArray(fields)) return [];
  return (fields as { name?: unknown; description?: unknown }[])
    .filter((f) => typeof f?.name === "string" && f.name.length > 0)
    .map((f) => ({ name: f.name as string, description: typeof f.description === "string" ? f.description : "" }));
}

export const normalizePosition = (position: WorkflowPosition | null | undefined, index: number): XYPosition => ({
  x: position?.x ?? createDefaultPosition(index).x,
  y: position?.y ?? createDefaultPosition(index).y,
});

export const serializeNode = (node: Node<CanvasNodeData>): WorkflowNode => ({
  id: node.id,
  type: node.data.nodeType,
  agent_slug: node.data.nodeType === "agent" ? node.data.agentSlug : null,
  tool_slug: node.data.nodeType === "tool" ? node.data.toolSlug : null,
  label: node.data.label,
  instructions: node.data.nodeType === "agent" ? node.data.instructions : null,
  inputs: node.data.nodeType === "agent" || node.data.nodeType === "tool" ? node.data.inputs : [],
  outputs: node.data.nodeType === "agent" || node.data.nodeType === "tool" ? node.data.outputs : [],
  prompt_template: null,
  output_var: node.data.outputVar || "output",
  response_format: node.data.nodeType === "agent" ? node.data.responseFormat || "text" : "text",
  http_config: node.data.nodeType === "http" ? node.data.httpConfig : null,
  transform_config: node.data.nodeType === "transform" ? node.data.transformConfig : null,
  input_config: node.data.nodeType === "input" ? node.data.inputConfig : null,
  output_config: node.data.nodeType === "output" ? node.data.outputConfig : null,
  summarize_config: node.data.nodeType === "summarize" ? node.data.summarizeConfig : null,
  ask_user_config: node.data.nodeType === "ask_user" ? node.data.askUserConfig : null,
  position: node.position,
});

export const serializeEdge = (edge: Edge): WorkflowEdge => ({
  id: edge.id,
  source: edge.source,
  target: edge.target,
  condition: (edge.data?.condition as WorkflowCondition | undefined) ?? null,
  waypoints: (edge.data?.waypoints as Array<{ x: number; y: number }> | undefined) ?? null,
});

export const toCanvasNode = (
  node: WorkflowNode,
  index: number,
  availableAgents: AgentSetting[],
  t: TFunction,
): Node<CanvasNodeData> => {
  const outputVar = node.output_var || node.outputs?.[0]?.name || "output";
  const label =
    node.id === "input" ? t("workflowEditor.inputNodeTitle") :
    node.id === "output" ? t("workflowEditor.outputNodeTitle") :
    node.label || availableAgents.find((a) => a.slug === node.agent_slug)?.name || node.agent_slug || node.id;
  return {
    id: node.id,
    type: "workflowStep",
    position: normalizePosition(node.position, index),
    data: {
      nodeType: node.type || "agent",
      label,
      agentSlug: node.agent_slug || "",
      agentName: availableAgents.find((a) => a.slug === node.agent_slug)?.name || node.agent_slug || t("workflowEditor.chooseAgent"),
      toolSlug: node.tool_slug || "",
      toolName: node.tool_slug || "",
      instructions: node.instructions || "",
      inputs: node.inputs || [],
      outputs: node.outputs || [],
      outputVar,
      responseFormat: node.response_format || "text",
      httpConfig: node.http_config || DEFAULT_HTTP_CONFIG,
      transformConfig: node.transform_config || DEFAULT_TRANSFORM_CONFIG,
      inputConfig: node.input_config || DEFAULT_INPUT_CONFIG,
      outputConfig: node.output_config || DEFAULT_OUTPUT_CONFIG,
      summarizeConfig: node.summarize_config || DEFAULT_SUMMARIZE_CONFIG,
      askUserConfig: node.ask_user_config || DEFAULT_ASK_USER_CONFIG,
    },
  } satisfies Node<CanvasNodeData>;
};

export const toCanvasEdge = (
  edge: WorkflowEdge,
  onDelete: (id: string) => void,
  onWaypointChange?: (id: string, points: Array<{ x: number; y: number }> | null) => void,
): Edge => ({
  id: edge.id,
  source: edge.source,
  target: edge.target,
  sourceHandle: edgeHandleId(edge.id, "source"),
  targetHandle: edgeHandleId(edge.id, "target"),
  type: "workflowEdge",
  animated: true,
  markerEnd: { type: MarkerType.ArrowClosed },
  data: { onDelete, condition: edge.condition ?? null, waypoints: edge.waypoints ?? null, onWaypointChange },
});

const statusBadgeStyles: Record<"ok" | "skipped" | "failed", { icon: typeof CheckCircle2; bg: string; ring: string }> = {
  ok: { icon: CheckCircle2, bg: "bg-success", ring: "border-success/60 ring-2 ring-success/20" },
  skipped: { icon: SkipForward, bg: "bg-tertiary", ring: "border-line/60 ring-2 ring-line/30 opacity-70" },
  failed: { icon: XCircle, bg: "bg-danger", ring: "border-danger/60 ring-2 ring-danger/20" },
};

const nodeTypeStyles: Record<"agent" | "tool" | "http" | "transform" | "input" | "output" | "summarize" | "ask_user", { icon: typeof Bot; wrapBg: string; iconColor: string }> = {
  agent: { icon: Bot, wrapBg: "border-brand/20 bg-brand/10", iconColor: "text-brand" },
  tool: { icon: Wrench, wrapBg: "border-success/20 bg-success/10", iconColor: "text-success" },
  http: { icon: Globe, wrapBg: "border-info/20 bg-info/10", iconColor: "text-info" },
  transform: { icon: Shuffle, wrapBg: "border-warning/20 bg-warning/10", iconColor: "text-warning" },
  input: { icon: LogIn, wrapBg: "border-success/20 bg-success/10", iconColor: "text-success" },
  output: { icon: LogOut, wrapBg: "border-success/20 bg-success/10", iconColor: "text-success" },
  summarize: { icon: Sparkles, wrapBg: "border-brand/20 bg-brand/10", iconColor: "text-brand" },
  ask_user: { icon: HelpCircle, wrapBg: "border-info/20 bg-info/10", iconColor: "text-info" },
};

function WorkflowCanvasNode(props: any) {
  const { id, data, selected } = props as { id: string; data: CanvasNodeData; selected?: boolean };
  const { t } = useTranslation("adminAgents");
  const updateNodeInternals = useUpdateNodeInternals();
  const sourceHandleIds = (data.sourceEdgeIds ?? []).join(",");
  const targetHandleIds = (data.targetEdgeIds ?? []).join(",");
  useEffect(() => {
    updateNodeInternals(id);
  }, [id, sourceHandleIds, targetHandleIds, updateNodeInternals]);
  const trace = data.traceStatus ? statusBadgeStyles[data.traceStatus] : null;
  const StatusIcon = trace?.icon;
  const typeStyle = nodeTypeStyles[data.nodeType] || nodeTypeStyles.agent;
  const TypeIcon = typeStyle.icon;
  const subtitle =
    data.nodeType === "http"
      ? `${data.httpConfig.method} ${data.httpConfig.url}`.trim()
      : data.nodeType === "tool"
        ? data.toolName || t("workflowEditor.chooseTool")
        : data.nodeType === "transform"
        ? t("workflowEditor.nodeTypeTransform")
        : data.nodeType === "input"
          ? t("workflowEditor.nodeTypeInput")
          : data.nodeType === "output"
            ? t("workflowEditor.nodeTypeOutput")
            : data.nodeType === "summarize"
              ? t("workflowEditor.nodeTypeSummarize")
              : `@${data.agentSlug || t("workflowEditor.selectAgentSlugPlaceholder")}`;
  return (
    <div
      className={
        "relative w-[300px] rounded-2xl border bg-canvas/95 shadow-xl shadow-black/20 backdrop-blur px-4 py-3 transition " +
        (trace ? trace.ring : selected
          ? "border-brand/60 ring-2 ring-brand/20"
          : "border-line hover:border-line")
      }
    >
      {trace && StatusIcon && (
        <div
          data-testid={`node-status-${id}`}
          className={`absolute -right-2 -top-2 flex h-6 w-6 items-center justify-center rounded-full border-2 border-canvas shadow ${trace.bg}`}
        >
          <StatusIcon className="h-3.5 w-3.5 text-white" />
        </div>
      )}
      {handleSpacing((data.targetEdgeIds ?? []).length).map((top, i) => {
        const handleId = data.targetEdgeIds?.[i] ? edgeHandleId(data.targetEdgeIds[i], "target") : undefined;
        return (
          <Handle
            key={handleId ?? `target-empty-${i}`}
            id={handleId}
            type="target"
            position={Position.Left}
            style={{ top: `${top}%` }}
            className="!h-3 !w-3 !border-2 !border-line !bg-brand"
          />
        );
      })}
      {handleSpacing((data.sourceEdgeIds ?? []).length).map((top, i) => {
        const handleId = data.sourceEdgeIds?.[i] ? edgeHandleId(data.sourceEdgeIds[i], "source") : undefined;
        return (
          <Handle
            key={handleId ?? `source-empty-${i}`}
            id={handleId}
            type="source"
            position={Position.Right}
            style={{ top: `${top}%` }}
            className="!h-3 !w-3 !border-2 !border-line !bg-brand"
          />
        );
      })}

      <div className="flex items-start gap-3">
        <div className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border ${typeStyle.wrapBg}`}>
          <TypeIcon className={`h-5 w-5 ${typeStyle.iconColor}`} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-primary">{data.label}</div>
              <div className="truncate text-[11px] uppercase tracking-wide text-tertiary">
                {subtitle}
              </div>
            </div>
            <ArrowRight className="h-4 w-4 shrink-0 text-tertiary" />
          </div>
        </div>
      </div>

      <div className="mt-3 space-y-3 text-xs">
        {data.nodeType === "agent" ? (
          <>
            <div>
              <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
                {t("workflowEditor.whatItShouldDo")}
              </div>
              <div className="line-clamp-3 rounded-lg border border-line bg-card/70 px-2.5 py-2 text-secondary">
                {data.instructions || t("workflowEditor.describeInSidePanel")}
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
                  {t("workflowEditor.inputsLabel")}
                </div>
                <div className="space-y-1">
                  {data.inputs.length === 0 && (
                    <div className="rounded-md border border-dashed border-line px-2 py-1 text-tertiary">
                      {t("workflowEditor.noInputs")}
                    </div>
                  )}
                  {data.inputs.slice(0, 3).map((input) => (
                    <div key={input.name} className="rounded-md border border-line bg-card px-2 py-1 text-secondary">
                      <span className="font-mono text-[11px] text-brand">{input.name}</span>
                      {input.source ? (
                        <span className="ml-1 text-[10px] text-tertiary">← {input.source}</span>
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>
              <div>
                <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
                  {t("workflowEditor.outputsLabel")}
                </div>
                <div className="space-y-1">
                  {data.outputs.length === 0 && (
                    <div className="rounded-md border border-dashed border-line px-2 py-1 text-tertiary">
                      {t("workflowEditor.noOutputs")}
                    </div>
                  )}
                  {data.outputs.slice(0, 3).map((output) => (
                    <div key={output.name} className="rounded-md border border-line bg-card px-2 py-1 text-secondary">
                      <span className="font-mono text-[11px] text-success">{output.name}</span>
                      {output.description ? (
                        <span className="ml-1 text-[10px] text-tertiary">— {output.description}</span>
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </>
        ) : data.nodeType === "tool" ? (
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">{t("workflowEditor.toolDefinitionLabel")}</div>
            <div className="rounded-md border border-line bg-card px-2 py-1 text-secondary">{data.toolName || t("workflowEditor.chooseTool")}</div>
          </div>
        ) : data.nodeType === "http" ? (
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
              {t("workflowEditor.httpOutputsLabel")}
            </div>
            <div className="space-y-1">
              {data.httpConfig.outputs.length === 0 && (
                <div className="rounded-md border border-dashed border-line px-2 py-1 text-tertiary">
                  {t("workflowEditor.noOutputs")}
                </div>
              )}
              {data.httpConfig.outputs.slice(0, 3).map((output) => (
                <div key={output.name} className="rounded-md border border-line bg-card px-2 py-1 text-secondary">
                  <span className="font-mono text-[11px] text-success">{output.name}</span>
                  <span className="ml-1 text-[10px] text-tertiary">← {output.path}</span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div>
            <div className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-tertiary">
              {t("workflowEditor.transformOutputsLabel")}
            </div>
            <div className="space-y-1">
              {data.transformConfig.outputs.slice(0, 3).map((output) => (
                <div key={output.name} className="rounded-md border border-line bg-card px-2 py-1 text-secondary">
                  <span className="font-mono text-[11px] text-success">{output.name}</span>
                  <span className="ml-1 text-[10px] text-tertiary">← {output.path || "?"}</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {data.outputVar ? (
          <div className="rounded-md border border-brand/20 bg-brand/10 px-2 py-1 text-[11px] text-brand">
            {t("workflowEditor.primaryOutputLabel")} <span className="font-mono">{data.outputVar}</span>
          </div>
        ) : null}
      </div>
    </div>
  );
}


const TEMPLATE_REF_RE = /\{\{\s*([\w]+)(?:\.[\w.]+)?\s*\}\}/g;
const BARE_REF_RE = /\b([A-Za-z_][A-Za-z0-9_]*)\.[A-Za-z0-9_.]+/g;

function addTemplateRefs(text: string | null | undefined, ids: Set<string>) {
  if (!text) return;
  for (const match of text.matchAll(TEMPLATE_REF_RE)) ids.add(match[1]);
}

function addBareRef(text: string | null | undefined, ids: Set<string>) {
  if (!text) return;
  const nodeId = text.split(".", 1)[0];
  if (nodeId) ids.add(nodeId);
}

export function referencedNodeIds(data: CanvasNodeData): Set<string> {
  const ids = new Set<string>();
  if (data.nodeType === "agent" || data.nodeType === "tool") {
    addTemplateRefs(data.instructions, ids);
    data.inputs.forEach((input) => addBareRef(input.source, ids));
  } else if (data.nodeType === "http") {
    addTemplateRefs(data.httpConfig.url, ids);
    addTemplateRefs(data.httpConfig.body, ids);
    data.httpConfig.headers.forEach((kv) => addTemplateRefs(kv.value, ids));
    data.httpConfig.query_params.forEach((kv) => addTemplateRefs(kv.value, ids));
  } else if (data.nodeType === "transform") {
    data.transformConfig.outputs.forEach((out) => {
      for (const match of (out.path || "").matchAll(BARE_REF_RE)) ids.add(match[1]);
    });
  } else if (data.nodeType === "output") {
    addBareRef(data.outputConfig.source, ids);
  } else if (data.nodeType === "summarize") {
    addTemplateRefs(data.summarizeConfig.instructions, ids);
  }
  return ids;
}

function WorkflowCanvasEdge(props: EdgeProps) {
  const { id, sourceX, sourceY, targetX, targetY, markerEnd, style, data } = props;
  const { t } = useTranslation("adminAgents");
  const { screenToFlowPosition } = useReactFlow();
  const [hovered, setHovered] = useState(false);
  const [lineCursor, setLineCursor] = useState<"ns-resize" | "ew-resize" | "grab">("grab");
  const dragRoleRef = useRef<ElbowSegmentRole | null>(null);
  const onDelete = data?.onDelete as ((edgeId: string) => void) | undefined;
  const onWaypointChange = data?.onWaypointChange as
    | ((edgeId: string, points: Array<{ x: number; y: number }> | null) => void)
    | undefined;
  const waypoints = data?.waypoints as Array<{ x: number; y: number }> | null | undefined;
  const condition = data?.condition as WorkflowCondition | null | undefined;
  const targetTraceStatus = data?.targetTraceStatus as "ok" | "skipped" | "failed" | null | undefined;
  const dataCarrying = data?.dataCarrying as boolean | undefined;
  const geometry = computeElbowGeometry(sourceX, sourceY, targetX, targetY, waypoints);
  const edgePath = geometry.path;
  const labelX = geometry.colX;
  const labelY = (geometry.rail1Y + geometry.rail2Y) / 2;
  const handleLinePointerDown = (e: React.PointerEvent) => {
    e.stopPropagation();
    const flowPoint = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    const role = closestElbowSegment(flowPoint.x, flowPoint.y, sourceX, targetX, geometry);
    dragRoleRef.current = role;
    setLineCursor(role === "col" ? "ew-resize" : "ns-resize");
    (e.currentTarget as Element).setPointerCapture(e.pointerId);
  };
  const handleLinePointerMove = (e: React.PointerEvent) => {
    const role = dragRoleRef.current;
    if (!role) return;
    const flowPoint = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    onWaypointChange?.(id, nextElbowWaypoints(role, flowPoint.x, flowPoint.y, geometry));
  };
  const handleLinePointerUp = (e: React.PointerEvent) => {
    dragRoleRef.current = null;
    setLineCursor("grab");
    (e.currentTarget as Element).releasePointerCapture(e.pointerId);
  };
  const orderingOnlyStyle: CSSProperties =
    !condition && dataCarrying === false ? { opacity: 0.4, stroke: "#94a3b8", strokeDasharray: "2 4" } : {};
  const traceEdgeStyle: CSSProperties =
    targetTraceStatus === "ok" ? { stroke: "#4ade80" }
    : targetTraceStatus === "failed" ? { stroke: "#f87171" }
    : targetTraceStatus === "skipped" ? { opacity: 0.35 }
    : {};

  const operatorLabels: Record<string, string> = {
    equals: t("workflowEditor.conditionOperatorEquals"),
    not_equals: t("workflowEditor.conditionOperatorNotEquals"),
    contains: t("workflowEditor.conditionOperatorContains"),
    not_contains: t("workflowEditor.conditionOperatorNotContains"),
    is_empty: t("workflowEditor.conditionOperatorIsEmpty"),
    is_not_empty: t("workflowEditor.conditionOperatorIsNotEmpty"),
  };
  const conditionLabel = condition
    ? `${t("workflowEditor.conditionChipPrefix")} ${operatorLabels[condition.operator]}${condition.value ? ` "${condition.value}"` : ""}`
    : null;

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{ ...style, ...orderingOnlyStyle, ...(condition ? { strokeDasharray: "6 4" } : {}), ...traceEdgeStyle }}
      >
        {!condition && dataCarrying === false && <title>{t("workflowEditor.orderingOnlyEdgeTooltip")}</title>}
      </BaseEdge>
      <path
        d={edgePath}
        fill="none"
        strokeOpacity={0}
        strokeWidth={20}
        data-testid={`edge-${id}`}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onPointerDown={handleLinePointerDown}
        onPointerMove={handleLinePointerMove}
        onPointerUp={handleLinePointerUp}
        onDoubleClick={(e) => {
          e.stopPropagation();
          onWaypointChange?.(id, null);
        }}
        style={{ cursor: lineCursor, touchAction: "none" }}
        className="react-flow__edge-interaction"
      >
        <title>{t("workflowEditor.edgeDragHandleTooltip")}</title>
      </path>
      {conditionLabel && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY - 14}px)`,
            }}
            className="nodrag nopan rounded-full border border-brand/30 bg-brand/10 px-2 py-0.5 text-[10px] font-medium text-brand shadow-sm"
          >
            {conditionLabel}
          </div>
        </EdgeLabelRenderer>
      )}
      {hovered && (
        <EdgeLabelRenderer>
          <button aria-label={t("common:a11y.remove")}
            onMouseEnter={() => setHovered(true)}
            onMouseLeave={() => setHovered(false)}
            onClick={(e) => {
              e.stopPropagation();
              onDelete?.(id);
            }}
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
            }}
            className="nodrag nopan flex h-5 w-5 items-center justify-center rounded-full border border-danger/50 bg-danger-soft text-danger shadow-md transition hover:bg-danger-action hover:text-white"
          >
            <X className="h-3 w-3" />
          </button>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export default function WorkflowDiagramEditor({ workflowKey, agentSlug, agents, workflow, onChange, onTestRun, onTestRunContinue }: Props) {
  const { t } = useTranslation("adminAgents");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [canvasNodes, setCanvasNodes] = useState<Node<CanvasNodeData>[]>([]);
  const [canvasEdges, setCanvasEdges] = useState<Edge[]>([]);
  const [fullscreen, setFullscreen] = useState(false);
  const [mode, setMode] = useState<"edit" | "yaml" | "test">("edit");
  const [yamlText, setYamlText] = useState("");
  const [yamlError, setYamlError] = useState<string | null>(null);
  const [testInputValues, setTestInputValues] = useState<Record<string, string>>({});
  const [testRunning, setTestRunning] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<WorkflowTestRunResult | null>(null);
  const addAnchor = useRef<HTMLButtonElement>(null);
  const [addMenuOpen, setAddMenuOpen] = useState(false);
  const [secrets, setSecrets] = useState<Secret[]>([]);
  const [toolDefinitions, setToolDefinitions] = useState<ToolDefinition[]>([]);
  const [httpTimeoutLimit, setHttpTimeoutLimit] = useState(120);
  const [timeoutRequestOpen, setTimeoutRequestOpen] = useState(false);
  const [requestedTimeout, setRequestedTimeout] = useState(180);
  const [timeoutRequestReason, setTimeoutRequestReason] = useState("");
  const [timeoutRequestBusy, setTimeoutRequestBusy] = useState(false);
  const [timeoutRequestError, setTimeoutRequestError] = useState("");
  const [timeoutRequestSent, setTimeoutRequestSent] = useState(false);
  const workflowRef = useRef(workflow);

  useEffect(() => {
    api.listSecrets().then(setSecrets).catch(() => setSecrets([]));
    api.listToolDefinitions().then(setToolDefinitions).catch(() => setToolDefinitions([]));
    api.getWorkflowHttpPolicy()
      .then((policy) => setHttpTimeoutLimit(policy.max_timeout_seconds))
      .catch(() => setHttpTimeoutLimit(120));
  }, []);

  async function submitTimeoutIncreaseRequest() {
    if (!timeoutRequestReason.trim()) return;
    setTimeoutRequestBusy(true);
    setTimeoutRequestError("");
    try {
      await api.createIssueReport({
        subject: `Workflow HTTP timeout increase request: ${requestedTimeout} seconds`,
        description: [
          "Workflow HTTP timeout increase request",
          `Current tenant limit: ${httpTimeoutLimit} seconds`,
          `Requested tenant limit: ${requestedTimeout} seconds`,
          "", "Why this is needed:", timeoutRequestReason.trim(),
        ].join("\n"),
      });
      setTimeoutRequestSent(true);
      setTimeoutRequestReason("");
    } catch (error) {
      setTimeoutRequestError(error instanceof Error ? error.message : "Could not send the request.");
    } finally {
      setTimeoutRequestBusy(false);
    }
  }

  const removeEdge = useCallback((edgeId: string) => {
    setCanvasEdges((current) => current.filter((e) => e.id !== edgeId));
  }, []);

  const updateEdgeWaypoint = useCallback(
    (edgeId: string, points: Array<{ x: number; y: number }> | null) => {
      setCanvasEdges((current) =>
        current.map((e) => (e.id === edgeId ? { ...e, data: { ...e.data, waypoints: points } } : e))
      );
    },
    []
  );

  useEffect(() => {
    workflowRef.current = workflow;
  }, [workflow]);

  const availableAgents = useMemo(() => agents, [agents]);

  const activeNode = useMemo(
    () => canvasNodes.find((node) => node.id === selectedNodeId) ?? null,
    [canvasNodes, selectedNodeId]
  );

  const activeToolInputFields = useMemo(
    () => (activeNode?.data.nodeType === "tool"
      ? toolSchemaInputFields(toolDefinitions.find((tool) => tool.slug === activeNode.data.toolSlug))
      : []),
    [activeNode, toolDefinitions]
  );

  const activeEdge = useMemo(
    () => canvasEdges.find((edge) => edge.id === selectedEdgeId) ?? null,
    [canvasEdges, selectedEdgeId]
  );

  const updateEdgeCondition = useCallback((edgeId: string, condition: WorkflowCondition | null) => {
    setCanvasEdges((current) =>
      current.map((edge) => (edge.id === edgeId ? { ...edge, data: { ...edge.data, condition } } : edge))
    );
  }, []);

  const switchMode = (next: "edit" | "yaml" | "test") => {
    if (mode === "yaml" && next !== "yaml") {
      // Leaving YAML: apply the edited text back into the canvas state.
      // Blocked while the text doesn't parse -- there is nothing valid to
      // switch the canvas to.
      let graph;
      try {
        graph = yamlToGraph(yamlText);
      } catch (e) {
        setYamlError(e instanceof WorkflowYamlError ? e.message : String(e));
        return;
      }
      const currentWorkflow = workflowRef.current;
      const previousNodes = canvasNodes.map(serializeNode);
      const previousEdges = canvasEdges.map(serializeEdge);
      const mergedNodes = mergeNodePositions(graph.nodes, previousNodes);
      const mergedEdges = mergeEdgeWaypoints(graph.edges, previousEdges);
      const nextCanvasNodes = mergedNodes.map((node, index) => toCanvasNode(node, index, availableAgents, t));
      const nextCanvasEdges = mergedEdges.map((edge) => toCanvasEdge(edge, removeEdge, updateEdgeWaypoint));
      setCanvasNodes(nextCanvasNodes);
      setCanvasEdges(nextCanvasEdges);
      setYamlError(null);
      if (currentWorkflow) {
        onChange({
          ...currentWorkflow,
          definition: { ...currentWorkflow.definition, nodes: mergedNodes, edges: mergedEdges },
        });
      }
    }

    if (next === "yaml" && mode !== "yaml") {
      // Entering YAML: serialize the current canvas state to text.
      setYamlText(
        graphToYaml({
          nodes: canvasNodes.map(serializeNode),
          edges: canvasEdges.map(serializeEdge),
        })
      );
      setYamlError(null);
    }

    setMode(next);
    setSelectedNodeId(null);
    setSelectedEdgeId(null);
    if (next === "edit") {
      setTestResult(null);
      setTestError(null);
    }
  };

  const runTest = async () => {
    setTestRunning(true);
    setTestError(null);
    try {
      const result = await onTestRun(testInputValues);
      setTestResult(result);
    } catch (e: unknown) {
      setTestError((e as Error).message);
    } finally {
      setTestRunning(false);
    }
  };

  const continueTest = async (answer: string) => {
    if (!testResult?.continuation_token || !onTestRunContinue) return;
    setTestRunning(true);
    setTestError(null);
    try {
      const result = await onTestRunContinue(testResult.continuation_token, answer);
      setTestResult(result);
    } catch (e: unknown) {
      setTestError((e as Error).message);
    } finally {
      setTestRunning(false);
    }
  };

  const traceByNodeId = useMemo(() => {
    const map = new Map<string, WorkflowStepTrace>();
    testResult?.steps.forEach((s) => map.set(s.node_id, s));
    return map;
  }, [testResult]);

  const edgeIdsByNode = useMemo(() => {
    const bySource = new Map<string, string[]>();
    const byTarget = new Map<string, string[]>();
    [...canvasEdges].sort((a, b) => a.id.localeCompare(b.id)).forEach((edge) => {
      bySource.set(edge.source, [...(bySource.get(edge.source) ?? []), edge.id]);
      byTarget.set(edge.target, [...(byTarget.get(edge.target) ?? []), edge.id]);
    });
    return { bySource, byTarget };
  }, [canvasEdges]);

  const renderNodes = useMemo(() => {
    return canvasNodes.map((node) => ({
      ...node,
      data: {
        ...node.data,
        sourceEdgeIds: edgeIdsByNode.bySource.get(node.id) ?? [],
        targetEdgeIds: edgeIdsByNode.byTarget.get(node.id) ?? [],
        ...(mode === "test" && testResult ? { traceStatus: traceByNodeId.get(node.id)?.status ?? null } : {}),
      },
    }));
  }, [canvasNodes, edgeIdsByNode, mode, testResult, traceByNodeId]);

  const edgesWithDataCarrying = useMemo(() => {
    const nodeDataById = new Map<string, CanvasNodeData>();
    canvasNodes.forEach((node) => nodeDataById.set(node.id, node.data as CanvasNodeData));
    return canvasEdges.map((edge) => {
      const targetData = nodeDataById.get(edge.target);
      const dataCarrying = targetData ? referencedNodeIds(targetData).has(edge.source) : true;
      return { ...edge, data: { ...edge.data, dataCarrying } };
    });
  }, [canvasNodes, canvasEdges]);

  const renderEdges = useMemo(() => {
    if (mode !== "test" || !testResult) return edgesWithDataCarrying;
    return edgesWithDataCarrying.map((edge) => ({
      ...edge,
      data: { ...edge.data, targetTraceStatus: traceByNodeId.get(edge.target)?.status ?? null },
    }));
  }, [edgesWithDataCarrying, mode, testResult, traceByNodeId]);

  const availableVariablesForActiveNode = useMemo(() => {
    const refs: Array<{ label: string; value: string }> = [
      { label: t("workflowEditor.userInputLabel"), value: "input.query" },
    ];
    if (!activeNode) return refs;

    const levels = computeTopologicalLevels(
      canvasNodes.map((n) => ({ id: n.id })),
      canvasEdges.map((e) => ({ source: e.source, target: e.target })),
    );
    const levelIndex = new Map<string, number>();
    levels.forEach((level, i) => level.forEach((id) => levelIndex.set(id, i)));
    const activeLevel = levelIndex.get(activeNode.id) ?? Infinity;

    canvasNodes.forEach((node) => {
      const nodeLevel = levelIndex.get(node.id) ?? Infinity;
      if (nodeLevel >= activeLevel) return;

      const label = node.data.label || node.id;
      refs.push({ label, value: `${node.id}.${node.data.outputVar || "output"}` });

      const namedOutputs =
        node.data.nodeType === "http" ? node.data.httpConfig.outputs :
        node.data.nodeType === "transform" ? node.data.transformConfig.outputs :
        node.data.nodeType === "agent" && node.data.responseFormat === "json" ? node.data.outputs :
        [];
      namedOutputs.forEach((output) => {
        if (output.name && output.name !== (node.data.outputVar || "output")) {
          refs.push({ label: `${label} — ${output.name}`, value: `${node.id}.${output.name}` });
        }
      });
    });
    return refs;
  }, [canvasNodes, canvasEdges, activeNode, t]);

  const isSourceValid = useCallback(
    (source: string | null | undefined) => {
      if (!source) return true; // unset is not "broken", just incomplete
      return availableVariablesForActiveNode.some((v) => v.value === source);
    },
    [availableVariablesForActiveNode],
  );

  const syncToDraft = useCallback(
    (nextNodes: Node<CanvasNodeData>[], nextEdges: Edge[]) => {
      const currentWorkflow = workflowRef.current;
      if (!currentWorkflow) return;
      const definition: WorkflowDefinition = {
        ...currentWorkflow.definition,
        nodes: nextNodes.map(serializeNode),
        edges: nextEdges.map(serializeEdge),
      };
      onChange({ ...currentWorkflow, definition });
    },
    [onChange]
  );

  useEffect(() => {
    const currentWorkflow = workflowRef.current;
    if (!currentWorkflow) {
      setCanvasNodes([]);
      setCanvasEdges([]);
      setSelectedNodeId(null);
      return;
    }

    const { nodes: migratedNodes, edges: migratedEdges } = synthesizeInputOutputNodes(currentWorkflow.definition);
    if (migratedNodes !== currentWorkflow.definition.nodes) {
      onChange({ ...currentWorkflow, definition: { nodes: migratedNodes, edges: migratedEdges } });
    }

    const nodes = migratedNodes.map((node, index) => toCanvasNode(node, index, availableAgents, t));
    const edges: Edge[] = migratedEdges.map((edge) => toCanvasEdge(edge, removeEdge, updateEdgeWaypoint));

    setCanvasNodes(nodes);
    setCanvasEdges(edges);
    setSelectedNodeId(nodes[0]?.id ?? null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workflowKey, availableAgents, removeEdge, updateEdgeWaypoint]);

  useEffect(() => {
    syncToDraft(canvasNodes, canvasEdges);
  }, [canvasEdges, canvasNodes, syncToDraft]);

  const updateNode = useCallback(
    (nodeId: string, updater: (node: CanvasNodeData) => CanvasNodeData) => {
      setCanvasNodes((current) =>
        current.map((node) =>
          node.id === nodeId ? { ...node, data: updater(node.data as CanvasNodeData) } : node
        )
      );
    },
    []
  );

  const addStep = (nodeType: "agent" | "tool" | "http" | "transform" | "summarize" | "ask_user") => {
    const nextIndex = canvasNodes.length;
    const workNodes = canvasNodes.filter((n) => n.data.nodeType !== "input" && n.data.nodeType !== "output");
    let newNode: WorkflowNode;
    if (nodeType === "tool") {
      newNode = makeDefaultToolNode(t, nextIndex);
    } else if (nodeType === "http") {
      newNode = makeDefaultHttpNode(t, nextIndex);
    } else if (nodeType === "transform") {
      newNode = makeDefaultTransformNode(t, nextIndex);
    } else if (nodeType === "summarize") {
      newNode = makeDefaultSummarizeNode(t, nextIndex);
    } else if (nodeType === "ask_user") {
      newNode = makeDefaultAskUserNode(t, nextIndex);
    } else {
      const previousNode = workNodes[workNodes.length - 1];
      const previousOutputVar = previousNode?.data.outputVar || previousNode?.data.outputs?.[0]?.name || "result";
      newNode = makeDefaultNode(t, nextIndex, agents, agentSlug, previousOutputVar);
    }

    const nextNodes = [
      ...canvasNodes,
      {
        id: newNode.id,
        type: "workflowStep",
        position: normalizePosition(newNode.position, nextIndex),
        data: {
          nodeType,
          label: newNode.label || newNode.id,
          agentSlug: newNode.agent_slug || "",
          agentName: availableAgents.find((a) => a.slug === newNode.agent_slug)?.name || newNode.agent_slug || t("workflowEditor.chooseAgent"),
          toolSlug: newNode.tool_slug || "",
          toolName: newNode.tool_slug || "",
          instructions: newNode.instructions || "",
          inputs: newNode.inputs || [],
          outputs: newNode.outputs || [],
          outputVar: newNode.output_var || "output",
          responseFormat: newNode.response_format || "text",
          httpConfig: newNode.http_config || DEFAULT_HTTP_CONFIG,
          transformConfig: newNode.transform_config || DEFAULT_TRANSFORM_CONFIG,
          inputConfig: DEFAULT_INPUT_CONFIG,
          outputConfig: DEFAULT_OUTPUT_CONFIG,
          summarizeConfig: newNode.summarize_config || DEFAULT_SUMMARIZE_CONFIG,
          askUserConfig: newNode.ask_user_config || DEFAULT_ASK_USER_CONFIG,
        },
      } satisfies Node<CanvasNodeData>,
    ];

    const nextEdges = [...canvasEdges];
    if (workNodes.length > 0) {
      const prev = workNodes[workNodes.length - 1];
      nextEdges.push({
        id: `e_${prev.id}_${newNode.id}`,
        source: prev.id,
        target: newNode.id,
        type: "workflowEdge",
        animated: true,
        markerEnd: { type: MarkerType.ArrowClosed },
        data: { onDelete: removeEdge },
      });
    }

    setCanvasNodes(nextNodes);
    setCanvasEdges(nextEdges);
    setSelectedNodeId(newNode.id);
  };

  const addBranch = () => {
    if (!activeNode) return;
    const branchIndex = canvasNodes.length;
    const sourceOutputVar = activeNode.data.outputVar || activeNode.data.outputs?.[0]?.name || "result";
    const newNode = makeDefaultNode(t, branchIndex, agents, agentSlug, sourceOutputVar);

    // Position the branch node below the selected node with some offset
    const sourcePos = activeNode.position;
    const branchPosition: XYPosition = {
      x: sourcePos.x,
      y: sourcePos.y + 240,
    };

    const nextNodes = [
      ...canvasNodes,
      {
        id: newNode.id,
        type: "workflowStep",
        position: branchPosition,
        data: {
          nodeType: "agent",
          label: newNode.label || newNode.id,
          agentSlug: newNode.agent_slug || "",
          agentName: availableAgents.find((a) => a.slug === newNode.agent_slug)?.name || newNode.agent_slug || t("workflowEditor.chooseAgent"),
          toolSlug: newNode.tool_slug || "",
          toolName: newNode.tool_slug || "",
          instructions: newNode.instructions || "",
          inputs: [
            {
              name: "context",
              source: `${activeNode.id}.${sourceOutputVar}`,
              description: t("workflowEditor.outputFrom", { label: activeNode.data.label || activeNode.id }),
            },
          ],
          outputs: newNode.outputs || [],
          outputVar: newNode.output_var || "output",
          responseFormat: newNode.response_format || "text",
          httpConfig: DEFAULT_HTTP_CONFIG,
          transformConfig: DEFAULT_TRANSFORM_CONFIG,
          inputConfig: DEFAULT_INPUT_CONFIG,
          outputConfig: DEFAULT_OUTPUT_CONFIG,
          summarizeConfig: DEFAULT_SUMMARIZE_CONFIG,
          askUserConfig: DEFAULT_ASK_USER_CONFIG,
        },
      } satisfies Node<CanvasNodeData>,
    ];

    const nextEdges = [
      ...canvasEdges,
      {
        id: `e_${activeNode.id}_${newNode.id}`,
        source: activeNode.id,
        target: newNode.id,
        type: "workflowEdge",
        animated: true,
        markerEnd: { type: MarkerType.ArrowClosed },
        data: { onDelete: removeEdge },
      },
    ];

    setCanvasNodes(nextNodes);
    setCanvasEdges(nextEdges);
    setSelectedNodeId(newNode.id);
  };

  const removeStep = (nodeId: string) => {
    if (nodeId === "input" || nodeId === "output") return;
    const nextNodes = canvasNodes.filter((node) => node.id !== nodeId);
    const nextEdges = canvasEdges.filter((edge) => edge.source !== nodeId && edge.target !== nodeId);
    setCanvasNodes(nextNodes);
    setCanvasEdges(nextEdges);
    setSelectedNodeId((current) => (current === nodeId ? nextNodes[0]?.id ?? null : current));
  };

  const addInput = (nodeId: string) => {
    updateNode(nodeId, (node) => ({
      ...node,
      inputs: [
        ...node.inputs,
        {
          name: `input_${node.inputs.length + 1}`,
          source: node.inputs.length === 0 ? "input.query" : availableVariablesForActiveNode[0]?.value || "input.query",
          description: "",
        },
      ],
    }));
  };

  const addOutput = (nodeId: string) => {
    updateNode(nodeId, (node) => ({
      ...node,
      outputs: [
        ...node.outputs,
        {
          name: `output_${node.outputs.length + 1}`,
          description: "",
        },
      ],
    }));
  };

  const updateInput = (nodeId: string, index: number, patch: Partial<WorkflowInput>) => {
    updateNode(nodeId, (node) => ({
      ...node,
      inputs: node.inputs.map((input, i) => (i === index ? { ...input, ...patch } : input)),
    }));
  };

  const updateOutput = (nodeId: string, index: number, patch: Partial<WorkflowOutput>) => {
    updateNode(nodeId, (node) => ({
      ...node,
      outputs: node.outputs.map((output, i) => (i === index ? { ...output, ...patch } : output)),
    }));
  };

  const removeInput = (nodeId: string, index: number) => {
    updateNode(nodeId, (node) => ({
      ...node,
      inputs: node.inputs.filter((_, i) => i !== index),
    }));
  };

  const removeOutput = (nodeId: string, index: number) => {
    updateNode(nodeId, (node) => ({
      ...node,
      outputs: node.outputs.filter((_, i) => i !== index),
    }));
  };

  const setNodeAgent = (nodeId: string, agentSlugValue: string) => {
    updateNode(nodeId, (node) => ({
      ...node,
      agentSlug: agentSlugValue,
      agentName: availableAgents.find((a) => a.slug === agentSlugValue)?.name || agentSlugValue || t("workflowEditor.chooseAgent"),
    }));

    setCanvasNodes((current) =>
      current.map((node) =>
        node.id === nodeId
          ? {
              ...node,
              data: {
                ...node.data,
                agentSlug: agentSlugValue,
                agentName: availableAgents.find((a) => a.slug === agentSlugValue)?.name || agentSlugValue || t("workflowEditor.chooseAgent"),
              },
            }
          : node
      )
    );
  };

  const onNodesChange = useCallback((changes: NodeChange[]) => {
    setCanvasNodes((current) => applyNodeChanges(changes, current as any) as unknown as Node<CanvasNodeData>[]);
  }, []);

  const onEdgesChange = useCallback((changes: EdgeChange[]) => {
    setCanvasEdges((current) => applyEdgeChanges(changes, current as any) as unknown as Edge[]);
  }, []);

  const onConnect = useCallback((connection: Connection) => {
    const id = `e_${crypto.randomUUID()}`;
    setCanvasEdges((current) =>
      addEdge(
        {
          ...connection,
          id,
          sourceHandle: edgeHandleId(id, "source"),
          targetHandle: edgeHandleId(id, "target"),
          type: "workflowEdge",
          animated: true,
          markerEnd: { type: MarkerType.ArrowClosed },
          data: { onDelete: removeEdge, onWaypointChange: updateEdgeWaypoint },
        },
        current
      )
    );
  }, [updateEdgeWaypoint]);

  // Lets a user drag an existing edge's endpoint onto a different node to
  // rewire it, instead of deleting it and drawing a brand-new one.
  const onReconnect = useCallback((oldEdge: Edge, newConnection: Connection) => {
    setCanvasEdges((current) =>
      reconnectEdge(oldEdge, newConnection, current, { shouldReplaceId: false }).map((edge) =>
        edge.id === oldEdge.id
          ? { ...edge, sourceHandle: edgeHandleId(edge.id, "source"), targetHandle: edgeHandleId(edge.id, "target") }
          : edge
      )
    );
  }, []);

  const nodeTypes = useMemo(() => ({ workflowStep: WorkflowCanvasNode as any }), []);
  const edgeTypes = useMemo(() => ({ workflowEdge: WorkflowCanvasEdge }), []);

  if (!workflow) {
    return (
      <div className="rounded-2xl border border-dashed border-line bg-canvas p-6 text-sm text-tertiary">
        {t("workflowEditor.selectWorkflowPrompt")}
      </div>
    );
  }

  const toggleFullscreen = () => setFullscreen((prev) => !prev);

  const workNodeCount = canvasNodes.filter((n) => n.data.nodeType !== "input" && n.data.nodeType !== "output").length;

  const editorContent = (
    <>
      <div className={fullscreen ? "grid h-full grid-cols-[minmax(0,1fr)_400px] gap-4" : "grid h-full grid-cols-[minmax(0,1fr)_360px] gap-4"}>
        <div className={fullscreen ? "relative h-full overflow-hidden rounded-2xl border border-line bg-canvas" : "relative h-full overflow-hidden rounded-2xl border border-line bg-canvas"}>
        {mode !== "yaml" && (
        <Panel position="top-left" className="pointer-events-none z-10">
          <div className="pointer-events-auto flex items-center gap-2 rounded-xl border border-line bg-canvas/95 px-3 py-2 shadow-lg backdrop-blur">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10 text-brand">
              <WandSparkles className="h-4 w-4" />
            </div>
            <div>
              <div className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.diagramBuilderTitle")}</div>
              <div className="text-[11px] text-tertiary">{t("workflowEditor.diagramBuilderHint")}</div>
            </div>
          </div>
        </Panel>
        )}

        <Panel position="top-right" className="pointer-events-none z-10">
          <div className="pointer-events-auto flex items-center gap-2 rounded-xl border border-line bg-canvas/95 px-2 py-2 shadow-lg backdrop-blur">
            <div className="flex items-center gap-0.5 rounded-lg bg-card p-0.5">
              <button
                onClick={() => switchMode("edit")}
                className={"flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium transition " + (mode === "edit" ? "bg-action text-white" : "text-secondary hover:bg-hover")}
              >
                <Pencil className="h-3.5 w-3.5" />
                {t("workflowEditor.editModeLabel")}
              </button>
              <button
                onClick={() => switchMode("yaml")}
                className={"flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium transition " + (mode === "yaml" ? "bg-action text-white" : "text-secondary hover:bg-hover")}
              >
                <FileCode className="h-3.5 w-3.5" />
                {t("workflowEditor.yamlModeLabel")}
              </button>
              <button
                onClick={() => switchMode("test")}
                className={"flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium transition " + (mode === "test" ? "bg-action text-white" : "text-secondary hover:bg-hover")}
              >
                <Play className="h-3.5 w-3.5" />
                {t("workflowEditor.testModeLabel")}
              </button>
            </div>

            {mode === "edit" && <div className="h-6 w-px bg-line" />}

            {mode === "edit" && (
            <div className="relative">
              <button
                ref={addAnchor} aria-haspopup="menu" aria-expanded={addMenuOpen}
                onClick={() => setAddMenuOpen((open) => !open)}
                disabled={workNodeCount >= MAX_WORKFLOW_NODES}
                title={workNodeCount >= MAX_WORKFLOW_NODES ? t("workflowEditor.nodeCapReached", { max: MAX_WORKFLOW_NODES }) : undefined}
                className="flex items-center gap-1.5 rounded-lg bg-action px-3 py-2 text-xs font-medium text-white transition hover:bg-action-hover disabled:opacity-40 disabled:cursor-not-allowed"
              >
                <Plus className="h-3.5 w-3.5" />
                {t("workflowEditor.addNode")}
              </button>
              {addMenuOpen && (
                <ViewportPopover anchorRef={addAnchor} onClose={() => setAddMenuOpen(false)} role="menu" aria-label={t("workflowEditor.addNode")} width={192} preferAbove className="rounded-lg border border-line bg-popover py-1 shadow-lg">
                  {(["agent", "tool", "http", "transform", "summarize", "ask_user"] as const).map((nodeType) => (
                    <button role="menuitem"
                      key={nodeType}
                      onClick={() => {
                        addStep(nodeType);
                        setAddMenuOpen(false);
                      }}
                      className="block w-full px-3 py-2 text-left text-xs text-secondary hover:bg-hover"
                    >
                      {t(`workflowEditor.nodeType${nodeType.split("_").map((s) => s[0].toUpperCase() + s.slice(1)).join("")}`)}
                    </button>
                  ))}
                </ViewportPopover>
              )}
            </div>
            )}
            {mode === "edit" && (
            <button
              onClick={addBranch}
              disabled={!activeNode || workNodeCount >= MAX_WORKFLOW_NODES}
              title={workNodeCount >= MAX_WORKFLOW_NODES ? t("workflowEditor.nodeCapReached", { max: MAX_WORKFLOW_NODES }) : undefined}
              className="flex items-center gap-1.5 rounded-lg border border-line bg-card px-3 py-2 text-xs font-medium text-secondary transition hover:bg-hover disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Plus className="h-3.5 w-3.5" />
              {t("workflowEditor.branch")}
            </button>
            )}
            {mode === "edit" && (
            <button
              onClick={() => {
                if (canvasNodes.length === 0) return;
                const last = canvasNodes[canvasNodes.length - 1];
                setCanvasNodes((current) =>
                  current.map((node, index) => ({
                    ...node,
                    position: createDefaultPosition(index),
                  }))
                );
                setSelectedNodeId(last.id);
              }}
              className="rounded-lg border border-line bg-card px-3 py-2 text-xs font-medium text-secondary transition hover:bg-hover"
            >
              {t("workflowEditor.reflow")}
            </button>
            )}
            <button aria-label={fullscreen ? t("workflowEditor.exitFullscreen") : t("workflowEditor.openInFullscreen")}
              onClick={toggleFullscreen}
              title={fullscreen ? t("workflowEditor.exitFullscreen") : t("workflowEditor.openInFullscreen")}
              className="rounded-lg border border-line bg-card px-2 py-2 text-xs font-medium text-secondary transition hover:bg-hover"
            >
              {fullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            </button>
          </div>
        </Panel>

        <ReactFlow
          nodes={renderNodes}
          edges={renderEdges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          className="h-full w-full"
          nodesDraggable={mode === "edit"}
          edgesReconnectable={mode === "edit"}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          onReconnect={onReconnect}
          onNodeClick={(_, node) => {
            setSelectedNodeId(node.id);
            setSelectedEdgeId(null);
          }}
          onEdgeClick={(_, edge) => {
            setSelectedEdgeId(edge.id);
            setSelectedNodeId(null);
          }}
          onPaneClick={() => {
            setSelectedNodeId(null);
            setSelectedEdgeId(null);
          }}
          fitView
          fitViewOptions={{ padding: 0.2 }}
          proOptions={{ hideAttribution: true }}
          defaultEdgeOptions={{
            type: "workflowEdge",
            animated: true,
            markerEnd: { type: MarkerType.ArrowClosed },
          }}
        >
          <Background gap={20} size={1} color="#27272a" />
          <Controls
            position="bottom-left"
            className="!bg-card/90 !border-line !shadow-lg"
            style={{}}
          />
          <MiniMap
            nodeColor={(node) => (node.id === selectedNodeId ? "#818cf8" : "#3f3f46")}
            maskColor="rgba(9, 9, 11, 0.6)"
          />
        </ReactFlow>

        {mode === "yaml" && (
          <div className="absolute inset-0 bg-canvas">
            <YamlEditorPanel value={yamlText} onChange={setYamlText} error={yamlError} />
          </div>
        )}

        {mode === "edit" && (
          <div className="absolute bottom-4 right-4 rounded-xl border border-line bg-canvas/95 px-3 py-2 text-xs text-tertiary shadow-lg backdrop-blur">
            {t("workflowEditor.connectArrowsHint")}
          </div>
        )}
        </div>

        {mode !== "yaml" && (
        <aside className="rounded-2xl border border-line bg-canvas p-4 shadow-xl shadow-black/20 overflow-y-auto min-h-0">
        <div className="flex items-start justify-between gap-3 border-b border-line pb-3">
          <div>
            <div className="text-sm font-semibold text-primary">
              {mode === "test" ? t("workflowEditor.testModeLabel") : activeEdge ? t("workflowEditor.selectedEdgeTitle") : t("workflowEditor.selectedNodeTitle")}
            </div>
            <div className="text-xs text-tertiary">
              {mode === "test"
                ? t("workflowEditor.testRunPanelHint")
                : activeEdge
                  ? t("workflowEditor.selectedEdgeHint")
                  : activeNode?.data.nodeType === "http"
                    ? t("workflowEditor.selectedHttpNodeHint")
                    : activeNode?.data.nodeType === "transform"
                      ? t("workflowEditor.selectedTransformNodeHint")
                      : activeNode?.data.nodeType === "input"
                        ? t("workflowEditor.selectedInputNodeHint")
                        : activeNode?.data.nodeType === "output"
                          ? t("workflowEditor.selectedOutputNodeHint")
                          : activeNode?.data.nodeType === "summarize"
                            ? t("workflowEditor.selectedSummarizeNodeHint")
                            : activeNode?.data.nodeType === "ask_user"
                              ? t("workflowEditor.selectedAskUserNodeHint")
                              : t("workflowEditor.selectedNodeHint")}
            </div>
          </div>
          {mode === "edit" && selectedNodeId && !activeEdge && selectedNodeId !== "input" && selectedNodeId !== "output" ? (
            <div className="flex items-center gap-2">
              <button
                onClick={addBranch}
                className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                title={t("workflowEditor.addBranchTooltip")}
              >
                <Plus className="h-3.5 w-3.5" />
                {t("workflowEditor.branch")}
              </button>
              <button aria-label={t("workflowEditor.deleteNodeTooltip")}
                onClick={() => removeStep(selectedNodeId)}
                className="rounded-lg border border-line p-2 text-secondary transition hover:border-danger/30 hover:bg-danger-soft hover:text-danger"
                title={t("workflowEditor.deleteNodeTooltip")}
              >
                <Trash2 className="h-4 w-4" />
              </button>
            </div>
          ) : null}
        </div>

        {mode === "test" ? (
          <div className="mt-4 space-y-4">
            {!testResult ? (
              <>
                <div className="rounded-xl border border-line bg-card p-3">
                  <div className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.testRunInputsTitle")}</div>
                  <div className="mt-2 space-y-2">
                    {(canvasNodes.find((n) => n.id === "input")?.data.inputConfig.fields ?? []).map((entry) => (
                      <label key={entry.name} className="block">
                        <span className="text-[11px] font-medium text-secondary">{entry.name}</span>
                        {entry.description && (
                          <p className="text-[11px] text-tertiary">{entry.description}</p>
                        )}
                        <input
                          aria-label={entry.name}
                          value={testInputValues[entry.name] ?? ""}
                          onChange={(e) => setTestInputValues((prev) => ({ ...prev, [entry.name]: e.target.value }))}
                          className="mt-1 w-full rounded-md border border-line bg-canvas px-2 py-1.5 text-sm text-primary outline-none"
                        />
                      </label>
                    ))}
                  </div>
                </div>

                {testError && (
                  <div className="rounded-xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger">
                    {testError}
                  </div>
                )}

                <button
                  onClick={runTest}
                  disabled={testRunning}
                  className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-action px-4 py-2 text-sm font-medium text-white transition hover:bg-action-hover disabled:opacity-50"
                >
                  {testRunning ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
                  {testRunning ? t("workflowEditor.testRunning") : t("workflowEditor.testRunButton")}
                </button>
              </>
            ) : testResult.status === "paused" && testResult.pending_question ? (
              <>
                {testResult.steps.length > 0 && (
                  <div className="space-y-2">
                    {testResult.steps.map((s) => (
                      <WorkflowStepTraceCard key={s.node_id} step={s} />
                    ))}
                  </div>
                )}
                <AskUserCard
                  question={testResult.pending_question.question}
                  answerType={testResult.pending_question.answer_type}
                  options={testResult.pending_question.options ?? null}
                  answer={null}
                  disabled={testRunning}
                  onSubmit={continueTest}
                />
              </>
            ) : (
              <>
                <div className="rounded-xl border border-brand/20 bg-brand/10 p-3">
                  <div className="text-xs font-semibold uppercase tracking-wide text-brand">{t("workflowEditor.testRunFinalOutputLabel")}</div>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-primary">{testResult.output}</p>
                </div>

                {activeNode && traceByNodeId.get(activeNode.id) ? (
                  <WorkflowStepTraceCard step={traceByNodeId.get(activeNode.id)!} />
                ) : (
                  <p className="text-xs text-tertiary">{t("workflowEditor.testRunClickNodeHint")}</p>
                )}
              </>
            )}
          </div>
        ) : activeEdge ? (
          <div className="mt-4 space-y-4">
            <div className="rounded-xl border border-line bg-card p-3">
              <div className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.conditionSectionTitle")}</div>
              <p className="mt-1 text-[11px] text-tertiary">{t("workflowEditor.conditionSectionHint")}</p>

              <label className="mt-3 flex items-center gap-2 text-xs text-secondary">
                <input
                  type="checkbox"
                  checked={!!activeEdge.data?.condition}
                  aria-label={t("workflowEditor.conditionEnableToggle")}
                  onChange={(e) => {
                    if (e.target.checked) {
                      const sourceNode = canvasNodes.find((n) => n.id === activeEdge.source);
                      updateEdgeCondition(activeEdge.id, {
                        output: sourceNode?.data.outputVar || "output",
                        operator: "contains",
                        value: "",
                      });
                    } else {
                      updateEdgeCondition(activeEdge.id, null);
                    }
                  }}
                />
                {t("workflowEditor.conditionEnableToggle")}
              </label>

              {!!activeEdge.data?.condition && (
                <div className="mt-3 space-y-2">
                  {(() => {
                    const condition = activeEdge.data!.condition as WorkflowCondition;
                    const sourceNode = canvasNodes.find((n) => n.id === activeEdge.source);
                    const outputOptions = [
                      sourceNode?.data.outputVar || "output",
                      ...(sourceNode?.data.outputs.map((o) => o.name) || []),
                    ].filter((v, i, arr) => arr.indexOf(v) === i);

                    return (
                      <>
                        <label className="block">
                          <span className="text-[11px] font-medium text-secondary">{t("workflowEditor.conditionOutputField")}</span>
                          <select
                            value={condition.output}
                            onChange={(e) => updateEdgeCondition(activeEdge.id, { ...condition, output: e.target.value })}
                            className="mt-1 w-full rounded-md border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                          >
                            {outputOptions.map((name) => (
                              <option key={name} value={name}>{name}</option>
                            ))}
                          </select>
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-medium text-secondary">{t("workflowEditor.conditionOperatorField")}</span>
                          <select
                            value={condition.operator}
                            onChange={(e) => updateEdgeCondition(activeEdge.id, { ...condition, operator: e.target.value as WorkflowCondition["operator"] })}
                            className="mt-1 w-full rounded-md border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                          >
                            <option value="equals">{t("workflowEditor.conditionOperatorEquals")}</option>
                            <option value="not_equals">{t("workflowEditor.conditionOperatorNotEquals")}</option>
                            <option value="contains">{t("workflowEditor.conditionOperatorContains")}</option>
                            <option value="not_contains">{t("workflowEditor.conditionOperatorNotContains")}</option>
                            <option value="is_empty">{t("workflowEditor.conditionOperatorIsEmpty")}</option>
                            <option value="is_not_empty">{t("workflowEditor.conditionOperatorIsNotEmpty")}</option>
                          </select>
                        </label>
                        {condition.operator !== "is_empty" && condition.operator !== "is_not_empty" && (
                          <label className="block">
                            <span className="text-[11px] font-medium text-secondary">{t("workflowEditor.conditionValueField")}</span>
                            <input
                              aria-label={t("workflowEditor.conditionValueField")}
                              value={condition.value || ""}
                              onChange={(e) => updateEdgeCondition(activeEdge.id, { ...condition, value: e.target.value })}
                              className="mt-1 w-full rounded-md border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                            />
                          </label>
                        )}
                      </>
                    );
                  })()}
                </div>
              )}
            </div>
          </div>
        ) : !activeNode ? (
          <div className="flex h-full flex-col items-center justify-center py-16 text-center text-tertiary">
            <AlertCircle className="mb-3 h-8 w-8 text-tertiary" />
            <p className="text-sm">{t("workflowEditor.clickNodeHint")}</p>
          </div>
        ) : activeNode.data.nodeType === "input" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.inputSchemaLabel")}</span>
              <button
                onClick={() =>
                  updateNode(activeNode.id, (node) => ({
                    ...node,
                    inputConfig: {
                      fields: [...node.inputConfig.fields, { name: "", description: "" }],
                    },
                  }))
                }
                className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
              >
                <Plus className="h-3 w-3" />
                {t("workflowEditor.add")}
              </button>
            </div>
            <div className="space-y-2">
              {activeNode.data.inputConfig.fields.map((entry, index) => (
                <div key={index} className="flex gap-2">
                  <input
                    value={entry.name}
                    onChange={(e) =>
                      updateNode(activeNode.id, (node) => ({
                        ...node,
                        inputConfig: {
                          fields: node.inputConfig.fields.map((f, i) => (i === index ? { ...f, name: e.target.value } : f)),
                        },
                      }))
                    }
                    placeholder={t("workflowEditor.inputSchemaNamePlaceholder")}
                    className="w-1/3 rounded-lg border border-line bg-card px-2 py-1.5 text-xs text-primary outline-none"
                  />
                  <input
                    value={entry.description || ""}
                    onChange={(e) =>
                      updateNode(activeNode.id, (node) => ({
                        ...node,
                        inputConfig: {
                          fields: node.inputConfig.fields.map((f, i) => (i === index ? { ...f, description: e.target.value } : f)),
                        },
                      }))
                    }
                    placeholder={t("workflowEditor.inputSchemaDescriptionPlaceholder")}
                    className="flex-1 rounded-lg border border-line bg-card px-2 py-1.5 text-xs text-primary outline-none"
                  />
                  <button aria-label={t("common:a11y.remove")}
                    onClick={() =>
                      updateNode(activeNode.id, (node) => ({
                        ...node,
                        inputConfig: { fields: node.inputConfig.fields.filter((_, i) => i !== index) },
                      }))
                    }
                    className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        ) : activeNode.data.nodeType === "output" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.outputSourceLabel")}</span>
              <p className="text-[11px] text-tertiary mb-1">{t("workflowEditor.outputSourceHint")}</p>
              <select
                aria-label={t("workflowEditor.outputSourceLabel")}
                value={activeNode.data.outputConfig.source}
                onChange={(e) =>
                  updateNode(activeNode.id, (node) => ({
                    ...node,
                    outputConfig: { source: e.target.value },
                  }))
                }
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="">{t("workflowEditor.outputSourcePlaceholder")}</option>
                {availableVariablesForActiveNode.map((v) => (
                  <option key={v.value} value={v.value}>{v.label} ({v.value})</option>
                ))}
              </select>
            </label>
          </div>
        ) : activeNode.data.nodeType === "summarize" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.summarizeInstructionsLabel")}</span>
              <p className="text-[11px] text-tertiary mb-1">{t("workflowEditor.summarizeInstructionsHint")}</p>
              <textarea
                aria-label={t("workflowEditor.summarizeInstructionsLabel")}
                value={activeNode.data.summarizeConfig.instructions}
                onChange={(e) =>
                  updateNode(activeNode.id, (node) => ({
                    ...node,
                    summarizeConfig: { instructions: e.target.value },
                  }))
                }
                rows={6}
                className="mt-1 w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
              <p className="mt-2 text-[11px] text-tertiary">
                {t("workflowEditor.transformAvailableVarsHint")}: {availableVariablesForActiveNode.map((v) => v.value).join(", ")}
              </p>
            </label>
          </div>
        ) : activeNode.data.nodeType === "tool" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.toolDefinitionLabel")}</span>
              <select
                aria-label={t("workflowEditor.toolDefinitionLabel")}
                value={activeNode.data.toolSlug}
                onChange={(e) => {
                  const definition = toolDefinitions.find((item) => item.slug === e.target.value);
                  const schemaFields = toolSchemaInputFields(definition);
                  updateNode(activeNode.id, (node) => ({
                    ...node,
                    toolSlug: definition?.slug || "",
                    toolName: definition?.name || "",
                    label: definition?.name || t("workflowEditor.nodeTypeTool"),
                    inputs: definition?.handler_key === "snowflake_query"
                      ? [{ name: "sql", source: "input.query", description: "" }]
                      : schemaFields.length
                        ? schemaFields.map((field) => ({ name: field.name, source: "", description: field.description }))
                        : node.inputs,
                  }));
                }}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="">{t("workflowEditor.chooseTool")}</option>
                {toolDefinitions.filter((tool) => tool.is_enabled).map((tool) => (
                  <option key={tool.id} value={tool.slug}>{tool.name}</option>
                ))}
              </select>
            </label>
            {activeNode.data.toolSlug && (
              <div className="rounded-xl border border-line bg-card p-3 text-xs text-secondary">
                {toolDefinitions.find((tool) => tool.slug === activeNode.data.toolSlug)?.description}
              </div>
            )}
            {activeToolInputFields.length > 0 ? (
              <div className="space-y-3">
                <p className="text-xs text-tertiary">{t("workflowEditor.toolInputValueHint")}</p>
                {activeToolInputFields.map((field) => {
                  const index = activeNode.data.inputs.findIndex((item) => item.name === field.name);
                  const source = activeNode.data.inputs[index]?.source || "";
                  const brokenRef = /^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$/.test(source) && !isSourceValid(source);
                  return (
                    <label key={field.name} className="block">
                      <span className="text-xs font-medium text-secondary">
                        {field.name}
                        {field.description ? <span className="ml-1 font-normal text-tertiary">· {field.description}</span> : null}
                      </span>
                      <input
                        list={`tool-args-${activeNode.id}`}
                        aria-label={field.name}
                        value={source}
                        onChange={(e) => updateNode(activeNode.id, (node) => ({
                          ...node,
                          inputs: index >= 0
                            ? node.inputs.map((item, i) => (i === index ? { ...item, source: e.target.value } : item))
                            : [...node.inputs, { name: field.name, source: e.target.value, description: field.description }],
                        }))}
                        placeholder={t("workflowEditor.toolInputValuePlaceholder")}
                        className={
                          "mt-1 w-full rounded-lg border px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50 " +
                          (brokenRef ? "border-danger/50 bg-danger-soft" : "border-line bg-card")
                        }
                      />
                    </label>
                  );
                })}
                <datalist id={`tool-args-${activeNode.id}`}>
                  {availableVariablesForActiveNode.map((variable) => <option key={variable.value} value={variable.value}>{variable.label}</option>)}
                </datalist>
              </div>
            ) : (
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.toolInputSourceLabel")}</span>
              <select
                aria-label={t("workflowEditor.toolInputSourceLabel")}
                value={activeNode.data.inputs[0]?.source || ""}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, inputs: [{ ...(node.inputs[0] || { name: "input" }), source: e.target.value }] }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="">{t("workflowEditor.toolInputSourcePlaceholder")}</option>
                {availableVariablesForActiveNode.map((variable) => <option key={variable.value} value={variable.value}>{variable.label} ({variable.value})</option>)}
              </select>
            </label>
            )}
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.nodeOutputVariableLabel")}</span>
              <input
                value={activeNode.data.outputVar}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, outputVar: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>
          </div>
        ) : activeNode.data.nodeType === "http" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.nodeLabelField")}</span>
              <input
                value={activeNode.data.label}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, label: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpMethodLabel")}</span>
              <select
                value={activeNode.data.httpConfig.method}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node, httpConfig: { ...node.httpConfig, method: e.target.value as WorkflowHttpConfig["method"] },
                }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
                <option value="PUT">PUT</option>
                <option value="PATCH">PATCH</option>
                <option value="DELETE">DELETE</option>
              </select>
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpUrlLabel")}</span>
              <input
                value={activeNode.data.httpConfig.url}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node, httpConfig: { ...node.httpConfig, url: e.target.value },
                }))}
                placeholder="https://api.example.com/{{input.id}}"
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">Allowed hosts (optional)</span>
              <input
                value={(activeNode.data.httpConfig.allowed_hosts || []).join(", ")}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node,
                  httpConfig: {
                    ...node.httpConfig,
                    allowed_hosts: e.target.value.split(",").map((host) => host.trim()).filter(Boolean),
                  },
                }))}
                placeholder="api.example.com, api.partner.example"
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
              <span className="mt-1 block text-xs text-tertiary">Exact HTTPS hosts only. Required when the URL hostname is templated.</span>
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">Request timeout (seconds)</span>
              <input
                type="number"
                min="0.1"
                max={httpTimeoutLimit}
                step="0.1"
                value={activeNode.data.httpConfig.timeout_seconds ?? 30}
                onChange={(e) => {
                  const parsed = Number.parseFloat(e.target.value);
                  const timeoutSeconds = Number.isFinite(parsed)
                    ? Math.min(httpTimeoutLimit, Math.max(0.1, parsed))
                    : 30;
                  updateNode(activeNode.id, (node) => ({
                    ...node,
                    httpConfig: { ...node.httpConfig, timeout_seconds: timeoutSeconds },
                  }));
                }}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
              <span className="mt-1 block text-xs text-tertiary">Current tenant limit: {httpTimeoutLimit} seconds. This protects your workflow workers from a stalled external API.</span>
              <button
                type="button"
                onClick={() => {
                  setRequestedTimeout(Math.min(600, Math.max(httpTimeoutLimit + 60, 180)));
                  setTimeoutRequestError("");
                  setTimeoutRequestSent(false);
                  setTimeoutRequestOpen(true);
                }}
                className="mt-2 text-xs font-medium text-brand hover:underline"
              >
                Need more time? Request a higher tenant limit
              </button>
            </label>

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.httpHeadersLabel")}</span>
                <button
                  onClick={() => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, headers: [...node.httpConfig.headers, { name: "", value: "" }] },
                  }))}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.add")}
                </button>
              </div>
              <div className="mt-2 space-y-2">
                {activeNode.data.httpConfig.headers.map((header, index) => (
                  <div key={index} className="flex gap-2">
                    <input
                      value={header.name}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        httpConfig: {
                          ...node.httpConfig,
                          headers: node.httpConfig.headers.map((h, i) => (i === index ? { ...h, name: e.target.value } : h)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <input
                      value={header.value}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        httpConfig: {
                          ...node.httpConfig,
                          headers: node.httpConfig.headers.map((h, i) => (i === index ? { ...h, value: e.target.value } : h)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <button aria-label={t("common:a11y.remove")}
                      onClick={() => updateNode(activeNode.id, (node) => ({
                        ...node, httpConfig: { ...node.httpConfig, headers: node.httpConfig.headers.filter((_, i) => i !== index) },
                      }))}
                      className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.httpQueryParamsLabel")}</span>
                <button
                  onClick={() => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, query_params: [...node.httpConfig.query_params, { name: "", value: "" }] },
                  }))}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.add")}
                </button>
              </div>
              <div className="mt-2 space-y-2">
                {activeNode.data.httpConfig.query_params.map((param, index) => (
                  <div key={index} className="flex gap-2">
                    <input
                      value={param.name}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        httpConfig: {
                          ...node.httpConfig,
                          query_params: node.httpConfig.query_params.map((p, i) => (i === index ? { ...p, name: e.target.value } : p)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <input
                      value={param.value}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        httpConfig: {
                          ...node.httpConfig,
                          query_params: node.httpConfig.query_params.map((p, i) => (i === index ? { ...p, value: e.target.value } : p)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <button aria-label={t("common:a11y.remove")}
                      onClick={() => updateNode(activeNode.id, (node) => ({
                        ...node, httpConfig: { ...node.httpConfig, query_params: node.httpConfig.query_params.filter((_, i) => i !== index) },
                      }))}
                      className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpBodyTypeLabel")}</span>
              <select
                value={activeNode.data.httpConfig.body_type}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node, httpConfig: { ...node.httpConfig, body_type: e.target.value as WorkflowHttpConfig["body_type"] },
                }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="none">{t("workflowEditor.httpBodyTypeNone")}</option>
                <option value="json">{t("workflowEditor.httpBodyTypeJson")}</option>
                <option value="text">{t("workflowEditor.httpBodyTypeText")}</option>
              </select>
            </label>

            {activeNode.data.httpConfig.body_type !== "none" && (
              <label className="block">
                <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpBodyLabel")}</span>
                <textarea
                  value={activeNode.data.httpConfig.body ?? ""}
                  onChange={(e) => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, body: e.target.value },
                  }))}
                  rows={4}
                  className="mt-1 w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
                />
              </label>
            )}

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpAuthTypeLabel")}</span>
              <select
                value={activeNode.data.httpConfig.auth.type}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node, httpConfig: { ...node.httpConfig, auth: { ...node.httpConfig.auth, type: e.target.value as WorkflowHttpAuth["type"] } },
                }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="none">{t("workflowEditor.httpAuthTypeNone")}</option>
                <option value="api_key_header">{t("workflowEditor.httpAuthTypeApiKeyHeader")}</option>
                <option value="api_key_query">{t("workflowEditor.httpAuthTypeApiKeyQuery")}</option>
                <option value="bearer">{t("workflowEditor.httpAuthTypeBearer")}</option>
                <option value="basic">{t("workflowEditor.httpAuthTypeBasic")}</option>
              </select>
            </label>

            {activeNode.data.httpConfig.auth.type !== "none" && (
              <label className="block">
                <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpAuthSecretLabel")}</span>
                <select
                  value={activeNode.data.httpConfig.auth.secret_slug ?? ""}
                  onChange={(e) => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, auth: { ...node.httpConfig.auth, secret_slug: e.target.value } },
                  }))}
                  className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
                >
                  <option value="" disabled>{t("workflowEditor.httpAuthSecretPlaceholder")}</option>
                  {secrets.map((s) => (
                    <option key={s.slug} value={s.slug}>{s.name}</option>
                  ))}
                </select>
              </label>
            )}

            {activeNode.data.httpConfig.auth.type === "api_key_header" && (
              <label className="block">
                <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpAuthHeaderNameLabel")}</span>
                <input
                  value={activeNode.data.httpConfig.auth.header_name ?? ""}
                  onChange={(e) => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, auth: { ...node.httpConfig.auth, header_name: e.target.value } },
                  }))}
                  className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
                />
              </label>
            )}

            {activeNode.data.httpConfig.auth.type === "api_key_query" && (
              <label className="block">
                <span className="text-xs font-medium text-secondary">{t("workflowEditor.httpAuthParamNameLabel")}</span>
                <input
                  value={activeNode.data.httpConfig.auth.param_name ?? ""}
                  onChange={(e) => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, auth: { ...node.httpConfig.auth, param_name: e.target.value } },
                  }))}
                  className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
                />
              </label>
            )}

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.httpOutputsLabel")}</span>
                <button
                  onClick={() => updateNode(activeNode.id, (node) => ({
                    ...node, httpConfig: { ...node.httpConfig, outputs: [...node.httpConfig.outputs, { name: "", path: "" }] },
                  }))}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.add")}
                </button>
              </div>
              <div className="mt-2 space-y-2">
                {activeNode.data.httpConfig.outputs.map((output, index) => (
                  <div key={index} className="flex gap-2">
                    <input
                      value={output.name}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        httpConfig: {
                          ...node.httpConfig,
                          outputs: node.httpConfig.outputs.map((o, i) => (i === index ? { ...o, name: e.target.value } : o)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <input
                      placeholder={t("workflowEditor.httpOutputPathPlaceholder")}
                      value={output.path}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        httpConfig: {
                          ...node.httpConfig,
                          outputs: node.httpConfig.outputs.map((o, i) => (i === index ? { ...o, path: e.target.value } : o)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <button aria-label={t("common:a11y.remove")}
                      onClick={() => updateNode(activeNode.id, (node) => ({
                        ...node, httpConfig: { ...node.httpConfig, outputs: node.httpConfig.outputs.filter((_, i) => i !== index) },
                      }))}
                      className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          </div>
        ) : activeNode.data.nodeType === "transform" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.nodeLabelField")}</span>
              <input
                value={activeNode.data.label}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, label: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.transformOutputsLabel")}</span>
                <button
                  onClick={() => updateNode(activeNode.id, (node) => ({
                    ...node,
                    transformConfig: {
                      outputs: [...node.transformConfig.outputs, { name: `output_${node.transformConfig.outputs.length + 1}`, path: "" }],
                    },
                  }))}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.transformAddOutput")}
                </button>
              </div>
              <div className="mt-2 space-y-2">
                {activeNode.data.transformConfig.outputs.map((output, index) => (
                  <div key={index} className="flex gap-2">
                    <input
                      value={output.name}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        transformConfig: {
                          outputs: node.transformConfig.outputs.map((o, i) => (i === index ? { ...o, name: e.target.value } : o)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <input
                      placeholder={t("workflowEditor.transformOutputPathPlaceholder")}
                      value={output.path}
                      onChange={(e) => updateNode(activeNode.id, (node) => ({
                        ...node,
                        transformConfig: {
                          outputs: node.transformConfig.outputs.map((o, i) => (i === index ? { ...o, path: e.target.value } : o)),
                        },
                      }))}
                      className="w-1/2 rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                    />
                    <button aria-label={t("common:a11y.remove")}
                      onClick={() => updateNode(activeNode.id, (node) => ({
                        ...node,
                        transformConfig: { outputs: node.transformConfig.outputs.filter((_, i) => i !== index) },
                      }))}
                      className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
              <div className="mt-2 text-[11px] text-tertiary">
                {t("workflowEditor.transformAvailableVarsHint")}: {availableVariablesForActiveNode.map((v) => v.value).join(", ")}
              </div>
            </div>
          </div>
        ) : activeNode.data.nodeType === "ask_user" ? (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.nodeLabelField")}</span>
              <input
                value={activeNode.data.label}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, label: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.askUserQuestionLabel")}</span>
              <textarea
                aria-label={t("workflowEditor.askUserQuestionLabel")}
                value={activeNode.data.askUserConfig.question}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node, askUserConfig: { ...node.askUserConfig, question: e.target.value },
                }))}
                rows={3}
                className="mt-1 w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.askUserAnswerTypeLabel")}</span>
              <select
                aria-label={t("workflowEditor.askUserAnswerTypeLabel")}
                value={activeNode.data.askUserConfig.answer_type}
                onChange={(e) => updateNode(activeNode.id, (node) => ({
                  ...node,
                  askUserConfig: {
                    ...node.askUserConfig,
                    answer_type: e.target.value as "text" | "options",
                    options: e.target.value === "options" ? (node.askUserConfig.options ?? []) : null,
                  },
                }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="text">{t("workflowEditor.askUserAnswerTypeText")}</option>
                <option value="options">{t("workflowEditor.askUserAnswerTypeOptions")}</option>
              </select>
            </label>

            {activeNode.data.askUserConfig.answer_type === "options" && (
              <div className="rounded-xl border border-line bg-card p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.askUserOptionsLabel")}</span>
                  <button
                    onClick={() => updateNode(activeNode.id, (node) => ({
                      ...node,
                      askUserConfig: { ...node.askUserConfig, options: [...(node.askUserConfig.options ?? []), ""] },
                    }))}
                    className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                  >
                    <Plus className="h-3 w-3" />
                    {t("workflowEditor.askUserAddOptionLabel")}
                  </button>
                </div>
                <div className="mt-2 space-y-2">
                  {(activeNode.data.askUserConfig.options ?? []).map((option, index) => (
                    <div key={index} className="flex gap-2">
                      <input
                        value={option}
                        placeholder={t("workflowEditor.askUserOptionPlaceholder")}
                        onChange={(e) => updateNode(activeNode.id, (node) => ({
                          ...node,
                          askUserConfig: {
                            ...node.askUserConfig,
                            options: (node.askUserConfig.options ?? []).map((o, i) => (i === index ? e.target.value : o)),
                          },
                        }))}
                        className="w-full rounded-lg border border-line bg-canvas px-2 py-1.5 text-xs text-primary outline-none"
                      />
                      <button aria-label={t("common:a11y.remove")}
                        onClick={() => updateNode(activeNode.id, (node) => ({
                          ...node,
                          askUserConfig: { ...node.askUserConfig, options: (node.askUserConfig.options ?? []).filter((_, i) => i !== index) },
                        }))}
                        className="shrink-0 rounded-lg border border-line bg-card px-2 text-tertiary transition hover:bg-hover hover:text-danger"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-4 space-y-4 overflow-y-auto pr-1">
            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.nodeLabelField")}</span>
              <input
                value={activeNode.data.label}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, label: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              />
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.agentField")}</span>
              <select
                value={activeNode.data.agentSlug}
                onChange={(e) => setNodeAgent(activeNode.id, e.target.value)}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
              >
                <option value="">{t("workflowEditor.selectAgentOptionPlaceholder")}</option>
                {availableAgents.map((agent) => (
                  <option key={agent.slug} value={agent.slug}>
                    {agent.name || agent.slug}
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.whatShouldAgentDo")}</span>
              <textarea
                value={activeNode.data.instructions}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, instructions: e.target.value }))}
                rows={4}
                className="mt-1 w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
                placeholder={t("workflowEditor.instructionsPlaceholder")}
              />
            </label>

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.inputsLabel")}</div>
                  <div className="text-[11px] text-tertiary">{t("workflowEditor.inputsHint")}</div>
                </div>
                <button
                  onClick={() => addInput(activeNode.id)}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.add")}
                </button>
              </div>
              <div className="mt-3 space-y-2">
                {activeNode.data.inputs.length === 0 && (
                  <div className="rounded-lg border border-dashed border-line px-3 py-2 text-xs text-tertiary">
                    {t("workflowEditor.addInputsHintPrefix")} <span className="font-mono text-brand">query</span>, <span className="font-mono text-brand">context</span>, {t("workflowEditor.addInputsHintOr")} <span className="font-mono text-brand">documents</span>{t("workflowEditor.addInputsHintSuffix")}
                  </div>
                )}
                {activeNode.data.inputs.map((input, index) => (
                  <div key={`${input.name}-${index}`} className="rounded-lg border border-line bg-canvas px-3 py-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="grid flex-1 grid-cols-2 gap-2">
                        <input
                          value={input.name}
                          onChange={(e) => updateInput(activeNode.id, index, { name: e.target.value })}
                          className="rounded-md border border-line bg-card px-2 py-1 text-xs text-primary outline-none"
                          placeholder={t("workflowEditor.fieldNamePlaceholder")}
                        />
                        <select
                          value={input.source || ""}
                          onChange={(e) => updateInput(activeNode.id, index, { source: e.target.value })}
                          className={
                            "rounded-md border px-2 py-1 text-xs text-primary outline-none " +
                            (isSourceValid(input.source)
                              ? "border-line bg-card"
                              : "border-danger/50 bg-danger-soft")
                          }
                        >
                          <option value="">{t("workflowEditor.chooseSourcePlaceholder")}</option>
                          {availableVariablesForActiveNode.map((variable) => (
                            <option key={variable.value} value={variable.value}>
                              {variable.label} — {variable.value}
                            </option>
                          ))}
                          {input.source && !isSourceValid(input.source) && (
                            <option value={input.source}>{input.source} ({t("workflowEditor.invalidSourceOption")})</option>
                          )}
                        </select>
                        <input
                          className="col-span-2 rounded-md border border-line bg-card px-2 py-1 text-xs text-primary outline-none"
                          value={input.description || ""}
                          onChange={(e) => updateInput(activeNode.id, index, { description: e.target.value })}
                          placeholder={t("workflowEditor.descriptionFieldPlaceholder")}
                        />
                        {input.source && !isSourceValid(input.source) && (
                          <p className="col-span-2 text-[11px] text-danger">
                            {t("workflowEditor.invalidSourceHint", { source: input.source })}
                          </p>
                        )}
                      </div>
                      <button aria-label={t("workflowEditor.removeInputTooltip")}
                        onClick={() => removeInput(activeNode.id, index)}
                        className="rounded-md p-1.5 text-tertiary transition hover:bg-danger-soft hover:text-danger"
                        title={t("workflowEditor.removeInputTooltip")}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-line bg-card p-3">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.outputsLabel")}</div>
                  <div className="text-[11px] text-tertiary">{t("workflowEditor.outputsHint")}</div>
                </div>
                <button
                  onClick={() => addOutput(activeNode.id)}
                  className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                >
                  <Plus className="h-3 w-3" />
                  {t("workflowEditor.add")}
                </button>
              </div>

              <label className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-3 py-2">
                <span className="text-xs text-secondary">{t("workflowEditor.responseFormatLabel")}</span>
                <select
                  value={activeNode.data.responseFormat}
                  onChange={(e) =>
                    updateNode(activeNode.id, (node) => ({
                      ...node,
                      responseFormat: e.target.value as "text" | "json",
                    }))
                  }
                  className="rounded-md border border-line bg-card px-2 py-1 text-xs text-primary outline-none"
                >
                  <option value="text">{t("workflowEditor.responseFormatText")}</option>
                  <option value="json">{t("workflowEditor.responseFormatJson")}</option>
                </select>
              </label>
              <p className="mt-1 text-[11px] text-tertiary">
                {activeNode.data.responseFormat === "json"
                  ? t("workflowEditor.responseFormatJsonHint")
                  : t("workflowEditor.responseFormatTextHint")}
              </p>

              <div className="mt-3 space-y-2">
                {activeNode.data.outputs.length === 0 && (
                  <div className="rounded-lg border border-dashed border-line px-3 py-2 text-xs text-tertiary">
                    {t("workflowEditor.addOutputsHintPrefix")} <span className="font-mono text-success">result</span>, <span className="font-mono text-success">summary</span>, {t("workflowEditor.addOutputsHintOr")} <span className="font-mono text-success">citations</span>{t("workflowEditor.addOutputsHintSuffix")}
                  </div>
                )}
                {activeNode.data.outputs.map((output, index) => (
                  <div key={`${output.name}-${index}`} className="rounded-lg border border-line bg-canvas px-3 py-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="grid flex-1 grid-cols-1 gap-2">
                        <input
                          value={output.name}
                          onChange={(e) => updateOutput(activeNode.id, index, { name: e.target.value })}
                          className="rounded-md border border-line bg-card px-2 py-1 text-xs text-primary outline-none"
                          placeholder={t("workflowEditor.fieldNamePlaceholder")}
                        />
                        <input
                          value={output.description || ""}
                          onChange={(e) => updateOutput(activeNode.id, index, { description: e.target.value })}
                          className="rounded-md border border-line bg-card px-2 py-1 text-xs text-primary outline-none"
                          placeholder={t("workflowEditor.descriptionFieldPlaceholder")}
                        />
                        {activeNode.data.responseFormat === "json" && (
                          <input
                            value={output.path || ""}
                            onChange={(e) => updateOutput(activeNode.id, index, { path: e.target.value || null })}
                            className="rounded-md border border-line bg-card px-2 py-1 text-xs text-primary outline-none font-mono"
                            placeholder={t("workflowEditor.outputJsonPathPlaceholder", { name: output.name || "output" })}
                          />
                        )}
                      </div>
                      <button aria-label={t("workflowEditor.removeOutputTooltip")}
                        onClick={() => removeOutput(activeNode.id, index)}
                        className="rounded-md p-1.5 text-tertiary transition hover:bg-danger-soft hover:text-danger"
                        title={t("workflowEditor.removeOutputTooltip")}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <label className="block">
              <span className="text-xs font-medium text-secondary">{t("workflowEditor.primaryOutputVariableLabel")}</span>
              <input
                value={activeNode.data.outputVar}
                onChange={(e) => updateNode(activeNode.id, (node) => ({ ...node, outputVar: e.target.value }))}
                className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50"
                placeholder={t("workflowEditor.primaryOutputVariablePlaceholder")}
              />
            </label>

            {(() => {
              const outgoing = canvasEdges.filter((e) => e.source === activeNode.id);
              if (outgoing.length === 0) return null;
              return (
                <div className="rounded-xl border border-line bg-card p-3">
                  <div className="text-xs font-semibold uppercase tracking-wide text-secondary">{t("workflowEditor.outgoingConnectionsLabel")}</div>
                  <div className="mt-2 space-y-1.5">
                    {outgoing.map((edge) => {
                      const targetNode = canvasNodes.find((n) => n.id === edge.target);
                      const hasCondition = !!edge.data?.condition;
                      return (
                        <button
                          key={edge.id}
                          onClick={() => {
                            setSelectedEdgeId(edge.id);
                            setSelectedNodeId(null);
                          }}
                          className="flex w-full items-center justify-between gap-2 rounded-lg border border-line bg-canvas px-2.5 py-1.5 text-left text-xs text-secondary transition hover:bg-hover"
                        >
                          <span className="truncate">→ {targetNode?.data.label || edge.target}</span>
                          <span className={"shrink-0 rounded-full px-1.5 py-0.5 text-[10px] " + (hasCondition ? "bg-brand/10 text-brand" : "text-tertiary")}>
                            {hasCondition ? t("workflowEditor.conditionSetBadge") : t("workflowEditor.editConditionButton")}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              );
            })()}

            <div className="rounded-xl border border-brand/20 bg-brand/10 p-3 text-xs text-brand">
              <div className="font-semibold text-brand">{t("workflowEditor.promptingTipTitle")}</div>
              <p className="mt-1 text-brand/80">
                {t("workflowEditor.promptingTipBody")}
              </p>
            </div>
          </div>
        )}
        </aside>
        )}
      </div>
      <Modal open={timeoutRequestOpen} onClose={() => setTimeoutRequestOpen(false)} title="Request a higher HTTP timeout" className="max-w-md">
        <div className="space-y-4 p-5 text-sm">
          {timeoutRequestSent ? <>
            <p className="text-secondary">Your request was sent to Sovren. We will review the external API and the reason before approving a higher limit for this tenant.</p>
            <div className="flex justify-end"><Button variant="primary" onClick={() => setTimeoutRequestOpen(false)}>Done</Button></div>
          </> : <>
            <p className="text-secondary">Long requests reserve a workflow worker while they run. Tell us what the external API does and why it needs more than {httpTimeoutLimit} seconds.</p>
            <label className="block"><span className="text-xs font-medium text-secondary">Requested maximum (seconds)</span><input aria-label="Requested timeout seconds" type="number" min={httpTimeoutLimit + 1} max={600} step="1" value={requestedTimeout} onChange={(event) => setRequestedTimeout(Math.min(600, Math.max(httpTimeoutLimit + 1, Number(event.target.value) || httpTimeoutLimit + 1)))} className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50" /></label>
            <label className="block"><span className="text-xs font-medium text-secondary">Why do you need more time?</span><textarea aria-label="Reason for timeout increase" value={timeoutRequestReason} onChange={(event) => setTimeoutRequestReason(event.target.value)} maxLength={2000} rows={4} placeholder="For example: this provider starts a report and returns the completed file after about 3 minutes." className="mt-1 w-full rounded-lg border border-line bg-card px-3 py-2 text-sm text-primary outline-none transition focus:border-brand/50" /></label>
            {timeoutRequestError && <p className="rounded-lg border border-danger/30 bg-danger-soft p-3 text-danger">{timeoutRequestError}</p>}
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => setTimeoutRequestOpen(false)} disabled={timeoutRequestBusy}>Cancel</Button><Button variant="primary" onClick={submitTimeoutIncreaseRequest} disabled={timeoutRequestBusy || !timeoutRequestReason.trim()}>{timeoutRequestBusy ? "Sending…" : "Send request"}</Button></div>
          </>}
        </div>
      </Modal>
    </>
  );

  if (fullscreen) {
    return (
      <ReactFlowProvider>
        <Modal open onClose={toggleFullscreen} ariaLabel={t("workflowEditor.workflowDiagramBuilderTitle")} className="!h-full !max-h-none !max-w-none flex flex-col rounded-none bg-canvas p-4" overlayClassName="!p-0">
          <div className="flex h-full flex-col">
            <div className="mb-2 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand/10 text-brand">
                  <WandSparkles className="h-4 w-4" />
                </div>
                <div>
                  <div className="text-sm font-semibold text-primary">{t("workflowEditor.workflowDiagramBuilderTitle")}</div>
                  <div className="text-[11px] text-tertiary">{t("workflowEditor.fullscreenModeHint")}</div>
                </div>
              </div>
              <button
                onClick={toggleFullscreen}
                className="flex items-center gap-1.5 rounded-lg border border-line bg-card px-3 py-2 text-xs font-medium text-secondary transition hover:bg-hover"
              >
                <Minimize2 className="h-3.5 w-3.5" />
                {t("workflowEditor.exitFullscreen")}
              </button>
            </div>
            <div className="flex-1 min-h-0">
              {editorContent}
            </div>
          </div>
        </Modal>
      </ReactFlowProvider>
    );
  }

  return (
    <ReactFlowProvider>
      {editorContent}
    </ReactFlowProvider>
  );
}
