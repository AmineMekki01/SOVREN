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
  getSmoothStepPath,
  Handle,
  MarkerType,
  MiniMap,
  Node,
  NodeChange,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  type XYPosition,
  type Connection,
} from "@xyflow/react";
import {
  AlertCircle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Loader2,
  Maximize2,
  Minimize2,
  Pencil,
  Play,
  Plus,
  SkipForward,
  Trash2,
  WandSparkles,
  X,
  XCircle,
} from "lucide-react";
import {
  type AgentSetting,
  type AgentWorkflowUpsert,
  type WorkflowCondition,
  type WorkflowDefinition,
  type WorkflowEdge,
  type WorkflowInput,
  type WorkflowNode,
  type WorkflowOutput,
  type WorkflowPosition,
  type WorkflowStepTrace,
  type WorkflowTestRunResult,
} from "@/lib/api";
import "@xyflow/react/dist/style.css";

// The editor's editing state is always a full AgentWorkflowUpsert (see
// AgentWorkflowEditor's EditingDraft) -- never a raw AgentWorkflow, whose
// live definition/name can be null pre-publish -- so the canvas never has
// to handle a workflow with no definition at all.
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
}

type CanvasNodeData = {
  label: string;
  agentSlug: string;
  agentName: string;
  instructions: string;
  inputs: WorkflowInput[];
  outputs: WorkflowOutput[];
  outputVar: string;
  traceStatus?: "ok" | "skipped" | "failed" | null;
} & Record<string, unknown>;

const createDefaultPosition = (index: number): WorkflowPosition => ({
  x: 100 + index * 340,
  y: 120 + (index % 2) * 170,
});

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
    position: createDefaultPosition(index),
  };
};

const normalizePosition = (position: WorkflowPosition | null | undefined, index: number): XYPosition => ({
  x: position?.x ?? createDefaultPosition(index).x,
  y: position?.y ?? createDefaultPosition(index).y,
});

const serializeNode = (node: Node<CanvasNodeData>): WorkflowNode => ({
  id: node.id,
  agent_slug: node.data.agentSlug,
  label: node.data.label,
  instructions: node.data.instructions,
  inputs: node.data.inputs,
  outputs: node.data.outputs,
  prompt_template: null,
  output_var: node.data.outputVar || "output",
  position: node.position,
});

const serializeEdge = (edge: Edge): WorkflowEdge => ({
  id: edge.id,
  source: edge.source,
  target: edge.target,
  condition: (edge.data?.condition as WorkflowCondition | undefined) ?? null,
});

export function computeTopologicalLevels(
  nodes: { id: string }[],
  edges: { source: string; target: string }[],
): string[][] {
  const adj = new Map<string, string[]>();
  const inDegree = new Map<string, number>();
  for (const n of nodes) {
    adj.set(n.id, []);
    inDegree.set(n.id, 0);
  }
  for (const e of edges) {
    if (adj.has(e.source) && inDegree.has(e.target)) {
      adj.get(e.source)!.push(e.target);
      inDegree.set(e.target, (inDegree.get(e.target) ?? 0) + 1);
    }
  }

  const levels: string[][] = [];
  const remaining = new Set(nodes.map((n) => n.id));
  while (remaining.size > 0) {
    const level = [...remaining].filter((id) => (inDegree.get(id) ?? 0) === 0);
    if (level.length === 0) break; // cycle -- editor stays permissive, save-time validation catches it
    levels.push(level);
    for (const id of level) {
      remaining.delete(id);
      for (const next of adj.get(id) ?? []) {
        inDegree.set(next, (inDegree.get(next) ?? 0) - 1);
      }
    }
  }
  return levels;
}

const statusBadgeStyles: Record<"ok" | "skipped" | "failed", { icon: typeof CheckCircle2; bg: string; ring: string }> = {
  ok: { icon: CheckCircle2, bg: "bg-success", ring: "border-success/60 ring-2 ring-success/20" },
  skipped: { icon: SkipForward, bg: "bg-tertiary", ring: "border-line/60 ring-2 ring-line/30 opacity-70" },
  failed: { icon: XCircle, bg: "bg-danger", ring: "border-danger/60 ring-2 ring-danger/20" },
};

function WorkflowCanvasNode(props: any) {
  const { id, data, selected } = props as { id: string; data: CanvasNodeData; selected?: boolean };
  const { t } = useTranslation("adminAgents");
  const trace = data.traceStatus ? statusBadgeStyles[data.traceStatus] : null;
  const StatusIcon = trace?.icon;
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
      <Handle
        type="target"
        position={Position.Left}
        className="!h-3 !w-3 !border-2 !border-line !bg-brand"
      />
      <Handle
        type="source"
        position={Position.Right}
        className="!h-3 !w-3 !border-2 !border-line !bg-brand"
      />

      <div className="flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-brand/20 bg-brand/10">
          <Bot className="h-5 w-5 text-brand" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <div className="truncate text-sm font-semibold text-primary">{data.label}</div>
              <div className="truncate text-[11px] uppercase tracking-wide text-tertiary">
                @{data.agentSlug || t("workflowEditor.selectAgentSlugPlaceholder")}
              </div>
            </div>
            <ArrowRight className="h-4 w-4 shrink-0 text-tertiary" />
          </div>
        </div>
      </div>

      <div className="mt-3 space-y-3 text-xs">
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

        {data.outputVar ? (
          <div className="rounded-md border border-brand/20 bg-brand/10 px-2 py-1 text-[11px] text-brand">
            {t("workflowEditor.primaryOutputLabel")} <span className="font-mono">{data.outputVar}</span>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function WorkflowCanvasEdge(props: EdgeProps) {
  const { id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd, style, data } = props;
  const { t } = useTranslation("adminAgents");
  const [hovered, setHovered] = useState(false);
  const [edgePath, labelX, labelY] = getSmoothStepPath({
    sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition,
  });
  const onDelete = data?.onDelete as ((edgeId: string) => void) | undefined;
  const condition = data?.condition as WorkflowCondition | null | undefined;
  const targetTraceStatus = data?.targetTraceStatus as "ok" | "skipped" | "failed" | null | undefined;

  // Raw hex values, not Tailwind classes -- BaseEdge renders a plain SVG
  // path, and this file already hardcodes colors the same way for
  // React Flow's Background/MiniMap below. Approximate the app's
  // success/danger design tokens.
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
      <path
        d={edgePath}
        fill="none"
        strokeOpacity={0}
        strokeWidth={20}
        data-testid={`edge-${id}`}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        className="react-flow__edge-interaction"
      />
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{ ...style, ...(condition ? { strokeDasharray: "6 4" } : {}), ...traceEdgeStyle }}
      />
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
          <button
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
            className="nodrag nopan flex h-5 w-5 items-center justify-center rounded-full border border-danger/50 bg-danger-soft text-danger shadow-md transition hover:bg-danger hover:text-white"
          >
            <X className="h-3 w-3" />
          </button>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export default function WorkflowDiagramEditor({ workflowKey, agentSlug, agents, workflow, onChange, onTestRun }: Props) {
  const { t } = useTranslation("adminAgents");
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdgeId, setSelectedEdgeId] = useState<string | null>(null);
  const [canvasNodes, setCanvasNodes] = useState<Node<CanvasNodeData>[]>([]);
  const [canvasEdges, setCanvasEdges] = useState<Edge[]>([]);
  const [fullscreen, setFullscreen] = useState(false);
  const [mode, setMode] = useState<"edit" | "test">("edit");
  const [testInputValues, setTestInputValues] = useState<Record<string, string>>({});
  const [testRunning, setTestRunning] = useState(false);
  const [testError, setTestError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<WorkflowTestRunResult | null>(null);
  const workflowRef = useRef(workflow);

  const removeEdge = useCallback((edgeId: string) => {
    setCanvasEdges((current) => current.filter((e) => e.id !== edgeId));
  }, []);

  useEffect(() => {
    workflowRef.current = workflow;
  }, [workflow]);

  const availableAgents = useMemo(() => agents, [agents]);

  const activeNode = useMemo(
    () => canvasNodes.find((node) => node.id === selectedNodeId) ?? null,
    [canvasNodes, selectedNodeId]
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

  const switchMode = (next: "edit" | "test") => {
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

  const traceByNodeId = useMemo(() => {
    const map = new Map<string, WorkflowStepTrace>();
    testResult?.steps.forEach((s) => map.set(s.node_id, s));
    return map;
  }, [testResult]);

  const renderNodes = useMemo(() => {
    if (mode !== "test" || !testResult) return canvasNodes;
    return canvasNodes.map((node) => ({
      ...node,
      data: { ...node.data, traceStatus: traceByNodeId.get(node.id)?.status ?? null },
    }));
  }, [canvasNodes, mode, testResult, traceByNodeId]);

  const renderEdges = useMemo(() => {
    if (mode !== "test" || !testResult) return canvasEdges;
    return canvasEdges.map((edge) => ({
      ...edge,
      data: { ...edge.data, targetTraceStatus: traceByNodeId.get(edge.target)?.status ?? null },
    }));
  }, [canvasEdges, mode, testResult, traceByNodeId]);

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
      if (nodeLevel < activeLevel) {
        refs.push({
          label: node.data.label || node.id,
          value: `${node.id}.${node.data.outputVar || "output"}`,
        });
      }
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

    const nodes = currentWorkflow.definition.nodes.map((node, index) => {
      const outputVar = node.output_var || node.outputs?.[0]?.name || "output";
      const label = node.label || availableAgents.find((a) => a.slug === node.agent_slug)?.name || node.agent_slug || node.id;
      return {
        id: node.id,
        type: "workflowAgent",
        position: normalizePosition(node.position, index),
        data: {
          label,
          agentSlug: node.agent_slug,
          agentName: availableAgents.find((a) => a.slug === node.agent_slug)?.name || node.agent_slug || t("workflowEditor.chooseAgent"),
          instructions: node.instructions || "",
          inputs: node.inputs || [],
          outputs: node.outputs || [],
          outputVar,
        },
      } satisfies Node<CanvasNodeData>;
    });

    const edges: Edge[] = currentWorkflow.definition.edges.map((edge) => ({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "workflowEdge",
      animated: true,
      markerEnd: { type: MarkerType.ArrowClosed },
      data: { onDelete: removeEdge, condition: edge.condition ?? null },
    }));

    setCanvasNodes(nodes);
    setCanvasEdges(edges);
    setSelectedNodeId(nodes[0]?.id ?? null);
  }, [workflowKey, availableAgents, removeEdge]);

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

  const addStep = () => {
    const nextIndex = canvasNodes.length;
    const previousNode = workflow?.definition?.nodes[nextIndex - 1];
    const previousOutputVar = previousNode?.output_var || previousNode?.outputs?.[0]?.name || "result";
    const newNode = makeDefaultNode(t, nextIndex, agents, agentSlug, previousOutputVar);

    const nextNodes = [
      ...canvasNodes,
      {
        id: newNode.id,
        type: "workflowAgent",
        position: normalizePosition(newNode.position, nextIndex),
        data: {
          label: newNode.label || newNode.id,
          agentSlug: newNode.agent_slug,
          agentName: availableAgents.find((a) => a.slug === newNode.agent_slug)?.name || newNode.agent_slug || t("workflowEditor.chooseAgent"),
          instructions: newNode.instructions || "",
          inputs: newNode.inputs || [],
          outputs: newNode.outputs || [],
          outputVar: newNode.output_var || "output",
        },
      } satisfies Node<CanvasNodeData>,
    ];

    const nextEdges = [...canvasEdges];
    if (canvasNodes.length > 0) {
      const prev = canvasNodes[canvasNodes.length - 1];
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
        type: "workflowAgent",
        position: branchPosition,
        data: {
          label: newNode.label || newNode.id,
          agentSlug: newNode.agent_slug,
          agentName: availableAgents.find((a) => a.slug === newNode.agent_slug)?.name || newNode.agent_slug || t("workflowEditor.chooseAgent"),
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
    setCanvasEdges((current) =>
      addEdge(
        {
          ...connection,
          type: "workflowEdge",
          animated: true,
          markerEnd: { type: MarkerType.ArrowClosed },
          data: { onDelete: removeEdge },
        },
        current
      )
    );
  }, []);

  const nodeTypes = useMemo(() => ({ workflowAgent: WorkflowCanvasNode as any }), []);
  const edgeTypes = useMemo(() => ({ workflowEdge: WorkflowCanvasEdge }), []);

  if (!workflow) {
    return (
      <div className="rounded-2xl border border-dashed border-line bg-canvas p-6 text-sm text-tertiary">
        {t("workflowEditor.selectWorkflowPrompt")}
      </div>
    );
  }

  const toggleFullscreen = () => setFullscreen((prev) => !prev);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && fullscreen) {
        setFullscreen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [fullscreen]);

  const editorContent = (
    <>
      <div className={fullscreen ? "grid h-full grid-cols-[minmax(0,1fr)_400px] gap-4" : "grid h-full grid-cols-[minmax(0,1fr)_360px] gap-4"}>
        <div className={fullscreen ? "relative h-full overflow-hidden rounded-2xl border border-line bg-canvas" : "relative h-full overflow-hidden rounded-2xl border border-line bg-canvas"}>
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

        <Panel position="top-right" className="pointer-events-none z-10">
          <div className="pointer-events-auto flex items-center gap-2 rounded-xl border border-line bg-canvas/95 px-2 py-2 shadow-lg backdrop-blur">
            <div className="flex items-center gap-0.5 rounded-lg bg-card p-0.5">
              <button
                onClick={() => switchMode("edit")}
                className={"flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium transition " + (mode === "edit" ? "bg-brand text-white" : "text-secondary hover:bg-hover")}
              >
                <Pencil className="h-3.5 w-3.5" />
                {t("workflowEditor.editModeLabel")}
              </button>
              <button
                onClick={() => switchMode("test")}
                className={"flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium transition " + (mode === "test" ? "bg-brand text-white" : "text-secondary hover:bg-hover")}
              >
                <Play className="h-3.5 w-3.5" />
                {t("workflowEditor.testModeLabel")}
              </button>
            </div>

            {mode === "edit" && <div className="h-6 w-px bg-line" />}

            {mode === "edit" && (
            <button
              onClick={addStep}
              disabled={canvasNodes.length >= MAX_WORKFLOW_NODES}
              title={canvasNodes.length >= MAX_WORKFLOW_NODES ? t("workflowEditor.nodeCapReached", { max: MAX_WORKFLOW_NODES }) : undefined}
              className="flex items-center gap-1.5 rounded-lg bg-brand px-3 py-2 text-xs font-medium text-white transition hover:bg-brand-hover disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <Plus className="h-3.5 w-3.5" />
              {t("workflowEditor.addNode")}
            </button>
            )}
            {mode === "edit" && (
            <button
              onClick={addBranch}
              disabled={!activeNode || canvasNodes.length >= MAX_WORKFLOW_NODES}
              title={canvasNodes.length >= MAX_WORKFLOW_NODES ? t("workflowEditor.nodeCapReached", { max: MAX_WORKFLOW_NODES }) : undefined}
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
            <button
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
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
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

        {mode === "edit" && (
          <div className="absolute bottom-4 right-4 rounded-xl border border-line bg-canvas/95 px-3 py-2 text-xs text-tertiary shadow-lg backdrop-blur">
            {t("workflowEditor.connectArrowsHint")}
          </div>
        )}
        </div>

        <aside className="rounded-2xl border border-line bg-canvas p-4 shadow-xl shadow-black/20 overflow-y-auto min-h-0">
        <div className="flex items-start justify-between gap-3 border-b border-line pb-3">
          <div>
            <div className="text-sm font-semibold text-primary">
              {mode === "test" ? t("workflowEditor.testModeLabel") : activeEdge ? t("workflowEditor.selectedEdgeTitle") : t("workflowEditor.selectedNodeTitle")}
            </div>
            <div className="text-xs text-tertiary">
              {mode === "test" ? t("workflowEditor.testRunPanelHint") : activeEdge ? t("workflowEditor.selectedEdgeHint") : t("workflowEditor.selectedNodeHint")}
            </div>
          </div>
          {mode === "edit" && selectedNodeId && !activeEdge ? (
            <div className="flex items-center gap-2">
              <button
                onClick={addBranch}
                className="flex items-center gap-1 rounded-lg border border-line bg-card px-2.5 py-1.5 text-xs text-secondary transition hover:bg-hover"
                title={t("workflowEditor.addBranchTooltip")}
              >
                <Plus className="h-3.5 w-3.5" />
                {t("workflowEditor.branch")}
              </button>
              <button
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
                    {workflow.definition.input_schema.map((name) => (
                      <label key={name} className="block">
                        <span className="text-[11px] font-medium text-secondary">{name}</span>
                        <input
                          aria-label={name}
                          value={testInputValues[name] ?? ""}
                          onChange={(e) => setTestInputValues((prev) => ({ ...prev, [name]: e.target.value }))}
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
                  className="flex w-full items-center justify-center gap-1.5 rounded-xl bg-brand px-4 py-2 text-sm font-medium text-white transition hover:bg-brand-hover disabled:opacity-50"
                >
                  {testRunning ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}
                  {testRunning ? t("workflowEditor.testRunning") : t("workflowEditor.testRunButton")}
                </button>
              </>
            ) : (
              <>
                <div className="rounded-xl border border-brand/20 bg-brand/10 p-3">
                  <div className="text-xs font-semibold uppercase tracking-wide text-brand">{t("workflowEditor.testRunFinalOutputLabel")}</div>
                  <p className="mt-1 whitespace-pre-wrap text-sm text-primary">{testResult.output}</p>
                </div>

                {activeNode && traceByNodeId.get(activeNode.id) ? (
                  (() => {
                    const step = traceByNodeId.get(activeNode.id)!;
                    const statusLabel = {
                      ok: t("workflowEditor.testRunStatusOk"),
                      skipped: t("workflowEditor.testRunStatusSkipped"),
                      failed: t("workflowEditor.testRunStatusFailed"),
                    }[step.status];
                    return (
                      <div className="rounded-xl border border-line bg-card p-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-sm font-medium text-primary">{step.label}</span>
                          <div className="flex items-center gap-2 text-[10px] uppercase tracking-wide text-tertiary">
                            <span>{statusLabel}</span>
                            <span>{t("workflowEditor.testRunDurationLabel", { ms: step.duration_ms })}</span>
                          </div>
                        </div>
                        {step.status === "ok" ? (
                          <div className="mt-2 space-y-2 text-xs">
                            <div>
                              <div className="font-medium text-tertiary">{t("workflowEditor.testRunPromptLabel")}</div>
                              <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-2 text-secondary">{step.prompt}</pre>
                            </div>
                            <div>
                              <div className="font-medium text-tertiary">{t("workflowEditor.testRunOutputLabel")}</div>
                              <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-2 text-secondary">{step.output}</pre>
                            </div>
                          </div>
                        ) : (
                          <div className="mt-2 text-xs">
                            <div className="font-medium text-tertiary">{t("workflowEditor.testRunReasonLabel")}</div>
                            <p className="mt-1 text-secondary">{step.reason}</p>
                          </div>
                        )}
                      </div>
                    );
                  })()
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
                      <button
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
                      </div>
                      <button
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
      </div>
    </>
  );

  if (fullscreen) {
    return (
      <ReactFlowProvider>
        <div className="fixed inset-0 z-[100] bg-canvas p-4">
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
        </div>
      </ReactFlowProvider>
    );
  }

  return (
    <ReactFlowProvider>
      {editorContent}
    </ReactFlowProvider>
  );
}
