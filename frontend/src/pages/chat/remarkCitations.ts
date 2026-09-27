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

const CITE_RE = /\[(\d+)\]/g;
const SKIP_TYPES = new Set([
  "link",
  "linkReference",
  "code",
  "inlineCode",
  "html",
  "definition",
]);

function splitCitations(value: string, validRanks: ReadonlySet<number>): MdastNode[] {
  const out: MdastNode[] = [];
  let last = 0;
  for (const m of value.matchAll(CITE_RE)) {
    const rank = Number(m[1]);
    if (!validRanks.has(rank)) continue;
    if (m.index > last) out.push({ type: "text", value: value.slice(last, m.index) });
    out.push({
      type: "link",
      url: `#cite-${rank}`,
      children: [{ type: "text", value: m[0] }],
    });
    last = m.index + m[0].length;
  }
  if (last < value.length) out.push({ type: "text", value: value.slice(last) });
  return out.length ? out : [{ type: "text", value }];
}

export function remarkCitations(validRanks: ReadonlySet<number>) {
  return () => {
    const transform = (node: MdastNode): void => {
      if (!node.children) return;
      const next: MdastNode[] = [];
      for (const child of node.children) {
        if (SKIP_TYPES.has(child.type)) {
          next.push(child);
        } else if (child.type === "text" && child.value?.includes("[")) {
          next.push(...splitCitations(child.value, validRanks));
        } else {
          transform(child);
          next.push(child);
        }
      }
      node.children = next;
    };
    return (tree: MdastNode) => transform(tree);
  };
}
