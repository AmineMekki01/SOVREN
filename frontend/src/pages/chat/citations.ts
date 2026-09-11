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

export function linkifyCitations(
  content: string,
  rankMap: Map<number, number>,
  hrefFor: (rank: number) => string | null = (r) => `#cite-${r}`
): string {
  return content.replace(/\[(\d+)\]/g, (_, n) => {
    const rank = parseInt(n, 10);
    const canonical = rankMap.get(rank);
    if (canonical === undefined) return `[${n}]`;
    const href = hrefFor(canonical);
    return href ? `[${canonical}](${href})` : `[${canonical}]`;
  });
}

export function dedupeSources(sources: SourceInfo[] | undefined): {
  dedupedSources: SourceInfo[];
  rankMap: Map<number, number>;
} {
  const seenTitles = new Set<string>();
  const dedupedSources: SourceInfo[] = [];
  const rankMap = new Map<number, number>();

  for (const s of sources ?? []) {
    if (!seenTitles.has(s.title)) {
      seenTitles.add(s.title);
      const canonicalRank = dedupedSources.length + 1;
      rankMap.set(s.rank, canonicalRank);
      dedupedSources.push({ ...s, rank: canonicalRank });
    } else {
      const canonical = dedupedSources.find((d) => d.title === s.title);
      if (canonical) {
        rankMap.set(s.rank, canonical.rank);
      }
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
