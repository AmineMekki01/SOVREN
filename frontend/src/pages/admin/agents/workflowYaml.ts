import { parse as parseYaml, stringify as stringifyYaml } from "yaml";
import type { WorkflowEdge, WorkflowNode, WorkflowPosition } from "@/lib/api";

export interface WorkflowGraph {
  nodes: WorkflowNode[];
  edges: WorkflowEdge[];
  output: string;
}

export class WorkflowYamlError extends Error {}

export const createDefaultPosition = (index: number): WorkflowPosition => ({
  x: 100 + index * 340,
  y: 120 + (index % 2) * 170,
});

export function graphToYaml(graph: WorkflowGraph): string {
  const strippedNodes = graph.nodes.map(({ position: _position, ...rest }) => rest);
  return stringifyYaml({ nodes: strippedNodes, edges: graph.edges, output: graph.output });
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
    throw new WorkflowYamlError("Workflow YAML must be a mapping with 'nodes', 'edges', and 'output'.");
  }
  const { nodes, edges, output } = parsed;
  if (!Array.isArray(nodes)) {
    throw new WorkflowYamlError("'nodes' must be a list.");
  }
  if (!Array.isArray(edges)) {
    throw new WorkflowYamlError("'edges' must be a list.");
  }
  if (typeof output !== "string") {
    throw new WorkflowYamlError("'output' must be a string.");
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

  return { nodes: nodes as WorkflowNode[], edges: edges as WorkflowEdge[], output };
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
