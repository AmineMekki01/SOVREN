import { Check, ChevronDown, CircleAlert, Code2, FileText, Loader2, Search, Terminal } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { StepPayload } from '../hooks/useChatStream';
import { activityImageSource, isLocalScreenshot } from '../evidence/EvidenceImage';

// Older runtime turns persisted the bounded 8,000-character result preview as
// the activity output. A preview cut inside a successful JSON payload was
// parsed as an error and shown as a failed action. Repair those known successful
// prefixes while restoring history; new events carry the executor's error flag.
const LEGACY_SUCCESS_PREFIXES: Record<string, string> = {
  review: '{"revision"',
  read: '{"content"',
  list: '{"files"',
  search: '{"matches"',
};

function restoreActivity(entry: StepPayload): StepPayload {
  const prefix = LEGACY_SUCCESS_PREFIXES[entry.operation ?? ''];
  if (entry.status !== 'failed' || !prefix || !entry.output?.trimStart().startsWith(prefix)) return entry;
  return { ...entry, status: 'completed', truncated: true };
}

function browserResult(entry: StepPayload): Record<string, unknown> | null {
  if (!entry.operation?.startsWith('browser_') || !entry.output) return null;
  try {
    const value = JSON.parse(entry.output);
    return value && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : null;
  } catch {
    return null;
  }
}

function browserText(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

export function visibleActivities(steps: StepPayload[]): StepPayload[] {
  const byId = new Map<string, StepPayload>();
  let anonymous = 0;
  for (const step of steps) {
    if (step.step !== 'coding_activity' || step.operation === 'update_plan') continue;
    const activity = restoreActivity(step);
    byId.set(activity.id ?? `activity-${anonymous++}`, activity);
  }
  return [...byId.values()];
}

/** Observable work and public progress notes; intentionally no reasoning trace. */
export default function CodingActivity({ steps, streaming, stopped = false, onInspect }: {
  steps: StepPayload[]; streaming: boolean; stopped?: boolean; onInspect?: (entry: StepPayload) => void;
}) {
  const { t } = useTranslation();
  const actions = visibleActivities(steps);
  if (!actions.length && !streaming) return null;
  const failed = actions.filter(step => step.status === 'failed').length;
  const blocked = actions.filter(step => step.status === 'blocked').length;
  const current = actions.at(-1);
  if (onInspect) return <CodingTimeline actions={actions} streaming={streaming} onInspect={onInspect} />;
  return <section aria-label={t('coding.activity')} className="not-prose mb-5 space-y-3 text-sm">
    <div role="status" aria-live="polite" aria-atomic="true" className="flex items-center gap-2 text-xs text-secondary">
      {streaming ? <Loader2 aria-hidden="true" className="h-3.5 w-3.5 motion-safe:animate-spin" /> : <Code2 aria-hidden="true" className="h-3.5 w-3.5" />}
      {streaming ? t('coding.activityWorking') : t('coding.activitySummary', { count: actions.length, failed })}
      {blocked > 0 && <span>· {t('coding.activityBlockedCount', { count: blocked })}</span>}
      <span className="sr-only">{streaming && current ? current.detail || current.path || current.operation : stopped ? t('coding.activityInterrupted') : ''}</span>
    </div>
    <ol className="list-none space-y-3 p-0">
      {actions.map((entry, index) => {
        const isBrowser = Boolean(entry.operation?.startsWith('browser_'));
        const browser = browserResult(entry);
        const browserConsole = Array.isArray(browser?.console) ? browser.console : [];
        const browserNetwork = Array.isArray(browser?.network) ? browser.network : [];
        const status = ['running','queued'].includes(entry.job_state || '') ? 'started' : entry.status === 'running' && !streaming ? 'interrupted' : entry.status || 'running';
        const emptyOutput = status === 'running' ? 'coding.activityWaiting' : status === 'interrupted' ? 'coding.activityInterrupted'
          : status === 'completed' && entry.operation === 'list' ? 'coding.activityEmptyList'
          : status === 'completed' && entry.operation === 'instructions' && entry.instructions_complete && !entry.instructions?.length
            ? 'coding.activityNoInstructions' : 'coding.noOutput';
        const needsAttention = status === 'failed' || status === 'blocked';
        const Icon = needsAttention || status === 'interrupted' ? CircleAlert : status === 'completed' ? Check : Loader2;
        return <li key={entry.id ?? index}>
          <details className="group overflow-hidden rounded-xl border border-line bg-card" open={needsAttention ? true : undefined}>
            <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 px-3 py-2.5 text-primary marker:hidden focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand">
              {entry.operation === 'command' ? <Terminal aria-hidden="true" className="h-4 w-4 shrink-0 text-secondary" /> : <FileText aria-hidden="true" className="h-4 w-4 shrink-0 text-secondary" />}
              <span className="min-w-0 flex-1 break-words font-medium">{t(`coding.operation.${entry.operation}`, { defaultValue: entry.operation })}{entry.path ? ` · ${entry.path}` : entry.detail ? ` · ${entry.detail}` : ''}</span>
              <span className={`flex items-center gap-1.5 text-xs ${needsAttention ? 'text-danger' : 'text-secondary'}`}><Icon aria-hidden="true" className={`h-3.5 w-3.5 ${status === 'running' ? 'motion-safe:animate-spin' : ''}`} />{t(`coding.activityStatus.${status}`)}</span>
              {entry.exit_code !== undefined && <span className="text-xs text-secondary">{t('coding.activityExit', { code: entry.exit_code })}</span>}
              {entry.duration_ms !== undefined && <span className="text-xs tabular-nums text-secondary">{(entry.duration_ms / 1000).toFixed(1)}s</span>}
              <span aria-hidden="true" className="text-secondary group-open:rotate-90">›</span>
              {entry.command && <code className="block w-full truncate font-mono text-xs font-normal text-secondary">{entry.command}</code>}
            </summary>
            {entry.command && <pre className="m-0 max-h-32 overflow-auto border-t border-line bg-canvas px-3 py-2 font-mono text-xs text-primary" tabIndex={0} aria-label={t('coding.activityCommand')}>{entry.command}</pre>}
            <div className="space-y-2 border-t border-line px-3 py-2 text-secondary">
              {entry.detail && <p className="m-0 break-words">{entry.detail}</p>}
              {entry.reason && <p className="m-0 break-words">{entry.reason}</p>}
              {entry.executed === false && <p className="m-0 text-xs font-medium">{t('coding.activityNotExecuted')}</p>}
              {entry.job_id && <p className="m-0 break-all text-xs">{t('coding.runtime.jobId')}: {entry.job_id} · {t(`coding.runtime.jobState.${entry.job_state}`, {defaultValue: entry.job_state})}</p>}
              {entry.url && <p className="m-0 break-all text-xs">{entry.url}</p>}
              {entry.image_data?.startsWith('data:image/jpeg;base64,') && <img src={entry.image_data} alt={t('coding.runtime.screenshotAlt')} className="max-h-60 max-w-full rounded-lg border border-line object-contain" />}
              {!entry.image_data && entry.artifact_url && <img src={entry.artifact_url} alt={t('coding.runtime.screenshotAlt')} className="max-h-60 max-w-full rounded-lg border border-line object-contain" />}
              {browser && browserText(browser.title) && <p className="m-0 text-xs text-secondary">{t('coding.activityPage')}: {browserText(browser.title)}</p>}
              {browser && browserText(browser.assertion) && <p className="m-0 text-xs">{browserText(browser.assertion)} · {browserText(browser.selector)}</p>}
              {browser && browserText(browser.snapshot) && <details>
                <summary className="cursor-pointer text-xs">{t('coding.activityPageText')}</summary>
                <pre tabIndex={0} aria-label={t('coding.activityPageText')} className="m-0 mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded-md bg-canvas p-2 font-mono text-xs text-primary">{browserText(browser.snapshot)}</pre>
              </details>}
              {browserConsole.length > 0 && <details><summary className="cursor-pointer text-xs">{t('coding.activityConsole')}</summary><pre className="m-0 mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words rounded-md bg-canvas p-2 font-mono text-xs">{browserConsole.join('\n')}</pre></details>}
              {browserNetwork.length > 0 && <details><summary className="cursor-pointer text-xs">{t('coding.activityNetwork')}</summary><pre className="m-0 mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words rounded-md bg-canvas p-2 font-mono text-xs">{browserNetwork.join('\n')}</pre></details>}
              {entry.cwd && <p className="m-0 break-all text-xs">{t('coding.approvalDirectory')}: <code>{entry.cwd}</code></p>}
              {entry.approval_source && <p className="m-0 text-xs">{t(`coding.approvalSource.${entry.approval_source}`)}</p>}
              {entry.query && <p className="m-0 break-words">{entry.query}</p>}
              {entry.glob && <p className="m-0 break-all text-xs">{t('coding.activityGlob')}: <code>{entry.glob}</code></p>}
              {entry.instructions && entry.instructions.length > 0 && <div className="text-xs">
                <p className="m-0 font-medium">{t('coding.activityInstructions')}</p>
                <ul className="mt-1 list-inside list-disc">{entry.instructions.map(file => <li key={file.path} className="break-all"><code>{file.path}</code> <span className="text-secondary">{file.sha256.slice(0, 8)}</span></li>)}</ul>
              </div>}
              {entry.instructions_complete === false && <p className="m-0 text-xs text-danger">{t('coding.activityInstructionsIncomplete')}</p>}
              {entry.total_lines !== undefined && <p className="m-0">{t('coding.activityLines', { count: entry.total_lines })}</p>}
              {!!entry.files?.length && <ul className="list-none space-y-1 p-0">{entry.files.map(file => <li key={file.path} className="break-all font-mono text-xs">{file.status} · {file.path}</li>)}</ul>}
              {!isBrowser && entry.output ? <pre tabIndex={0} aria-label={t('coding.activityOutput')} className="m-0 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-canvas p-2 font-mono text-xs text-primary">{entry.output}</pre> : !browser && <p className="m-0 text-xs">{t(emptyOutput)}</p>}
              {entry.truncated && <p className="m-0 text-xs">{t('coding.truncated')}</p>}
            </div>
          </details>
        </li>;
      })}
    </ol>
  </section>;
}

function CodingTimeline({ actions, streaming, onInspect }: { actions: StepPayload[]; streaming: boolean; onInspect: (entry: StepPayload) => void }) {
  const { t } = useTranslation();
  const [filter, setFilter] = useState('all');
  const [query, setQuery] = useState('');
  const needsAttention = actions.some(entry => entry.status === 'failed' || entry.status === 'blocked');
  const visible = actions.filter(entry => (filter === 'all' || filter === 'commands' && Boolean(entry.command) || filter === 'files' && (Boolean(entry.path) || entry.operation === 'review') || filter === 'attention' && ['failed', 'blocked'].includes(entry.status || '')) && `${entry.command || ''} ${entry.path || ''} ${entry.detail || ''}`.toLowerCase().includes(query.toLowerCase()));
  return <section aria-label={t('coding.activity')} className="not-prose mb-6 overflow-hidden rounded-xl border border-line bg-card">
    <div className="flex items-center justify-between gap-3 bg-soft px-4 py-3">
      <h3 className="m-0 flex items-center gap-2 text-xs font-semibold text-primary"><Code2 className="h-4 w-4 text-brand" />{t('coding.activity')}</h3>
      <span role="status" className="text-xs text-secondary">{streaming ? t('coding.activityWorking') : t('coding.activitySummary', { count: actions.length, failed: actions.filter(entry => entry.status === 'failed').length })}</span>
    </div>
    <details open={streaming || needsAttention || undefined}>
      <summary className="flex cursor-pointer list-none items-center justify-between border-t border-line px-4 py-3 text-xs text-secondary">{t('chat.evidence.inspectActivity')}<ChevronDown className="h-3.5 w-3.5" /></summary>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2">
        <div role="group" aria-label={t('chat.evidence.filter')} className="flex flex-wrap gap-1">{['all', 'files', 'commands', 'attention'].map(value => <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)} className={`rounded px-2 py-1.5 text-xs ${filter === value ? 'bg-soft text-primary' : 'text-secondary'}`}>{t(`chat.evidence.filter${value[0].toUpperCase()}${value.slice(1)}`)}</button>)}</div>
        <label className="ml-auto flex min-w-0 items-center gap-1 text-secondary"><Search className="h-3.5 w-3.5" /><input value={query} onChange={event => setQuery(event.target.value)} aria-label={t('chat.evidence.search')} placeholder={t('chat.evidence.search')} className="w-32 bg-transparent p-1 text-xs text-primary" /></label>
      </div>
      <ol className="list-none space-y-1 p-2">{visible.map((entry, index) => {
        const jobRunning = ['running', 'queued'].includes(entry.job_state || '');
        const status = jobRunning ? 'started' : entry.status === 'running' && !streaming ? 'interrupted' : entry.status || 'running';
        return <li key={entry.id ?? index}><button type="button" onClick={() => onInspect(entry)} className="flex w-full items-start gap-3 rounded-lg p-3 text-left hover:bg-brand-soft">
          {entry.command ? <Terminal className="mt-0.5 h-4 w-4 shrink-0 text-secondary" /> : <FileText className="mt-0.5 h-4 w-4 shrink-0 text-secondary" />}
          <span className="min-w-0 flex-1"><span className="block text-xs font-medium text-primary">{entry.detail || t(`coding.operation.${entry.operation}`, { defaultValue: entry.operation })}</span>{(entry.command || entry.path) && <code className="mt-1 block whitespace-pre-wrap break-all text-[11px] leading-6 text-secondary">{entry.command || entry.path}</code>}{entry.operation === 'review' && <span className="mt-1 block text-[11px] text-secondary">{t('chat.evidence.agentReviewLabel')}</span>}{isLocalScreenshot(entry.output) && <span className="mt-1 block text-[11px] text-secondary">{t('chat.evidence.localOnly')}</span>}{activityImageSource(entry.image_data, entry.artifact_url) && <img src={activityImageSource(entry.image_data, entry.artifact_url)} alt={t('coding.runtime.screenshotAlt')} referrerPolicy="no-referrer" className="mt-2 max-h-28 max-w-full rounded border border-line object-contain" />}</span>
          <span className={`shrink-0 text-[10px] ${['failed', 'blocked'].includes(status) ? 'text-danger' : 'text-secondary'}`}>{t(`coding.activityStatus.${status}`)}{entry.exit_code !== undefined && <span className="mt-1 block">{t('coding.activityExit', { code: entry.exit_code })}</span>}</span>
        </button></li>;
      })}</ol>
      {!visible.length && <p className="p-4 text-xs text-secondary">{t('chat.evidence.noMatchingActivity')}</p>}
    </details>
  </section>;
}
