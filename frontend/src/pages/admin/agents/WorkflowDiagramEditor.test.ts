import { describe, expect, it } from "vitest";
import { computeTopologicalLevels } from "./WorkflowDiagramEditor";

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
