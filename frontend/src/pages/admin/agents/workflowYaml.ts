import { parse as parseYaml, stringify as stringifyYaml } from "yaml";
import type { WorkflowEdge, WorkflowInputDeclaration, WorkflowNode, WorkflowPosition } from "@/lib/api";

export interface WorkflowGraph {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
}

export class WorkflowYamlError extends Error {}

export const createDefaultPosition = (index: number): WorkflowPosition => ({
  x: 100 + index * 340,
  y: 120 + (index % 2) * 170,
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

export function graphToYaml(graph: WorkflowGraph): string {
  const strippedNodes = graph.nodes.map(({ position: _position, ...rest }) => rest);
  // waypoints are canvas-only bend points (see WorkflowEdge), same reasoning
  // as stripping node position above -- noise in hand-edited YAML, restored
  // via mergeEdgeWaypoints when switching back to the canvas.
  const strippedEdges = graph.edges.map(({ waypoints: _waypoints, ...rest }) => rest);
  return stringifyYaml({ nodes: strippedNodes, edges: strippedEdges });
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function yamlToGraph(text: string): WorkflowGraph {
  let parsed: unknown;
  try {
    parsed = parseYaml(text);
  } catch (e) {
    throw new WorkflowYamlError(`Invalid YAML: ${(e as Error).message}`);
  }

  if (!isPlainObject(parsed)) {
    throw new WorkflowYamlError("Workflow YAML must be a mapping with 'nodes' and 'edges'.");
  }
  const { nodes, edges } = parsed;
  if (!Array.isArray(nodes)) {
    throw new WorkflowYamlError("'nodes' must be a list.");
  }
  if (!Array.isArray(edges)) {
    throw new WorkflowYamlError("'edges' must be a list.");
  }

  nodes.forEach((node, i) => {
    if (!isPlainObject(node) || typeof node.id !== "string" || !node.id) {
      throw new WorkflowYamlError(`Node at index ${i} is missing a string 'id'.`);
    }
    const type = (node.type as string | undefined) ?? "agent";
    if (type === "agent" && !node.agent_slug) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'agent' but no 'agent_slug'.`);
    }
    if (type === "http" && !node.http_config) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'http' but no 'http_config'.`);
    }
    if (type === "transform" && !node.transform_config) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'transform' but no 'transform_config'.`);
    }
    if (type === "input" && !node.input_config) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'input' but no 'input_config'.`);
    }
    if (type === "output" && !node.output_config) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'output' but no 'output_config'.`);
    }
    if (type === "summarize" && !node.summarize_config) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'summarize' but no 'summarize_config'.`);
    }
    if (type === "ask_user" && !node.ask_user_config) {
      throw new WorkflowYamlError(`Node '${node.id}' has type 'ask_user' but no 'ask_user_config'.`);
    }
  });

  edges.forEach((edge, i) => {
    if (
      !isPlainObject(edge) ||
      typeof edge.id !== "string" ||
      typeof edge.source !== "string" ||
      typeof edge.target !== "string"
    ) {
      throw new WorkflowYamlError(`Edge at index ${i} must have string 'id', 'source', and 'target'.`);
    }
  });

  return { nodes: nodes as WorkflowNode[], edges: edges as WorkflowEdge[] };
}

export function mergeNodePositions(nodes: WorkflowNode[], previousNodes: WorkflowNode[]): WorkflowNode[] {
  const previousById = new Map(previousNodes.map((n) => [n.id, n]));
  return nodes.map((node, index) => {
    const previous = previousById.get(node.id);
    if (previous?.position) {
      return { ...node, position: previous.position };
    }
    return { ...node, position: createDefaultPosition(index) };
  });
}

/** Restores canvas-only edge bend points after a YAML round-trip, matching
 * ids -- same reasoning as mergeNodePositions above. An edge with no match
 * (newly drawn in the YAML text) simply has no waypoints, which is correct. */
export function mergeEdgeWaypoints(edges: WorkflowEdge[], previousEdges: WorkflowEdge[]): WorkflowEdge[] {
  const previousById = new Map(previousEdges.map((e) => [e.id, e]));
  return edges.map((edge) => {
    const previous = previousById.get(edge.id);
    return previous?.waypoints ? { ...edge, waypoints: previous.waypoints } : edge;
  });
}

const PLACEHOLDER_PATTERN = /\{\{\s*([\w.]+)\s*\}\}/g;

/**
 * Convert a legacy {{node.var}} Jinja-style template string into an
 * equivalent JMESPath expression, for use as a synthesized transform
 * node's `path`: literal text becomes a backtick JSON string literal, each
 * {{path}} placeholder becomes a not_null(path, ``) reference, and the
 * segments are concatenated via join(''). Returns null when the template
 * is exactly one placeholder and nothing else -- that case needs no
 * transform node at all, since Output.source can reference the path
 * directly. Mirrors _jinja_template_to_jmespath in
 * backend/app/domains/agents/graph.py -- keep both in sync.
 *
 * Each placeholder is wrapped in not_null(..., ``) because join() raises
 * on any null element, and a reference to a node a conditional edge
 * skipped resolves to exactly that. See _jinja_template_to_jmespath's own
 * docstring for the live production bug this guards against.
 */
function jinjaTemplateToJmespath(template: string): string | null {
  const parts: string[] = [];
  let pos = 0;
  let match: RegExpExecArray | null;
  PLACEHOLDER_PATTERN.lastIndex = 0;
  while ((match = PLACEHOLDER_PATTERN.exec(template))) {
    if (match.index > pos) {
      parts.push(`\`${JSON.stringify(template.slice(pos, match.index))}\``);
    }
    parts.push(`not_null(${match[1]}, \`""\`)`);
    pos = match.index + match[0].length;
  }
  if (pos < template.length) {
    parts.push(`\`${JSON.stringify(template.slice(pos))}\``);
  }

  if (parts.length === 1 && !parts[0].startsWith("`")) {
    return null;
  }
  const finalParts = parts.length > 0 ? parts : [`\`${JSON.stringify(template)}\``];
  return `join('', [${finalParts.join(", ")}])`;
}

export function synthesizeInputOutputNodes(definition: {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  input_schema?: WorkflowInputDeclaration[];
  output?: string;
}): { nodes: WorkflowNode[]; edges: WorkflowEdge[] } {
  const hasInput = definition.nodes.some((n) => n.id === "input");
  const hasOutput = definition.nodes.some((n) => n.id === "output");
  if (hasInput && hasOutput) {
    return { nodes: definition.nodes, edges: definition.edges };
  }

  let nodes = [...definition.nodes];
  let edges = [...definition.edges];

  if (!hasInput) {
    nodes = [
      { id: "input", type: "input", input_config: { fields: definition.input_schema ?? [] } },
      ...nodes,
    ];
  }

  if (!hasOutput) {
    const realNodes = nodes.filter((n) => n.id !== "input");
    let template = definition.output ?? "";
    if (!template) {
      const levels = computeTopologicalLevels(realNodes, edges);
      const lastLevel = levels[levels.length - 1] ?? [];
      template = lastLevel
        .map((sid) => `{{${sid}.${realNodes.find((n) => n.id === sid)?.output_var || "output"}}}`)
        .join("\n\n");
    }
    const sourcesWithOutgoing = new Set(edges.map((e) => e.source));
    const leafIds = realNodes.filter((n) => !sourcesWithOutgoing.has(n.id)).map((n) => n.id);

    const jmespathExpr = jinjaTemplateToJmespath(template);
    if (jmespathExpr === null) {
      const singleMatch = /^\{\{\s*([\w.]+)\s*\}\}$/.exec(template);
      const source = singleMatch ? singleMatch[1] : "";
      nodes = [...nodes, { id: "output", type: "output", output_config: { source } }];
      edges = [...edges, ...leafIds.map((sid) => ({ id: `e_synth_${sid}_output`, source: sid, target: "output" }))];
    } else {
      nodes = [
        ...nodes,
        {
          id: "output_compose", type: "transform",
          transform_config: { outputs: [{ name: "result", path: jmespathExpr }] },
          output_var: "result",
        },
        { id: "output", type: "output", output_config: { source: "output_compose.result" } },
      ];
      edges = [
        ...edges,
        ...leafIds.map((sid) => ({ id: `e_synth_${sid}_compose`, source: sid, target: "output_compose" })),
        { id: "e_synth_compose_output", source: "output_compose", target: "output" },
      ];
    }
  }

  return { nodes, edges };
}
