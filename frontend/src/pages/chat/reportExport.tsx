import { renderToStaticMarkup } from "react-dom/server";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { getToken, tryRefresh } from "@/lib/api";
import { dedupeSources, linkifyCitations, stripTrailingSourcesBlock, type SourceInfo } from "@/pages/chat/citations";
import { chatUrlTransform, openContentWindow, safeDocumentUrl } from "./externalContent";

type ChartImages = Record<string, string>;

function deriveTitle(content: string): string {
  const firstHeading = content.match(/^#\s+(.+)$/m);
  if (firstHeading) return firstHeading[1].trim();
  const firstLine = content.split("\n").find((l) => l.trim());
  return (firstLine || "Report").trim().slice(0, 120);
}

/** Builds the export-ready markdown for a message */
export function buildExportMarkdown(
  content: string,
  sources: SourceInfo[] | undefined
): { title: string; markdown: string } {
  const { dedupedSources, rankMap } = dedupeSources(sources);
  const trimmed = stripTrailingSourcesBlock(content, dedupedSources.length > 0);
  const withRealLinks = linkifyCitations(
    trimmed,
    rankMap,
    (rank) => safeDocumentUrl(dedupedSources.find((s) => s.rank === rank)?.url) ?? null
  );

  let markdown = withRealLinks;
  if (dedupedSources.length > 0) {
    const refs = dedupedSources
      .map((s) => {
        const url = safeDocumentUrl(s.url);
        const label = s.title.replace(/[\\[\]<>*_`]/g, "\\$&").replace(/[\r\n]+/g, " ");
        return url ? `${s.rank}. [${label}](<${url}>)` : `${s.rank}. ${label}`;
      })
      .join("\n");
    markdown += `\n\n## References\n\n${refs}\n`;
  }

  return { title: deriveTitle(content), markdown };
}

const CHART_SRC_RE = /!\[[^\]]*\]\((chart:[^)\s]+)\)/g;

/** Ordered, deduplicated `chart:` image srcs referenced by the markdown. */
export function extractChartSrcs(markdown: string): string[] {
  const srcs: string[] = [];
  for (const match of markdown.matchAll(CHART_SRC_RE)) {
    if (!srcs.includes(match[1])) srcs.push(match[1]);
  }
  return srcs;
}

/** Render saved Plotly figures to PNG data URLs, keyed by their `chart:` src.
 *
 * Charts only exist as plotly JSON on the client, so exports rasterize them
 * here instead of shipping dead `chart:` refs. plotly.js is imported lazily:
 * it is a multi-MB bundle that nothing needs until the user clicks export.
 */
export async function renderChartImages(
  chartData: Record<string, unknown> | null | undefined,
  chartSrcs: string[],
): Promise<ChartImages> {
  const images: ChartImages = {};
  if (!chartData || chartSrcs.length === 0) return images;
  // dist/plotly is the prebuilt bundle react-plotly.js already loads; the bare
  // specifier resolves to the raw lib/ sources, which Vite treats as a second
  // plotly instance.
  const Plotly = (await import("plotly.js/dist/plotly")).default;
  for (const src of chartSrcs) {
    const id = src.slice("chart:".length);
    const chart = chartData[id] as { data?: unknown; layout?: Record<string, unknown> } | undefined;
    if (!chart?.data) continue;
    try {
      images[src] = await Plotly.toImage(
        {
          data: chart.data,
          layout: { ...chart.layout, autosize: false, paper_bgcolor: "#ffffff", plot_bgcolor: "#ffffff" },
        } as Parameters<typeof Plotly.toImage>[0],
        { format: "png", width: 960, height: 540, scale: 2 }
      );
    } catch {
      // A chart that fails to rasterize still gets its alt-text placeholder.
    }
  }
  return images;
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

const HTML_REPORT_STYLES = `
  body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 860px; margin: 40px auto; padding: 0 24px 80px; color: #18181b; line-height: 1.65; }
  h1, h2, h3 { font-weight: 700; margin-top: 1.6em; margin-bottom: 0.5em; }
  h1 { font-size: 1.8rem; } h2 { font-size: 1.4rem; border-bottom: 1px solid #e4e4e7; padding-bottom: 0.3em; } h3 { font-size: 1.15rem; }
  p { margin: 0.8em 0; }
  table { border-collapse: collapse; width: 100%; margin: 1em 0; font-size: 0.9rem; }
  th, td { border: 1px solid #d4d4d8; padding: 8px 12px; text-align: left; vertical-align: top; }
  th { background: #f4f4f5; }
  a { color: #2563eb; text-decoration: none; }
  a:hover { text-decoration: underline; }
  code { background: #f4f4f5; padding: 0.15em 0.4em; border-radius: 3px; font-size: 0.9em; }
  ul, ol { padding-left: 1.4em; }
  li { margin: 0.3em 0; }
  img { max-width: 100%; }
  @media print { img { break-inside: avoid; } }
`;

function renderReportBody(markdown: string, images: ChartImages): string {
  return renderToStaticMarkup(
    <ReactMarkdown
      remarkPlugins={[remarkGfm]}
      urlTransform={chatUrlTransform}
      components={{
        a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{children}</a>,
        img: ({ src, alt }) => {
          const embedded = typeof src === "string" && src.startsWith("chart:") ? images[src] : undefined;
          return embedded?.startsWith("data:image/png;base64,")
            ? <img src={embedded} alt={alt ?? ""} />
            : alt ? <span>{alt}</span> : null;
        },
      }}
    >
      {markdown}
    </ReactMarkdown>
  );
}

export function downloadReportAsHtml(title: string, markdown: string, images: ChartImages = {}): void {
  const body = renderReportBody(markdown, images);
  const escapedTitle = title.replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]!);
  const html = `<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n<meta name="referrer" content="no-referrer">\n<title>${escapedTitle}</title>\n<style>${HTML_REPORT_STYLES}</style>\n</head>\n<body>\n${body}\n</body>\n</html>`;
  triggerDownload(new Blob([html], { type: "text/html" }), `${title}.html`);
}

/** Open a print-ready window so the user can save the report as PDF via the
 * browser's own print dialog -- chart PNGs are embedded, so they print too. */
export function openReportForPrint(title: string, markdown: string, images: ChartImages = {}, target?: Window): void {
  const body = renderReportBody(markdown, images);
  const win = target ?? openContentWindow(title);
  if (win.closed) return;
  win.document.open();
  win.document.write(`<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n<meta name="referrer" content="no-referrer">\n<style>${HTML_REPORT_STYLES}</style>\n</head>\n<body>\n${body}\n</body>\n</html>`);
  win.document.title = title;
  win.document.close();
  win.focus();
  window.setTimeout(() => win.print(), 300);
}

export async function downloadReportAsDocx(title: string, markdown: string, images: ChartImages = {}): Promise<void> {
  // Raw fetch rather than request() because the response is a blob, so the
  // 401 refresh-and-retry that request() does for JSON calls is mirrored here.
  const post = () => {
    const token = getToken();
    return fetch("/api/chat/export/docx", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ title, markdown, ...(Object.keys(images).length ? { images } : {}) }),
    });
  };
  let res = await post();
  if (res.status === 401 && (await tryRefresh())) res = await post();
  if (!res.ok) {
    throw new Error(`Export failed (${res.status})`);
  }
  const blob = await res.blob();
  triggerDownload(blob, `${title}.docx`);
}
