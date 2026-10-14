import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { dedupeSources, linkifyCitations, openSourceDocument } from "./citations";
import { remarkCitations } from "./remarkCitations";
import { request } from "@/lib/api-client";

vi.mock("@/lib/api-client", () => ({ request: vi.fn() }));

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

  it("preserves existing links, image labels, indented code and GFM tables", () => {
    const input = "[Read [1]](https://example.com/existing)\n\n![Image [1]](chart:one)\n\n    data[1]\n\n| Evidence |\n| --- |\n| Source [1] |";
    const out = linkifyCitations(input, rankMap);
    expect(out).toContain("https://example.com/existing");
    expect(out.match(/#cite-1/g)).toHaveLength(1);
    expect(out).toContain("data[1]");
    expect(out).toContain("chart:one");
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

  it("maps duplicate ranks to a canonical citation", () => {
    const tree = { type: "root", children: [{ type: "text", value: "See [3] and [9]" }] };
    remarkCitations(new Map([[1, 1], [3, 1]]))()(tree);
    expect(tree.children).toEqual([
      { type: "text", value: "See " },
      { type: "link", url: "#cite-1", children: [{ type: "text", value: "[1]" }] },
      { type: "text", value: " and [9]" },
    ]);
  });
});

describe("openSourceDocument", () => {
  const endpoint = "/api/knowledge/documents/doc-1/download";
  let target: Window;
  let open: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    vi.mocked(request).mockReset();
    target = {
      opener: window,
      closed: false,
      close: vi.fn(),
      location: { replace: vi.fn() },
      document: document.implementation.createHTMLDocument(),
    } as unknown as Window;
    open = vi.spyOn(window, "open").mockReturnValue(target);
  });

  afterEach(() => vi.restoreAllMocks());

  it("opens and isolates the blank tab synchronously before URL resolution", async () => {
    let resolve!: (data: { url: string }) => void;
    vi.mocked(request).mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    const pending = openSourceDocument(endpoint, "Opening source");
    expect(open).toHaveBeenCalledWith("", "_blank");
    expect(target.opener).toBeNull();
    expect(target.document.querySelector('meta[name="referrer"]')?.getAttribute("content")).toBe("no-referrer");
    expect(target.document.body.textContent).toBe("Opening source");
    expect(target.location.replace).not.toHaveBeenCalled();
    resolve({ url: "https://s3.example.com/file?signature=test" });
    await pending;
    expect(request).toHaveBeenCalledWith("/knowledge/documents/doc-1/download");
    expect(target.location.replace).toHaveBeenCalledWith("https://s3.example.com/file?signature=test");
  });

  it("closes the blank tab and propagates network errors", async () => {
    vi.mocked(request).mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(openSourceDocument(endpoint)).rejects.toThrow("Failed to fetch");
    expect(target.close).toHaveBeenCalledOnce();
    expect(target.location.replace).not.toHaveBeenCalled();
  });

  it("reports blocked popups without issuing a request", async () => {
    open.mockReturnValue(null);
    await expect(openSourceDocument(endpoint)).rejects.toMatchObject({ code: "popup-blocked" });
    expect(request).not.toHaveBeenCalled();
  });

  it.each(["javascript:alert(1)", "data:text/html,hello", "https://user:password@example.com/file"])("rejects an unsafe resolved URL: %s", async (url) => {
    vi.mocked(request).mockResolvedValueOnce({ url });
    await expect(openSourceDocument(endpoint)).rejects.toMatchObject({ code: "invalid-url" });
    expect(target.close).toHaveBeenCalledOnce();
    expect(target.location.replace).not.toHaveBeenCalled();
  });

  it.each(["https://other.example.com/api/knowledge/documents/id/download", "/api/auth/logout"])("rejects an unexpected resolution endpoint: %s", async (url) => {
    await expect(openSourceDocument(url)).rejects.toMatchObject({ code: "invalid-url" });
    expect(open).not.toHaveBeenCalled();
    expect(request).not.toHaveBeenCalled();
  });

  it("does not navigate a tab the user closed while waiting", async () => {
    Object.assign(target, { closed: true });
    vi.mocked(request).mockResolvedValueOnce({ url: "https://s3.example.com/file" });
    await openSourceDocument(endpoint);
    expect(target.location.replace).not.toHaveBeenCalled();
  });
});
