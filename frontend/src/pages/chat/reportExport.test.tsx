import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { buildExportMarkdown, downloadReportAsDocx, downloadReportAsHtml, extractChartSrcs, openReportForPrint } from "./reportExport";
import type { SourceInfo } from "./citations";

vi.mock("@/lib/api", () => ({
  getToken: vi.fn(() => "test-token"),
  tryRefresh: vi.fn(() => Promise.resolve(false)),
}));

describe("buildExportMarkdown", () => {
  it("relinks a citation to the matching source's real URL", () => {
    const sources: SourceInfo[] = [{ rank: 1, title: "Doc A", id: "a", url: "https://example.com/a" }];
    const { markdown } = buildExportMarkdown("See the policy [1] for details.", sources);
    expect(markdown).toContain("[1](https://example.com/a)");
  });

  it("leaves a citation as plain bracket text when the source has no URL", () => {
    const sources: SourceInfo[] = [{ rank: 1, title: "Internal Doc", id: "a", url: null }];
    const { markdown } = buildExportMarkdown("See [1] for details.", sources);
    expect(markdown).toContain("[1]");
    expect(markdown).not.toContain("[1](");
  });

  it("appends a numbered References section built from the deduped sources", () => {
    const sources: SourceInfo[] = [
      { rank: 1, title: "Doc A", id: "a", url: "https://example.com/a" },
      { rank: 2, title: "Doc B", id: "b", url: null },
    ];
    const { markdown } = buildExportMarkdown("Findings [1] and [2].", sources);
    expect(markdown).toContain("## References");
    expect(markdown).toContain("1. [Doc A](<https://example.com/a>)");
    expect(markdown).toContain("2. Doc B");
  });

  it("dedupes sources cited under different ranks but the same source id", () => {
    const sources: SourceInfo[] = [
      { rank: 1, title: "Same Doc", id: "a", url: "https://example.com/a" },
      { rank: 2, title: "Same Doc", id: "a", url: "https://example.com/a" },
    ];
    const { markdown } = buildExportMarkdown("First [1] then again [2].", sources);
    expect(markdown).toContain("[1](https://example.com/a)");
    expect(markdown).toContain("then again [1](https://example.com/a)");
    const referenceLines = markdown.split("## References")[1].trim().split("\n");
    expect(referenceLines).toHaveLength(1);
  });

  it("derives the title from the first markdown heading", () => {
    const { title } = buildExportMarkdown("# My Great Report\n\nBody text.", []);
    expect(title).toBe("My Great Report");
  });

  it("falls back to the first line when there is no heading", () => {
    const { title } = buildExportMarkdown("Just a plain sentence with no heading.", []);
    expect(title).toBe("Just a plain sentence with no heading.");
  });

  it("produces no References section when there are no sources", () => {
    const { markdown } = buildExportMarkdown("No citations here.", []);
    expect(markdown).not.toContain("## References");
  });

  it("leaves citations inside existing links alone", () => {
    const sources: SourceInfo[] = [{ rank: 1, title: "Policy", id: "policy", url: "https://example.com/policy" }];
    const { markdown } = buildExportMarkdown("[Existing [1]](https://example.com/original) and actual [1]", sources);
    expect(markdown).toContain("https://example.com/original");
    expect(markdown.match(/\[1\]\(https:\/\/example.com\/policy\)/g)).toHaveLength(1);
  });

  it("does not emit executable source URLs", () => {
    const { markdown } = buildExportMarkdown("Policy [1]", [{ rank: 1, title: "Policy", id: "policy", url: "javascript:alert(1)" }]);
    expect(markdown).not.toContain("javascript:");
  });
});

describe("extractChartSrcs", () => {
  it("returns ordered, deduplicated chart srcs from the markdown", () => {
    const md = "![A](chart:one)\n\n![B](chart:two)\n\nagain ![A2](chart:one)";
    expect(extractChartSrcs(md)).toEqual(["chart:one", "chart:two"]);
  });

  it("returns an empty list when there are no chart refs", () => {
    expect(extractChartSrcs("no charts here")).toEqual([]);
  });
});

describe("downloadReportAsHtml", () => {
  let createObjectURL: ReturnType<typeof vi.fn>;
  let revokeObjectURL: ReturnType<typeof vi.fn>;
  let clickSpy: ReturnType<typeof vi.spyOn>;
  let capturedBlob: Blob | null;

  beforeEach(() => {
    capturedBlob = null;
    createObjectURL = vi.fn((blob: Blob) => {
      capturedBlob = blob;
      return "blob:mock-url";
    });
    revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL });
    clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("builds an HTML blob and triggers a download with the report title as filename", async () => {
    downloadReportAsHtml("My Report", "# My Report\n\nSome content.");

    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(clickSpy).toHaveBeenCalledTimes(1);
    expect(capturedBlob).not.toBeNull();
    expect(capturedBlob!.type).toBe("text/html");

    const text = await capturedBlob!.text();
    expect(text).toContain("<title>My Report</title>");
    expect(text).toContain("Some content.");
  });

  it("embeds chart PNG data urls in place of chart: refs", async () => {
    downloadReportAsHtml(
      "Analysis",
      "![Category Sales](chart:category_sales)",
      { "chart:category_sales": "data:image/png;base64,AAAA" }
    );

    const text = await capturedBlob!.text();
    expect(text).toContain('src="data:image/png;base64,AAAA"');
    expect(text).toContain('alt="Category Sales"');
  });

  it("does not include remote or Markdown-supplied data images", async () => {
    downloadReportAsHtml("Report", "![Remote](https://remote.example/pixel)\n\n![Inline](data:image/png;base64,AAAA)");
    const text = await capturedBlob!.text();
    expect(text).not.toContain("<img");
    expect(text).not.toContain("remote.example");
  });

  it("escapes report titles and suppresses referrers for links", async () => {
    downloadReportAsHtml("</title><script>alert(1)</script>", "[Website](https://example.com)");
    const text = await capturedBlob!.text();
    expect(text).not.toContain("<script>");
    expect(text).toContain("&lt;/title&gt;");
    expect(text).toContain('rel="noopener noreferrer"');
    expect(text).toContain('name="referrer" content="no-referrer"');
  });
});

describe("openReportForPrint", () => {
  afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

  it("reuses the preopened tab and isolates the rendered report", () => {
    vi.useFakeTimers();
    const target = {
      closed: false,
      document: document.implementation.createHTMLDocument(),
      focus: vi.fn(), print: vi.fn(),
    } as unknown as Window;
    const open = vi.spyOn(window, "open");
    openReportForPrint("Report", "[Website](https://example.com)\n\n![Remote](https://remote.example/pixel)", {}, target);
    expect(open).not.toHaveBeenCalled();
    expect(target.document.title).toBe("Report");
    expect(target.document.querySelector("img")).toBeNull();
    expect(target.document.querySelector('meta[name="referrer"]')?.getAttribute("content")).toBe("no-referrer");
    expect(target.document.querySelector("a")?.rel).toBe("noopener noreferrer");
    vi.runAllTimers();
    expect(target.print).toHaveBeenCalledOnce();
  });
});

describe("downloadReportAsDocx", () => {
  let createObjectURL: ReturnType<typeof vi.fn>;
  let clickSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    createObjectURL = vi.fn(() => "blob:mock-url");
    vi.stubGlobal("URL", { ...URL, createObjectURL, revokeObjectURL: vi.fn() });
    clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("posts the export-ready markdown and downloads the returned blob", async () => {
    const mockBlob = new Blob(["docx-bytes"]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, blob: () => Promise.resolve(mockBlob) })
    );

    await downloadReportAsDocx("My Report", "# My Report");

    expect(fetch).toHaveBeenCalledWith(
      "/api/chat/export/docx",
      expect.objectContaining({
        method: "POST",
        headers: expect.objectContaining({ Authorization: "Bearer test-token" }),
        body: JSON.stringify({ title: "My Report", markdown: "# My Report" }),
      })
    );
    expect(clickSpy).toHaveBeenCalledTimes(1);
  });

  it("forwards chart images to the export endpoint", async () => {
    const mockBlob = new Blob(["docx-bytes"]);
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, blob: () => Promise.resolve(mockBlob) })
    );

    const images = { "chart:c1": "data:image/png;base64,AAAA" };
    await downloadReportAsDocx("Analysis", "![C](chart:c1)", images);

    expect(fetch).toHaveBeenCalledWith(
      "/api/chat/export/docx",
      expect.objectContaining({
        body: JSON.stringify({ title: "Analysis", markdown: "![C](chart:c1)", images }),
      })
    );
  });

  it("throws when the backend returns a non-OK response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 500 }));

    await expect(downloadReportAsDocx("My Report", "# My Report")).rejects.toThrow("Export failed (500)");
  });

  it("refreshes an expired token and retries once on a 401", async () => {
    const { getToken, tryRefresh } = await import("@/lib/api");
    const okResponse = { ok: true, status: 200, blob: () => Promise.resolve(new Blob(["docx-bytes"])) };
    vi.stubGlobal(
      "fetch",
      vi.fn()
        .mockResolvedValueOnce({ ok: false, status: 401 })
        .mockResolvedValueOnce(okResponse)
    );
    vi.mocked(tryRefresh).mockResolvedValueOnce(true);
    vi.mocked(getToken).mockReturnValueOnce("expired").mockReturnValueOnce("fresh");

    await downloadReportAsDocx("My Report", "# My Report");

    expect(tryRefresh).toHaveBeenCalledTimes(1);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(vi.mocked(fetch).mock.calls[1][1]?.headers).toMatchObject({ Authorization: "Bearer fresh" });
    expect(clickSpy).toHaveBeenCalledTimes(1);
  });
});
