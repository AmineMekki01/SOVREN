import { describe, expect, it } from "vitest";

import { dedupeSources, linkifyCitations } from "./citations";
import { remarkCitations } from "./remarkCitations";

describe("dedupeSources", () => {
  it("keeps same-title documents as distinct sources", () => {
    const { dedupedSources } = dedupeSources([
      { rank: 1, title: "Report", id: "doc-a", url: "https://a" },
      { rank: 2, title: "Report", id: "doc-b", url: "https://b" },
    ]);
    expect(dedupedSources).toHaveLength(2);
    expect(dedupedSources.map((s) => s.rank)).toEqual([1, 2]);
  });

  it("collapses the same document surfaced twice and maps both ranks", () => {
    const { dedupedSources, rankMap } = dedupeSources([
      { rank: 1, title: "Report", id: "doc-a", url: null },
      { rank: 3, title: "Report", id: "doc-a", url: null },
    ]);
    expect(dedupedSources).toHaveLength(1);
    expect(rankMap.get(3)).toBe(1);
  });
});

describe("linkifyCitations", () => {
  const rankMap = new Map([[1, 1], [2, 2]]);

  it("rewrites prose citations but leaves code segments untouched", () => {
    const md = "see [1] then `arr[2]` and\n\n```\nx = data[1]\n```\ndone [2]";
    const out = linkifyCitations(md, rankMap);
    expect(out).toContain("[1](#cite-1)");
    expect(out).toContain("`arr[2]`");
    expect(out).toContain("x = data[1]");
    expect(out).toContain("[2](#cite-2)");
  });

  it("leaves unknown ranks literal", () => {
    expect(linkifyCitations("maybe [9]", rankMap)).toBe("maybe [9]");
  });
});

describe("remarkCitations", () => {
  function run(tree: unknown, valid: number[]) {
    const plugin = remarkCitations(new Set(valid));
    const transformer = (plugin as () => (t: unknown) => void)();
    transformer(tree);
    return tree;
  }

  it("turns valid text markers into #cite links", () => {
    const tree = {
      type: "root",
      children: [
        {
          type: "paragraph",
          children: [{ type: "text", value: "as shown in [1] and [2]" }],
        },
      ],
    };
    const out = run(tree, [1]) as { children: { children: unknown[] }[] };
    const kids = out.children[0].children;
    expect(kids).toEqual([
      { type: "text", value: "as shown in " },
      {
        type: "link",
        url: "#cite-1",
        children: [{ type: "text", value: "[1]" }],
      },
      { type: "text", value: " and [2]" },
    ]);
  });

  it("never rewrites markers inside code blocks", () => {
    const tree = {
      type: "root",
      children: [
        { type: "code", value: "array[1] = x" },
        {
          type: "paragraph",
          children: [{ type: "inlineCode", value: "arr[1]" }],
        },
        {
          type: "paragraph",
          children: [{ type: "text", value: "see [1]" }],
        },
      ],
    };
    const out = run(tree, [1]) as { children: { type: string; value?: string; children?: { type: string; value?: string }[] }[] };
    expect(out.children[0].value).toBe("array[1] = x");
    expect(out.children[1].children?.[0].value).toBe("arr[1]");
    expect(out.children[2].children?.[1].type).toBe("link");
  });
});
