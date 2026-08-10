import { describe, expect, it } from "vitest";
import type { WorkflowNode } from "@/lib/api";
import {
  createDefaultPosition,
  graphToYaml,
  mergeEdgeWaypoints,
  mergeNodePositions,
  synthesizeInputOutputNodes,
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
  it("round-trips nodes and edges", () => {
    const graph: WorkflowGraph = {
      nodes: [agentNode()],
      edges: [{ id: "e1", source: "step_1", target: "step_2", condition: null }],
    };
    const parsed = yamlToGraph(graphToYaml(graph));
    expect(parsed.nodes[0].agent_slug).toBe("hr_specialist-1");
    expect(parsed.edges[0].target).toBe("step_2");
  });

  it("strips position from the serialized YAML text", () => {
    const yaml = graphToYaml({ nodes: [agentNode()], edges: [] });
    expect(yaml).not.toContain("position");
    expect(yaml).not.toContain("x: 10");
  });

  it("round-trips Input and Output nodes", () => {
    const graph: WorkflowGraph = {
      nodes: [
        { id: "input", type: "input", input_config: { fields: [{ name: "query", description: "" }] } },
        agentNode(),
        { id: "output", type: "output", output_config: { source: "step_1.out1" } },
      ],
      edges: [],
    };
    const parsed = yamlToGraph(graphToYaml(graph));
    expect(parsed.nodes.find((n) => n.id === "input")?.input_config?.fields[0].name).toBe("query");
    expect(parsed.nodes.find((n) => n.id === "output")?.output_config?.source).toBe("step_1.out1");
  });

  it("round-trips a summarize node", () => {
    const graph: WorkflowGraph = {
      nodes: [{ id: "s1", type: "summarize", summarize_config: { instructions: "Summarize {{a.out}}" } }],
      edges: [],
    };
    const parsed = yamlToGraph(graphToYaml(graph));
    expect(parsed.nodes[0].summarize_config?.instructions).toBe("Summarize {{a.out}}");
  });
});

describe("yamlToGraph error handling", () => {
  it("throws WorkflowYamlError on malformed YAML", () => {
    expect(() => yamlToGraph("nodes: [")).toThrow(WorkflowYamlError);
  });

  it("throws when an agent node is missing agent_slug", () => {
    const yaml = graphToYaml({ nodes: [agentNode({ agent_slug: null })], edges: [] });
    expect(() => yamlToGraph(yaml)).toThrow(/agent_slug/);
  });

  it("throws when 'nodes' is not a list", () => {
    expect(() => yamlToGraph("nodes: not-a-list\nedges: []")).toThrow(WorkflowYamlError);
  });

  it("throws when an edge is missing source/target", () => {
    const yaml = "nodes: []\nedges:\n  - id: e1";
    expect(() => yamlToGraph(yaml)).toThrow(WorkflowYamlError);
  });

  it("throws when an input node is missing input_config", () => {
    const yaml = "nodes:\n  - id: input\n    type: input\nedges: []";
    expect(() => yamlToGraph(yaml)).toThrow(/input_config/);
  });

  it("throws when an output node is missing output_config", () => {
    const yaml = "nodes:\n  - id: output\n    type: output\nedges: []";
    expect(() => yamlToGraph(yaml)).toThrow(/output_config/);
  });

  it("throws when a summarize node is missing summarize_config", () => {
    const yaml = "nodes:\n  - id: s1\n    type: summarize\nedges: []";
    expect(() => yamlToGraph(yaml)).toThrow(/summarize_config/);
  });

  it("throws when an ask_user node is missing ask_user_config", () => {
    const yaml = "nodes:\n  - id: ask\n    type: ask_user\nedges: []";
    expect(() => yamlToGraph(yaml)).toThrow(/ask_user_config/);
  });

  it("round-trips an ask_user node's config", () => {
    const graph: WorkflowGraph = {
      nodes: [{
        id: "ask_office", type: "ask_user", label: "Ask office",
        ask_user_config: { question: "Which office?", answer_type: "options", options: ["Paris", "Berlin"] },
      }],
      edges: [],
    };
    const parsed = yamlToGraph(graphToYaml(graph));
    expect(parsed.nodes[0].ask_user_config?.question).toBe("Which office?");
    expect(parsed.nodes[0].ask_user_config?.options).toEqual(["Paris", "Berlin"]);
  });
});

describe("synthesizeInputOutputNodes", () => {
  it("builds an Input node from input_schema and an Output node referencing the single leaf directly", () => {
    const result = synthesizeInputOutputNodes({
      nodes: [
        { id: "step_1", agent_slug: "a", output_var: "out1" },
        { id: "step_2", agent_slug: "b", output_var: "out2" },
      ],
      edges: [{ id: "e1", source: "step_1", target: "step_2" }],
      input_schema: [{ name: "employee_id", description: "numeric id" }],
      output: "",
    });

    expect(result.nodes.map((n) => n.id)).toEqual(["input", "step_1", "step_2", "output"]);
    const inputNode = result.nodes.find((n) => n.id === "input")!;
    expect(inputNode.input_config?.fields).toEqual([{ name: "employee_id", description: "numeric id" }]);
    const outputNode = result.nodes.find((n) => n.id === "output")!;
    expect(outputNode.output_config).toEqual({ source: "step_2.out2" });
    expect(result.edges.filter((e) => e.target === "output").map((e) => e.source)).toEqual(["step_2"]);
  });

  it("synthesizes a transform node for a multi-reference legacy output template", () => {
    const result = synthesizeInputOutputNodes({
      nodes: [
        { id: "a", agent_slug: "x", output_var: "out" },
        { id: "b", agent_slug: "y", output_var: "out" },
      ],
      edges: [],
      output: "HR: {{a.out}}\n\nIT: {{b.out}}",
    });

    expect(result.nodes.map((n) => n.id)).toEqual(["input", "a", "b", "output_compose", "output"]);
    const composeNode = result.nodes.find((n) => n.id === "output_compose")!;
    expect(composeNode.type).toBe("transform");
    const outputNode = result.nodes.find((n) => n.id === "output")!;
    expect(outputNode.output_config).toEqual({ source: "output_compose.result" });
    const composeEdges = result.edges.filter((e) => e.target === "output_compose").map((e) => e.source);
    expect(new Set(composeEdges)).toEqual(new Set(["a", "b"]));
    expect(result.edges.filter((e) => e.target === "output").map((e) => e.source)).toEqual(["output_compose"]);
  });

  it("is a no-op once both nodes are present", () => {
    const definition = {
      nodes: [
        { id: "input", type: "input" as const, input_config: { fields: [] } },
        { id: "output", type: "output" as const, output_config: { source: "a.out" } },
      ],
      edges: [],
    };
    expect(synthesizeInputOutputNodes(definition)).toEqual(definition);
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

describe("mergeEdgeWaypoints", () => {
  it("keeps the previous waypoint for a matched edge id", () => {
    const previous = [{ id: "e1", source: "a", target: "b", waypoints: [{ x: 100, y: 200 }] }];
    const next = [{ id: "e1", source: "a", target: "b" }];
    const merged = mergeEdgeWaypoints(next, previous);
    expect(merged[0].waypoints).toEqual([{ x: 100, y: 200 }]);
  });

  it("leaves a new edge id with no waypoints", () => {
    const merged = mergeEdgeWaypoints([{ id: "brand_new", source: "a", target: "b" }], []);
    expect(merged[0].waypoints).toBeUndefined();
  });
});

describe("graphToYaml strips cosmetic canvas-only fields", () => {
  it("omits edge waypoints from the YAML text, same as it already omits node position", () => {
    const graph: WorkflowGraph = {
      nodes: [agentNode()],
      edges: [{ id: "e1", source: "step_1", target: "step_2", waypoints: [{ x: 1, y: 2 }] }],
    };
    const yaml = graphToYaml(graph);
    expect(yaml).not.toContain("waypoints");
    expect(yaml).not.toContain("position");
  });
});
