import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { buildExportMarkdown, downloadReportAsDocx, downloadReportAsHtml } from "./reportExport";
import type { SourceInfo } from "./citations";

vi.mock("@/lib/api", () => ({
  getToken: () => "test-token",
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
    expect(markdown).toContain("1. [Doc A](https://example.com/a)");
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

  it("throws when the backend returns a non-OK response", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: false, status: 500 }));

    await expect(downloadReportAsDocx("My Report", "# My Report")).rejects.toThrow("Export failed (500)");
  });
});
