import { request } from "@/lib/api-client";
import { unified } from "unified";
import remarkParse from "remark-parse";
import remarkStringify from "remark-stringify";
import remarkGfm from "remark-gfm";
import { transformCitations } from "./remarkCitations";
import { ContentOpenError, openContentWindow, safeDocumentUrl } from "./externalContent";

export interface SourceInfo {
  rank: number;
  title: string;
  id: string;
  url: string | null;
  download_url?: string | null;
}

export async function openSourceDocument(downloadUrl: string, pendingTitle = "Opening source…"): Promise<void> {
  const endpoint = new URL(downloadUrl, window.location.origin);
  if (endpoint.origin !== window.location.origin || !/^\/api\/(?:knowledge\/documents\/[^/]+|projects\/[^/]+\/files\/[^/]+)\/download$/.test(endpoint.pathname)) {
    throw new ContentOpenError("invalid-url");
  }
  const target = openContentWindow(pendingTitle);
  try {
    // Keep the bearer-authenticated JSON request; navigation cannot add its header.
    const data = await request<{ url: string }>(endpoint.pathname.replace(/^\/api/, ""));
    const destination = safeDocumentUrl(data.url);
    if (!destination) throw new ContentOpenError("invalid-url");
    if (!target.closed) target.location.replace(destination);
  } catch (error) {
    target.close();
    throw error;
  }
}

export function linkifyCitations(
  content: string,
  rankMap: Map<number, number>,
  hrefFor: (rank: number) => string | null = (r) => `#cite-${r}`
): string {
  const processor = unified().use(remarkParse).use(remarkGfm).use(remarkStringify, { bullet: "-" });
  const tree = processor.parse(content);
  const changed = transformCitations(tree, rankMap, hrefFor, (rank) => String(rank));
  return changed ? processor.stringify(tree).trimEnd() : content;
}

export function dedupeSources(sources: SourceInfo[] | undefined): {
  dedupedSources: SourceInfo[];
  rankMap: Map<number, number>;
} {
  // Keyed by stable source id (falling back to title): two documents sharing
  // a title are different sources and must never collapse into one.
  const byKey = new Map<string, SourceInfo>();
  const dedupedSources: SourceInfo[] = [];
  const rankMap = new Map<number, number>();

  for (const s of sources ?? []) {
    const key = s.id || s.title;
    const existing = byKey.get(key);
    if (existing) {
      rankMap.set(s.rank, existing.rank);
    } else {
      byKey.set(key, s);
      rankMap.set(s.rank, s.rank);
      dedupedSources.push(s);
    }
  }

  return { dedupedSources, rankMap };
}

export function stripTrailingSourcesBlock(content: string, hasSources: boolean): string {
  if (!hasSources) return content;
  const lines = content.split("\n");
  let i = lines.length - 1;
  while (i >= 0 && lines[i].trim() === "") i--;
  let citationLines = 0;
  while (i >= 0 && /^\[\d+\]/.test(lines[i].trim())) {
    citationLines++;
    i--;
  }
  if (citationLines === 0) return content;
  while (i >= 0 && lines[i].trim() === "") i--;
  if (i >= 0 && /^(#{1,6}\s*)?(\*\*)?sources:?(\*\*)?$/i.test(lines[i].trim())) {
    return lines.slice(0, i).join("\n").trimEnd();
  }
  return content;
}
