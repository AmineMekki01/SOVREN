import { yaml as yamlLang } from "@codemirror/lang-yaml";
import CodeMirror from "@uiw/react-codemirror";
import { AlertTriangle } from "lucide-react";

interface Props {
  value: string;
  onChange: (next: string) => void;
  error?: string | null;
}

const extensions = [yamlLang()];

export default function YamlEditorPanel({ value, onChange, error }: Props) {
  return (
    <div className="flex h-full flex-col gap-2 p-4">
      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-danger/30 bg-danger-soft px-3 py-2 text-xs text-danger">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          <span className="whitespace-pre-wrap">{error}</span>
        </div>
      )}
      <div className="flex-1 overflow-auto rounded-xl border border-line/60 bg-card">
        <CodeMirror
          value={value}
          height="100%"
          theme="dark"
          extensions={extensions}
          onChange={onChange}
          basicSetup={{ lineNumbers: true, foldGutter: true, highlightActiveLine: false }}
        />
      </div>
    </div>
  );
}
