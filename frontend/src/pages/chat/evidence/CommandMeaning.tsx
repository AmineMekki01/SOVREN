import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

/** Explain only simple, recognized forms. This never parses or executes shell code. */
function commandParts(command: string): { text: string; key: string; script?: string }[] {
  if (/[;&|<>\n\r`$\\"']/.test(command)) return [];
  const text = command.trim();
  const npm = text.match(/^npm\s+(?:run\s+([\w:-]+)|(test|start))(?=\s|$)/);
  const base = npm?.[0] ?? text.match(/^(pytest|git\s+(?:diff|status))(?=\s|$)/)?.[0];
  if (!base) return [];
  const parts = [{ text: base, key: npm ? 'npmScript' : base === 'pytest' ? 'pytestCommand' : 'gitInspection', script: npm?.[1] ?? npm?.[2] }];
  const rest = text.slice(base.length).trim();
  if (rest) parts.push({ text: rest, key: rest.startsWith('-- ') ? 'forwardedArguments' : 'commandArguments', script: undefined });
  return parts;
}

export default function CommandMeaning({ command }: { command: string }) {
  const { t } = useTranslation();
  const parts = commandParts(command);
  const [selected, setSelected] = useState(0);
  useEffect(() => { setSelected(0); }, [command]);
  const part = parts[selected] ?? parts[0];
  if (!part) return null;
  return <div className="space-y-2 rounded-lg border border-line bg-card p-3">
    <p className="evidence-label">{t('chat.evidence.commandMeaning')}</p>
    <div role="group" aria-label={t('chat.evidence.commandMeaning')} className="flex flex-wrap gap-2">{parts.map((item, index) => <button key={index} type="button" aria-pressed={selected === index} onClick={() => setSelected(index)} className={`max-w-full break-all rounded border px-2 py-1 font-mono text-[11px] ${selected === index ? 'border-brand bg-brand-soft text-brand' : 'border-line text-secondary'}`}>{item.text}</button>)}</div>
    <p className="text-xs leading-6 text-secondary">{t(`chat.evidence.${part.key}`, { script: part.script })}</p>
  </div>;
}
