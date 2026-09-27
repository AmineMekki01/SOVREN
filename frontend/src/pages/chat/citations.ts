import { request } from "@/lib/api-client";

export interface SourceInfo {
  rank: number;
  title: string;
  id: string;
  url: string | null;
  download_url?: string | null;
}

export async function openSourceDocument(downloadUrl: string): Promise<void> {
  const data = await request<{ url: string }>(downloadUrl.replace(/^\/api/, ""));
  window.open(data.url, "_blank", "noopener,noreferrer");
}

const CODE_SEGMENTS_RE = /(```[\s\S]*?```|`[^`\n]+`)/g;

export function linkifyCitations(
  content: string,
  rankMap: Map<number, number>,
  hrefFor: (rank: number) => string | null = (r) => `#cite-${r}`
): string {
  // Skip code segments -- a [1] inside code is literal, not a citation.
  return content
    .split(CODE_SEGMENTS_RE)
    .map((seg, i) =>
      i % 2 === 1
        ? seg
        : seg.replace(/\[(\d+)\]/g, (_, n) => {
            const rank = parseInt(n, 10);
            const canonical = rankMap.get(rank);
            if (canonical === undefined) return `[${n}]`;
            const href = hrefFor(canonical);
            return href ? `[${canonical}](${href})` : `[${canonical}]`;
          })
    )
    .join("");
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
