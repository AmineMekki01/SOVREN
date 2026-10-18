import { Check, CircleAlert, Code2, FileText, Loader2, Terminal } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import type { StepPayload } from '../hooks/useChatStream';
import CodingPlan from './CodingPlan';

/** Observable work and public progress notes; intentionally no reasoning trace. */
export default function CodingActivity({ steps, streaming, stopped = false }: {
  steps: StepPayload[]; streaming: boolean; stopped?: boolean;
}) {
  const { t } = useTranslation();
  const activity = steps.filter(step => step.step === 'coding_activity' || step.step === 'coding_progress');
  const plan = steps.filter(step => step.step === 'coding_plan').at(-1);
  if (!activity.length && !streaming && !plan?.tasks?.length) return null;
  const actions = activity.filter(step => step.step === 'coding_activity');
  const failed = actions.filter(step => step.status === 'failed').length;
  const blocked = actions.filter(step => step.status === 'blocked').length;
  const current = activity.at(-1);
  return <section aria-label={t('coding.activity')} className="not-prose mb-5 space-y-3 text-sm">
    {!!plan?.tasks?.length && <CodingPlan tasks={plan.tasks} streaming={streaming} />}
    <div role="status" aria-live="polite" aria-atomic="true" className="flex items-center gap-2 text-xs text-secondary">
      {streaming ? <Loader2 aria-hidden="true" className="h-3.5 w-3.5 motion-safe:animate-spin" /> : <Code2 aria-hidden="true" className="h-3.5 w-3.5" />}
      {streaming ? t('coding.activityWorking') : t('coding.activitySummary', { count: actions.length, failed })}
      {blocked > 0 && <span>· {t('coding.activityBlockedCount', { count: blocked })}</span>}
      <span className="sr-only">{streaming && current ? current.detail || current.path || current.operation : stopped ? t('coding.activityInterrupted') : ''}</span>
    </div>
    <ol className="list-none space-y-3 p-0">
      {activity.map((entry, index) => {
        if (entry.step === 'coding_progress') return <li key={entry.id ?? index} className="whitespace-pre-wrap break-words py-1 leading-relaxed text-primary">{entry.detail}</li>;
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
              {entry.image_data?.startsWith('data:image/jpeg;base64,') && <img src={entry.image_data} alt={t('coding.runtime.screenshotAlt')} className="max-h-80 max-w-full rounded-lg border border-line object-contain" />}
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
              {entry.output ? <pre tabIndex={0} aria-label={t('coding.activityOutput')} className="m-0 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-md bg-canvas p-2 font-mono text-xs text-primary">{entry.output}</pre> : <p className="m-0 text-xs">{t(emptyOutput)}</p>}
              {entry.truncated && <p className="m-0 text-xs">{t('coding.truncated')}</p>}
            </div>
          </details>
        </li>;
      })}
    </ol>
  </section>;
}
