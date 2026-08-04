import { describe, expect, it } from "vitest";
import type { WorkflowNode } from "@/lib/api";
import {
  createDefaultPosition,
  graphToYaml,
  mergeNodePositions,
  WorkflowYamlError,
  yamlToGraph,
  type WorkflowGraph,
} from "./workflowYaml";

function agentNode(overrides: Partial<WorkflowNode> = {}): WorkflowNode {
  return {
    id: "step_1",
    type: "agent",
    agent_slug: "hr_specialist-1",
    label: "Step 1",
    instructions: "Do the thing",
    inputs: [],
    outputs: [],
    output_var: "out1",
    position: { x: 10, y: 20 },
    http_config: null,
    transform_config: null,
    ...overrides,
  };
}

describe("graphToYaml / yamlToGraph round-trip", () => {
  it("round-trips nodes, edges, and output", () => {
    const graph: WorkflowGraph = {
      nodes: [agentNode()],
      edges: [{ id: "e1", source: "step_1", target: "step_2", condition: null }],
      output: "{{step_1.out1}}",
    };
    const parsed = yamlToGraph(graphToYaml(graph));
    expect(parsed.nodes[0].agent_slug).toBe("hr_specialist-1");
    expect(parsed.edges[0].target).toBe("step_2");
    expect(parsed.output).toBe("{{step_1.out1}}");
  });

  it("strips position from the serialized YAML text", () => {
    const yaml = graphToYaml({ nodes: [agentNode()], edges: [], output: "" });
    expect(yaml).not.toContain("position");
    expect(yaml).not.toContain("x: 10");
  });
});

describe("yamlToGraph error handling", () => {
  it("throws WorkflowYamlError on malformed YAML", () => {
    expect(() => yamlToGraph("nodes: [")).toThrow(WorkflowYamlError);
  });

  it("throws when an agent node is missing agent_slug", () => {
    const yaml = graphToYaml({ nodes: [agentNode({ agent_slug: null })], edges: [], output: "" });
    expect(() => yamlToGraph(yaml)).toThrow(/agent_slug/);
  });

  it("throws when 'nodes' is not a list", () => {
    expect(() => yamlToGraph("nodes: not-a-list\nedges: []\noutput: ''")).toThrow(WorkflowYamlError);
  });

  it("throws when an edge is missing source/target", () => {
    const yaml = "nodes: []\nedges:\n  - id: e1\noutput: ''";
    expect(() => yamlToGraph(yaml)).toThrow(WorkflowYamlError);
  });
});

describe("mergeNodePositions", () => {
  it("keeps the previous position for a matched node id", () => {
    const previous = [agentNode({ id: "step_1", position: { x: 500, y: 600 } })];
    const next = [agentNode({ id: "step_1", position: undefined })];
    const merged = mergeNodePositions(next, previous);
    expect(merged[0].position).toEqual({ x: 500, y: 600 });
  });

  it("assigns createDefaultPosition for a new node id", () => {
    const merged = mergeNodePositions([agentNode({ id: "brand_new" })], []);
    expect(merged[0].position).toEqual(createDefaultPosition(0));
  });
});
