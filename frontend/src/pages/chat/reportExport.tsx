import { renderToStaticMarkup } from "react-dom/server";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { getToken } from "@/lib/api";
import { dedupeSources, linkifyCitations, stripTrailingSourcesBlock, type SourceInfo } from "@/pages/chat/citations";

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
    (rank) => dedupedSources.find((s) => s.rank === rank)?.url ?? null
  );

  let markdown = withRealLinks;
  if (dedupedSources.length > 0) {
    const refs = dedupedSources
      .map((s) => (s.url ? `${s.rank}. [${s.title}](${s.url})` : `${s.rank}. ${s.title}`))
      .join("\n");
    markdown += `\n\n## References\n\n${refs}\n`;
  }

  return { title: deriveTitle(content), markdown };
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
`;

export function downloadReportAsHtml(title: string, markdown: string): void {
  const body = renderToStaticMarkup(<ReactMarkdown remarkPlugins={[remarkGfm]}>{markdown}</ReactMarkdown>);
  const html = `<!DOCTYPE html>\n<html>\n<head>\n<meta charset="utf-8">\n<title>${title}</title>\n<style>${HTML_REPORT_STYLES}</style>\n</head>\n<body>\n${body}\n</body>\n</html>`;
  triggerDownload(new Blob([html], { type: "text/html" }), `${title}.html`);
}

export async function downloadReportAsDocx(title: string, markdown: string): Promise<void> {
  const token = getToken();
  const res = await fetch("/api/chat/export/docx", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ title, markdown }),
  });
  if (!res.ok) {
    throw new Error(`Export failed (${res.status})`);
  }
  const blob = await res.blob();
  triggerDownload(blob, `${title}.docx`);
}
