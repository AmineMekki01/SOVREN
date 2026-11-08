import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

type Row = { text: string; kind: 'add' | 'remove' | 'meta' | 'context'; before?: number; after?: number };
export function diffRows(diff: string): Row[] {
  let before: number | undefined, after: number | undefined;
  return diff.split('\n').map(text => {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(text);
    if (hunk) { before = Number(hunk[1]); after = Number(hunk[2]); }
    const meta = !!hunk || /^(diff |index |---|\+\+\+|\\ |new file|deleted file|old mode|new mode|similarity |rename |Binary )/.test(text);
    if (meta) return { text, kind: 'meta' };
    if (text.startsWith('+')) return { text, kind: 'add', after: after === undefined ? undefined : after++ };
    if (text.startsWith('-')) return { text, kind: 'remove', before: before === undefined ? undefined : before++ };
    if (text.startsWith(' ')) return { text, kind: 'context', before: before === undefined ? undefined : before++, after: after === undefined ? undefined : after++ };
    return { text, kind: 'meta' };
  });
}

/** Pair recorded replacement blocks, leaving blank rows for unmatched additions/deletions. */
export function comparisonRows(rows: Row[]): { before?: Row; after?: Row }[] {
  const paired: {before?: Row; after?: Row}[] = [];
  for (let index = 0; index < rows.length; index++) {
    const row = rows[index];
    if (row.kind === 'remove' || row.kind === 'add') {
      const removed: Row[] = [], added: Row[] = [];
      while (rows[index]?.kind === 'remove') removed.push(rows[index++]);
      while (rows[index]?.kind === 'add') added.push(rows[index++]);
      index--;
      for (let pair = 0; pair < Math.max(removed.length, added.length); pair++) paired.push({before: removed[pair], after: added[pair]});
    } else paired.push({before: row, after: row});
  }
  return paired;
}

/** Show actual patch lines with intact whitespace; never reconstruct a final file. */
export default function DiffView({ diff }: { diff: string }) {
  const { t } = useTranslation();
  const [split, setSplit] = useState(false);
  const beforePane = useRef<HTMLDivElement>(null), afterPane = useRef<HTMLDivElement>(null);
  const rows = diffRows(diff);
  const pairs = comparisonRows(rows);
  const style = (row?: Row) => row?.kind === 'add' ? 'bg-success-soft text-success' : row?.kind === 'remove' ? 'bg-danger-soft text-danger' : row?.kind === 'meta' ? 'bg-brand-soft text-secondary' : 'text-primary';
  const number = (n?: number) => <span aria-hidden="true" className="inline-block w-9 shrink-0 select-none text-right text-secondary">{n ?? ''}</span>;
  const line = (row: Row | undefined, side?: 'before' | 'after') => <div className={`flex min-h-6 min-w-max gap-3 px-2 ${style(row)}`}>
    {row?.kind !== 'meta' && <span className="sticky left-0 z-10 flex shrink-0 gap-3 bg-inherit pr-2">{side ? number(row?.[side]) : <>{number(row?.before)}{number(row?.after)}</>}</span>}
    <span className="whitespace-pre [overflow-wrap:normal]">{row?.text || ' '}{'\n'}</span>
  </div>;
  return <div className="min-w-0 space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div role="group" aria-label={t('chat.evidence.diffView')} className="inline-flex rounded-md border border-line bg-soft p-1">
        {[false, true].map(value => <button key={String(value)} type="button" aria-pressed={split === value} onClick={() => setSplit(value)} className={`rounded px-3 py-1.5 text-xs ${split === value ? 'bg-card text-primary shadow-sm' : 'text-secondary'}`}>{t(value ? 'chat.evidence.split' : 'chat.evidence.unified')}</button>)}
      </div>
      <span className="flex gap-3 font-mono text-xs" aria-label={t('chat.evidence.recordedLineCounts')}><span className="text-success">+{rows.filter(row=>row.kind==='add').length}</span><span className="text-danger">−{rows.filter(row=>row.kind==='remove').length}</span></span>
    </div>
    <div aria-label={t('coding.diff')} className="min-w-0 overflow-x-auto rounded-lg border border-line bg-canvas font-mono text-xs leading-6">
      {split ? <div className="grid min-w-[640px] grid-cols-2 divide-x divide-line">
        {(['before','after'] as const).map(side => <div key={side} className="min-w-0">
          <div className="border-b border-line bg-card px-3 py-2 font-medium text-secondary">{t(`chat.evidence.${side}`)}</div>
          <div ref={side === 'before' ? beforePane : afterPane} tabIndex={0} aria-label={t(`chat.evidence.${side}`)} className="max-h-[65dvh] overflow-auto" onScroll={event => {
            const other = side === 'before' ? afterPane.current : beforePane.current;
            if (other && other.scrollTop !== event.currentTarget.scrollTop) other.scrollTop = event.currentTarget.scrollTop;
          }}><div className="min-w-max">{pairs.map((pair,index)=><div key={index}>{line(pair[side],side)}</div>)}</div></div>
        </div>)}
      </div> : <div tabIndex={0} aria-label={t('chat.evidence.unified')} className="max-h-[65dvh] overflow-auto"><div className="min-w-max">{rows.map((row,index)=><div key={index}>{line(row)}</div>)}</div></div>}
    </div>
  </div>;
}
