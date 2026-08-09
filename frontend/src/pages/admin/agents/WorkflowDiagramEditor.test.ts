import { describe, expect, it, vi } from "vitest";
import { computeTopologicalLevels } from "./workflowYaml";
import { referencedNodeIds, serializeEdge, toCanvasEdge, type CanvasNodeData } from "./WorkflowDiagramEditor";

describe("computeTopologicalLevels", () => {
  it("orders a simple linear chain", () => {
    const nodes = [{ id: "a" }, { id: "b" }];
    const edges = [{ source: "a", target: "b" }];
    expect(computeTopologicalLevels(nodes, edges)).toEqual([["a"], ["b"]]);
  });

  it("groups a diamond/parallel branch into shared levels", () => {
    const nodes = [{ id: "a" }, { id: "b" }, { id: "c" }, { id: "d" }];
    const edges = [
      { source: "a", target: "b" },
      { source: "a", target: "c" },
      { source: "b", target: "d" },
      { source: "c", target: "d" },
    ];
    const levels = computeTopologicalLevels(nodes, edges);
    expect(levels[0]).toEqual(["a"]);
    expect([...levels[1]].sort()).toEqual(["b", "c"]);
    expect(levels[2]).toEqual(["d"]);
  });

  it("stops without throwing on a cycle, per its permissive-editor design", () => {
    // Unlike the backend's topological_levels (which raises ValueError on a
    // cycle), this editor-side mirror stays permissive -- save-time
    // validation on the server is the real backstop. A pure 2-node cycle
    // has no node with in-degree 0, so the loop breaks immediately and
    // returns no levels at all, rather than throwing.
    const nodes = [{ id: "a" }, { id: "b" }];
    const edges = [
      { source: "a", target: "b" },
      { source: "b", target: "a" },
    ];
    expect(computeTopologicalLevels(nodes, edges)).toEqual([]);
  });
});

function baseNodeData(overrides: Partial<CanvasNodeData> = {}): CanvasNodeData {
  return {
    nodeType: "agent",
    label: "",
    agentSlug: "",
    agentName: "",
    instructions: "",
    inputs: [],
    outputs: [],
    outputVar: "output",
    responseFormat: "text",
    httpConfig: {
      method: "GET", url: "", query_params: [], headers: [], body_type: "none", body: null,
      auth: { type: "none" }, timeout_seconds: 30, outputs: [],
    },
    transformConfig: { outputs: [] },
    inputConfig: { fields: [] },
    outputConfig: { source: "" },
    summarizeConfig: { instructions: "" },
    ...overrides,
  };
}

describe("referencedNodeIds", () => {
  // Mirrors the backend's _config_refs (workflow_validation.py) closely
  // enough to drive the canvas's solid-vs-muted edge rendering, but this
  // is a purely cosmetic best-effort scan -- it never needs to reject
  // anything, unlike the backend's save-time check.

  it("extracts a bare source reference from an agent input", () => {
    const data = baseNodeData({ nodeType: "agent", inputs: [{ name: "ctx", source: "step_1.result", description: "" }] });
    expect(referencedNodeIds(data)).toEqual(new Set(["step_1"]));
  });

  it("extracts a {{node.var}} template reference from agent instructions", () => {
    const data = baseNodeData({ nodeType: "agent", instructions: "Summarize {{step_1.result}} for the user." });
    expect(referencedNodeIds(data)).toEqual(new Set(["step_1"]));
  });

  it("extracts references from http url, body, headers, and query params", () => {
    const data = baseNodeData({
      nodeType: "http",
      httpConfig: {
        method: "POST",
        url: "https://api.example.com/{{step_1.id}}",
        query_params: [{ name: "q", value: "{{step_2.query}}" }],
        headers: [{ name: "X-Token", value: "{{step_3.token}}" }],
        body_type: "json",
        body: '{"x": "{{step_4.value}}"}',
        auth: { type: "none" },
        timeout_seconds: 30,
        outputs: [],
      },
    });
    expect(referencedNodeIds(data)).toEqual(new Set(["step_1", "step_2", "step_3", "step_4"]));
  });

  it("extracts bare node ids from a transform node's JMESPath output paths", () => {
    const data = baseNodeData({ nodeType: "transform", transformConfig: { outputs: [{ name: "x", path: "step_1.value" }] } });
    expect(referencedNodeIds(data)).toEqual(new Set(["step_1"]));
  });

  it("extracts the single reference from an output node's source", () => {
    const data = baseNodeData({ nodeType: "output", outputConfig: { source: "step_1.result" } });
    expect(referencedNodeIds(data)).toEqual(new Set(["step_1"]));
  });

  it("extracts template references from a summarize node's instructions", () => {
    const data = baseNodeData({
      nodeType: "summarize",
      summarizeConfig: { instructions: "Combine {{step_1.a}} and {{step_2.b}}." },
    });
    expect(referencedNodeIds(data)).toEqual(new Set(["step_1", "step_2"]));
  });

  it("returns no references for a node whose config points nowhere", () => {
    const data = baseNodeData({ nodeType: "input" });
    expect(referencedNodeIds(data)).toEqual(new Set());
  });
});

describe("edge waypoints round-trip", () => {
  // The dragged bend point is cosmetic canvas state, not workflow logic --
  // but it still has to survive a save/reload, so serializeEdge/toCanvasEdge
  // must round-trip it exactly like `condition` already does.

  it("toCanvasEdge carries a saved waypoint into edge.data", () => {
    const edge = toCanvasEdge(
      { id: "e1", source: "a", target: "b", waypoints: [{ x: 12, y: 34 }] },
      vi.fn(),
      vi.fn(),
    );
    expect(edge.data?.waypoints).toEqual([{ x: 12, y: 34 }]);
  });

  it("toCanvasEdge defaults to no waypoints when the saved edge has none", () => {
    const edge = toCanvasEdge({ id: "e1", source: "a", target: "b" }, vi.fn(), vi.fn());
    expect(edge.data?.waypoints).toBeNull();
  });

  it("serializeEdge reads the dragged waypoint back out of edge.data", () => {
    const canvasEdge = toCanvasEdge(
      { id: "e1", source: "a", target: "b", waypoints: [{ x: 5, y: 6 }] },
      vi.fn(),
      vi.fn(),
    );
    expect(serializeEdge(canvasEdge).waypoints).toEqual([{ x: 5, y: 6 }]);
  });

  it("serializeEdge round-trips to null when no waypoint was ever dragged", () => {
    const canvasEdge = toCanvasEdge({ id: "e1", source: "a", target: "b" }, vi.fn(), vi.fn());
    expect(serializeEdge(canvasEdge).waypoints).toBeNull();
  });
});
