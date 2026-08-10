import { describe, expect, it, vi } from "vitest";
import { computeTopologicalLevels } from "./workflowYaml";
import {
  closestElbowSegment,
  computeElbowGeometry,
  edgeHandleId,
  handleSpacing,
  nextElbowWaypoints,
  referencedNodeIds,
  serializeEdge,
  toCanvasEdge,
  type CanvasNodeData,
} from "./WorkflowDiagramEditor";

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

describe("per-edge handle dots (fan out overlapping edges)", () => {
  it("edgeHandleId derives a stable, side-specific id from the edge's own id", () => {
    expect(edgeHandleId("e1", "source")).toBe("e1__source");
    expect(edgeHandleId("e1", "target")).toBe("e1__target");
    expect(edgeHandleId("e1", "source")).toBe(edgeHandleId("e1", "source"));
  });

  it("toCanvasEdge assigns sourceHandle/targetHandle derived from the edge's own id", () => {
    const edge = toCanvasEdge({ id: "e1", source: "a", target: "b" }, vi.fn(), vi.fn());
    expect(edge.sourceHandle).toBe("e1__source");
    expect(edge.targetHandle).toBe("e1__target");
  });

  it("handleSpacing always returns at least one position, even with zero edges", () => {
    expect(handleSpacing(0)).toEqual([50]);
  });

  it("handleSpacing evenly spaces N positions strictly between 0 and 100", () => {
    const positions = handleSpacing(3);
    expect(positions).toHaveLength(3);
    expect(positions).toEqual([25, 50, 75]);
    positions.forEach((p) => {
      expect(p).toBeGreaterThan(0);
      expect(p).toBeLessThan(100);
    });
  });
});

describe("elbow geometry (independent per-segment dragging)", () => {
  it("with no waypoints, collapses to the classic shape: both rows pinned, column at the midpoint", () => {
    const g = computeElbowGeometry(0, 100, 400, 300, null);
    expect(g.rail1Y).toBe(100); // sourceY
    expect(g.rail2Y).toBe(300); // targetY
    expect(g.colX).toBe(200); // midpoint
  });

  it("closestElbowSegment picks the rail nearest the source when clicking near it, not the target rail", () => {
    const g = computeElbowGeometry(0, 100, 400, 300, null);
    // A point on the rail1 segment (y=100, between sourceX=0 and colX=200)
    const role = closestElbowSegment(50, 100, 0, 400, g);
    expect(role).toBe("rail1");
  });

  it("closestElbowSegment picks the rail nearest the target when clicking near it, not the source rail", () => {
    const g = computeElbowGeometry(0, 100, 400, 300, null);
    // A point on the rail2 segment (y=300, between colX=200 and targetX=400)
    const role = closestElbowSegment(350, 300, 0, 400, g);
    expect(role).toBe("rail2");
  });

  it("closestElbowSegment picks the column when clicking near the vertical run", () => {
    const g = computeElbowGeometry(0, 100, 400, 300, null);
    const role = closestElbowSegment(200, 200, 0, 400, g);
    expect(role).toBe("col");
  });

  it("dragging rail1 does not move rail2, and dragging rail2 does not move rail1", () => {
    // This is the exact bug: verify each write only ever touches its own row.
    const g = computeElbowGeometry(0, 100, 400, 300, null);

    const afterRail1Drag = nextElbowWaypoints("rail1", g.colX, 50, g);
    expect(afterRail1Drag[0].y).toBe(50); // rail1 moved
    expect(afterRail1Drag[1].y).toBe(g.rail2Y); // rail2 untouched

    const afterRail2Drag = nextElbowWaypoints("rail2", g.colX, 350, g);
    expect(afterRail2Drag[1].y).toBe(350); // rail2 moved
    expect(afterRail2Drag[0].y).toBe(g.rail1Y); // rail1 untouched
  });

  it("dragging the column updates both corners' x together, keeping one shared column", () => {
    const g = computeElbowGeometry(0, 100, 400, 300, null);
    const next = nextElbowWaypoints("col", 275, 999 /* y ignored for a column drag */, g);
    expect(next[0].x).toBe(275);
    expect(next[1].x).toBe(275);
  });

  it("a previously-dragged rail1 is picked up correctly by computeElbowGeometry on the next render", () => {
    const dragged = [{ x: 200, y: 50 }, { x: 200, y: 300 }];
    const g = computeElbowGeometry(0, 100, 400, 300, dragged);
    expect(g.rail1Y).toBe(50);
    expect(g.rail2Y).toBe(300);
    expect(g.colX).toBe(200);
  });
});
