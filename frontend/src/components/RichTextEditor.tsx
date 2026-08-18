import { useEffect, useRef } from "react";
import { useEditor, useEditorState, EditorContent } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import TextAlign from "@tiptap/extension-text-align";
import { Bold, Italic, List, AlignLeft, AlignCenter, AlignRight } from "lucide-react";
import { cn } from "@/components/ui/cn";

interface RichTextEditorProps {
  id: string;
  ariaLabel: string;
  value: string;
  onChange: (value: string) => void;
  maxLength?: number;
  rows?: number;
}

/** An empty editor still serializes to "<p></p>" (or similar), never "" --
 * callers gating a submit button on "did the user type anything" need this
 * instead of value.trim(). */
export function isRichTextEmpty(html: string): boolean {
  return html.replace(/<[^>]*>/g, "").trim().length === 0;
}

interface ToolbarButtonProps {
  label: string;
  active: boolean;
  onClick: () => void;
  children: React.ReactNode;
}

function ToolbarButton({ label, active, onClick, children }: ToolbarButtonProps) {
  return (
    <button
      type="button"
      aria-label={label}
      aria-pressed={active}
      onClick={onClick}
      className={cn(
        "flex h-7 w-7 items-center justify-center border text-secondary transition hover:bg-hover hover:text-primary",
        active ? "border-brand/60 bg-brand-soft text-brand" : "border-line bg-card"
      )}
    >
      {children}
    </button>
  );
}

/** WYSIWYG announcement composer. Stores and emits sanitizer-ready HTML
 * (via editor.getHTML()), not Markdown -- alignment has no Markdown
 * syntax, so supporting it means giving up Markdown's "never contains raw
 * HTML" safety property. `RichTextBody` (the read side) is responsible for
 * sanitizing this HTML with DOMPurify before rendering it -- this
 * component only produces trusted-shape HTML from the editor's own DOM,
 * never from unsanitized third-party input, but the safety boundary now
 * genuinely lives at render time instead of being structurally impossible
 * to violate. `maxLength` isn't enforced live here (accurately truncating
 * serialized HTML mid-edit without corrupting open tags is real work for a
 * "nice to have" cap); the backend's own length validation is the actual
 * enforcement boundary. */
export default function RichTextEditor({ id, ariaLabel, value, onChange, rows = 4 }: RichTextEditorProps) {
  const isInternalChange = useRef(false);

  const editor = useEditor({
    extensions: [StarterKit, TextAlign.configure({ types: ["heading", "paragraph"] })],
    content: value,
    editorProps: {
      attributes: { id, role: "textbox", "aria-multiline": "true", "aria-label": ariaLabel },
    },
    onUpdate: ({ editor }) => {
      isInternalChange.current = true;
      onChange(editor.getHTML());
    },
  });

  const toolbarState = useEditorState({
    editor,
    selector: ({ editor }) =>
      editor
        ? {
            bold: editor.isActive("bold"),
            italic: editor.isActive("italic"),
            bulletList: editor.isActive("bulletList"),
            alignLeft: editor.isActive({ textAlign: "left" }),
            alignCenter: editor.isActive({ textAlign: "center" }),
            alignRight: editor.isActive({ textAlign: "right" }),
          }
        : null,
  });

  // Only push an external `value` change into the editor -- e.g. the
  // composer clearing the field after a successful send. Skip the sync
  // when this render was caused by the editor's own onUpdate roundtripping
  // through the parent's state: re-applying a value snapshot from a render
  // that hasn't caught up with the very latest keystrokes yet resets the
  // cursor mid-type and drops/scrambles whatever gets typed next.
  useEffect(() => {
    if (isInternalChange.current) {
      isInternalChange.current = false;
      return;
    }
    if (!editor) return;
    if (editor.getHTML() !== value) {
      editor.commands.setContent(value);
    }
  }, [value, editor]);

  return (
    <div>
      <div className="mb-1.5 flex gap-1">
        <ToolbarButton label="Bold" active={!!toolbarState?.bold} onClick={() => editor?.chain().focus().toggleBold().run()}>
          <Bold className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton label="Italic" active={!!toolbarState?.italic} onClick={() => editor?.chain().focus().toggleItalic().run()}>
          <Italic className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton label="Bullet list" active={!!toolbarState?.bulletList} onClick={() => editor?.chain().focus().toggleBulletList().run()}>
          <List className="h-3.5 w-3.5" />
        </ToolbarButton>
        <div className="mx-1 w-px bg-line" />
        <ToolbarButton label="Align left" active={!!toolbarState?.alignLeft} onClick={() => editor?.chain().focus().setTextAlign("left").run()}>
          <AlignLeft className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton label="Align center" active={!!toolbarState?.alignCenter} onClick={() => editor?.chain().focus().setTextAlign("center").run()}>
          <AlignCenter className="h-3.5 w-3.5" />
        </ToolbarButton>
        <ToolbarButton label="Align right" active={!!toolbarState?.alignRight} onClick={() => editor?.chain().focus().setTextAlign("right").run()}>
          <AlignRight className="h-3.5 w-3.5" />
        </ToolbarButton>
      </div>
      {/* EditorContent's actual contenteditable child only sizes itself to its
          text, not to this wrapper's min-height -- without the manual focus
          forwarding below, clicking the padded empty space beneath a short
          line does nothing, which reads as "the field only works if I click
          exactly on the text." */}
      <div
        data-testid="rich-text-editor-surface"
        onClick={(e) => {
          if (e.target === e.currentTarget) {
            editor?.chain().focus("end").run();
          }
        }}
        style={{ minHeight: `${rows * 1.5}rem` }}
        className="prose-chat cursor-text border border-line bg-card px-3 py-2 text-sm text-primary transition focus-within:border-brand/60 [&_.ProseMirror]:outline-none"
      >
        <EditorContent editor={editor} />
      </div>
    </div>
  );
}
