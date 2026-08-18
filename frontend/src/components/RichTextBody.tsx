import DOMPurify from "dompurify";

const ALLOWED_TAGS = ["p", "strong", "em", "ul", "ol", "li", "br"];
const ALLOWED_ATTR = ["style"];

export default function RichTextBody({ children }: { children: string }) {
  const clean = DOMPurify.sanitize(children, { ALLOWED_TAGS, ALLOWED_ATTR });
  return <div className="prose-chat text-sm leading-relaxed" dangerouslySetInnerHTML={{ __html: clean }} />;
}
