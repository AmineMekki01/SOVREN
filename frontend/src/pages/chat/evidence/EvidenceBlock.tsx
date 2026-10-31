import { useEffect, useState } from 'react';
import { Check, Copy, Download } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export function downloadEvidence(name: string, text: string, type = 'text/plain') {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement('a');
  link.href = url; link.download = name; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function EvidenceBlock({ title, text, filename = 'agent-output.txt', dark = false }: {
  title: string; text: string; filename?: string; dark?: boolean;
}) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  useEffect(() => { setCopied(false); setCopyError(false); }, [text]);
  return <div className="overflow-hidden rounded-lg border border-line">
    <div className="flex items-center gap-2 border-b border-line bg-card px-3 py-2 text-xs text-secondary">
      <span className="min-w-0 flex-1 font-medium">{title}</span>
      <button type="button" aria-label={t('chat.evidence.copy', { label: title })} className="evidence-icon-button" onClick={async () => {
        try { await navigator.clipboard.writeText(text); setCopied(true); setCopyError(false); }
        catch { setCopyError(true); }
      }}>{copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}</button>
      <button type="button" aria-label={t('chat.evidence.download', { label: title })} className="evidence-icon-button" onClick={() => downloadEvidence(filename, text)}><Download className="h-3.5 w-3.5" /></button>
    </div>
    <pre tabIndex={0} aria-label={title} className={`m-0 max-h-[55dvh] overflow-auto whitespace-pre-wrap break-words p-3 font-mono text-xs leading-7 ${dark ? 'bg-[#1c2230] text-slate-100' : 'bg-canvas text-primary'}`}>{text}</pre>
    {copyError && <p role="status" className="border-t border-line p-2 text-xs text-secondary">{t('chat.evidence.copyUnavailable')}</p>}
  </div>;
}
