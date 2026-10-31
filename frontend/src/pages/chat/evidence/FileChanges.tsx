import { useEffect, useState } from 'react';
import { FileText, Download } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import DiffView from './DiffView';
import { downloadEvidence } from './EvidenceBlock';

/** Split only at actual Git file boundaries; preserve each returned patch verbatim. */
export function patchFiles(diff: string): { path: string; diff: string }[] {
  const starts = [...diff.matchAll(/^diff --git .*$/gm)];
  return starts.map((match, index) => {
    const text = diff.slice(match.index!, starts[index + 1]?.index ?? diff.length);
    const header = /^\+\+\+ (.+)$/m.exec(text)?.[1];
    const fallback = /^--- (.+)$/m.exec(text)?.[1];
    const path = header && header !== '/dev/null' ? header : fallback && fallback !== '/dev/null' ? fallback : match[0];
    return { path: path.replace(/^[ab]\//, ''), diff: text };
  });
}

export default function FileChanges({ diff, files = [], truncated = false }: {
  diff: string; files?: { path: string; status?: string; binary?: boolean }[]; truncated?: boolean;
}) {
  const { t } = useTranslation();
  const patches = patchFiles(diff);
  const paths = [...new Set([...files.map(file => file.path), ...patches.map(file => file.path)])];
  const [selected, setSelected] = useState(paths[0] ?? '');
  useEffect(() => { if (!paths.includes(selected)) setSelected(paths[0] ?? ''); }, [diff, files, selected]);
  const patch = patches.find(file => file.path === selected);
  const selectedDiff = patches.length ? patch?.diff : diff;
  const binary = files.find(file => file.path === selected)?.binary;
  return <section aria-label={t('chat.evidence.changes')} className="@container min-w-0 overflow-hidden rounded-lg border border-line">
    <div className="flex min-w-0 flex-col @3xl:flex-row">
      {!!paths.length && <nav aria-label={t('chat.evidence.changedFiles')} className="max-h-48 shrink-0 overflow-y-auto border-b border-line bg-soft p-2 @3xl:max-h-[60dvh] @3xl:w-56 @3xl:border-b-0 @3xl:border-r">
        <h3 className="evidence-label px-2 py-2">{t('coding.changes', { count: paths.length })}</h3>
        {paths.map(path => <button key={path} type="button" aria-pressed={selected === path} onClick={() => setSelected(path)} className={`flex w-full items-start gap-2 rounded-lg px-3 py-3 text-left text-xs ${path === selected ? 'bg-brand-soft text-brand' : 'text-primary hover:bg-hover'}`}><FileText className="h-4 w-4 shrink-0" /><span className="break-all">{path}</span></button>)}
      </nav>}
      <div className="min-w-0 flex-1 space-y-3 p-3 sm:p-4">
        {selected && <h3 className="break-all text-sm font-semibold text-primary">{selected}</h3>}
        {selectedDiff ? <DiffView diff={selectedDiff} /> : <p className="evidence-note">{t(binary ? 'chat.evidence.binaryFile' : 'chat.evidence.patchUnavailable')}</p>}
      </div>
    </div>
    <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line p-3">
      <p className="evidence-note">{t(truncated ? 'coding.truncated' : 'chat.evidence.recordedPatch')}</p>
      <button type="button" disabled={!diff} className="evidence-small-button" onClick={() => downloadEvidence('workspace.patch', diff, 'text/x-diff')}><Download className="mr-1 inline h-3.5 w-3.5" />{t(truncated ? 'chat.evidence.downloadPartialPatch' : 'chat.evidence.downloadPatch')}</button>
    </footer>
  </section>;
}
