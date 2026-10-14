/**
 * Remark plugin that turns [n] markers into citation links -- but only where
 * they can actually be citations. Operating on the parsed AST means [n] in
 * code blocks, inline code, HTML, or existing links is never touched, and a
 * marker whose rank isn't in the registry stays literal text.
 */

interface MdastNode {
  type: string;
  value?: string;
  url?: string;
  children?: MdastNode[];
}

type CitationRanks = ReadonlyMap<number, number> | ReadonlySet<number>;
type CitationHref = (rank: number) => string | null;
type CitationLabel = (rank: number) => string;

const CITE_RE = /\[(\d+)\]/g;
const SKIP_TYPES = new Set([
  "link",
  "linkReference",
  "code",
  "inlineCode",
  "html",
  "definition",
]);

function splitCitations(value: string, ranks: CitationRanks, hrefFor: CitationHref, labelFor: CitationLabel): MdastNode[] {
  const out: MdastNode[] = [];
  let last = 0;
  for (const m of value.matchAll(CITE_RE)) {
    const rank = Number(m[1]);
    const canonical = "get" in ranks ? ranks.get(rank) : ranks.has(rank) ? rank : undefined;
    if (canonical === undefined) continue;
    if (m.index > last) out.push({ type: "text", value: value.slice(last, m.index) });
    const href = hrefFor(canonical);
    out.push(href ? {
      type: "link",
      url: href,
      children: [{ type: "text", value: labelFor(canonical) }],
    } : { type: "text", value: `[${canonical}]` });
    last = m.index + m[0].length;
  }
  if (last < value.length) out.push({ type: "text", value: value.slice(last) });
  return out.length ? out : [{ type: "text", value }];
}

export function transformCitations(
  tree: MdastNode,
  ranks: CitationRanks,
  hrefFor: CitationHref = (rank) => `#cite-${rank}`,
  labelFor: CitationLabel = (rank) => `[${rank}]`,
): boolean {
  let changed = false;
  const transform = (node: MdastNode): void => {
    if (!node.children) return;
    const next: MdastNode[] = [];
    for (const child of node.children) {
      if (SKIP_TYPES.has(child.type)) {
        next.push(child);
      } else if (child.type === "text" && child.value?.includes("[")) {
        const replacements = splitCitations(child.value, ranks, hrefFor, labelFor);
        changed ||= replacements.some((part) => part.type === "link" || part.value !== child.value);
        next.push(...replacements);
      } else {
        transform(child);
        next.push(child);
      }
    }
    node.children = next;
  };
  transform(tree);
  return changed;
}

export function remarkCitations(ranks: CitationRanks) {
  return () => (tree: MdastNode) => { transformCitations(tree, ranks); };
}
