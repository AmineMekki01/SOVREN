import { Check, Circle, CircleAlert, Loader2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import type { CodingPlanTask } from '../hooks/useChatStream';

/** Public acceptance checklist; evidence IDs link tasks to observable actions. */
export default function CodingPlan({ tasks, streaming }: { tasks: CodingPlanTask[]; streaming: boolean }) {
  const { t } = useTranslation();
  const completed = tasks.filter(task => task.status === 'completed').length;
  return <section aria-label={t('coding.plan.title')} className="overflow-hidden rounded-xl border border-line bg-card">
    <div className="flex items-center justify-between gap-3 border-b border-line px-3 py-2.5">
      <h3 className="m-0 text-sm font-medium text-primary">{t('coding.plan.title')}</h3>
      <span role="status" aria-live="polite" aria-atomic="true" className="text-xs text-secondary">{t('coding.plan.progress', { completed, total: tasks.length })}</span>
    </div>
    <ol className="m-0 list-none divide-y divide-line p-0">
      {tasks.map(task => {
        const status = task.status === 'in_progress' && !streaming ? 'paused' : task.status;
        const Icon = status === 'completed' ? Check : status === 'in_progress' ? Loader2 : ['blocked', 'needs_verification', 'paused'].includes(status) ? CircleAlert : Circle;
        return <li key={task.id}>
          <details className="group">
            <summary className="flex cursor-pointer list-none items-start gap-2 px-3 py-2.5 marker:hidden focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand">
              <Icon aria-hidden="true" className={`mt-0.5 h-4 w-4 shrink-0 text-secondary ${status === 'in_progress' ? 'motion-safe:animate-spin' : ''}`} />
              <span className="min-w-0 flex-1 break-words text-primary">{task.title}</span>
              <span className="shrink-0 text-xs text-secondary">{t(`coding.plan.status.${status}`)}</span>
            </summary>
            <dl className="m-0 space-y-2 border-t border-line bg-canvas px-3 py-3 text-xs text-secondary">
              <div><dt className="font-medium text-primary">{t('coding.plan.requirement')}</dt><dd className="m-0 whitespace-pre-wrap break-words">{task.requirement}</dd></div>
              <div><dt className="font-medium text-primary">{t('coding.plan.acceptance')}</dt><dd className="m-0 whitespace-pre-wrap break-words">{task.acceptance}</dd></div>
              {!!task.paths.length && <div><dt className="font-medium text-primary">{t('coding.plan.targets')}</dt><dd className="m-0 break-all font-mono">{task.paths.join(', ')}</dd></div>}
              {!!task.depends_on?.length && <div><dt className="font-medium text-primary">{t('coding.plan.dependsOn')}</dt><dd className="m-0 break-words">{task.depends_on.map(id => tasks.find(other => other.id === id)?.title ?? id).join(', ')}</dd></div>}
              {task.blocker && <div><dt className="font-medium text-primary">{t('coding.plan.blocker')}</dt><dd className="m-0">{t(`coding.plan.blockerType.${task.blocker}`)}</dd></div>}
              <div><dt className="font-medium text-primary">{t('coding.plan.evidence')}</dt><dd className="m-0 break-all">{[...new Set([...task.evidence_call_ids, ...task.verification_call_ids, ...(task.blocker_call_ids ?? [])])].join(', ') || t('coding.plan.noEvidence')}</dd></div>
              {task.note && <div><dt className="sr-only">{t('coding.plan.note')}</dt><dd className="m-0 whitespace-pre-wrap break-words">{task.note}</dd></div>}
            </dl>
          </details>
        </li>;
      })}
    </ol>
  </section>;
}
