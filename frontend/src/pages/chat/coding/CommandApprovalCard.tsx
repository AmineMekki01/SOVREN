import { ShieldCheck, Terminal } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import Button from '@/components/ui/Button';
import type { CommandApproval, CommandDecision } from './desktopBridge';

export default function CommandApprovalCard({ request, deciding, onDecision }: {
  request: CommandApproval; deciding: boolean; onDecision: (request: CommandApproval, decision: CommandDecision) => void;
}) {
  const { t } = useTranslation();
  return <section aria-labelledby={`approval-${request.id}`} className="my-4 min-w-0 rounded-xl border border-brand/40 bg-card p-4 shadow-sm">
    <h3 id={`approval-${request.id}`} className="flex items-center gap-2 text-sm font-semibold text-primary"><ShieldCheck aria-hidden="true" className="h-4 w-4 shrink-0 text-brand" />{t('coding.approvalTitle')}</h3>
    <p role="status" aria-live="polite" className="mt-1 text-xs text-secondary">{t('coding.approvalWaiting')}</p>
    <dl className="my-3 space-y-2 text-sm">
      <div><dt className="font-medium text-primary">{t('coding.approvalWhat')}</dt><dd className="break-words text-secondary">{request.task}</dd></div>
      <div><dt className="font-medium text-primary">{t('coding.approvalWhy')}</dt><dd className="break-words text-secondary">{request.reason}</dd></div>
      <div><dt className="text-xs font-medium text-primary">{t('coding.approvalDirectory')}</dt><dd className="break-all font-mono text-xs text-secondary">{request.directory}</dd></div>
    </dl>
    <div className="overflow-hidden rounded-lg border border-line bg-canvas">
      <div className="flex items-center gap-2 border-b border-line px-3 py-2 text-xs text-secondary"><Terminal aria-hidden="true" className="h-3.5 w-3.5" />{t('coding.activityCommand')}</div>
      <pre tabIndex={0} aria-label={t('coding.approvalExactCommand')} className="max-h-72 overflow-auto whitespace-pre-wrap break-words p-3 font-mono text-xs leading-relaxed text-primary">{request.command}</pre>
    </div>
    <p className="mt-3 text-xs text-secondary">{t('coding.approvalEnvironment')}</p>
    <p className="mt-2 break-words text-xs text-secondary">{t(request.rule_kind === 'prefix' ? 'coding.approvalRulePrefix' : 'coding.approvalRuleExact', {command: request.rule_label})}</p>
    <div className="mt-4 flex flex-wrap gap-2">
      <Button size="sm" disabled={deciding} onClick={() => onDecision(request, 'once')}>{t('coding.allowOnce')}</Button>
      <Button size="sm" variant="secondary" disabled={deciding} onClick={() => onDecision(request, 'always')}>{t(request.rule_kind === 'prefix' ? 'coding.allowType' : 'coding.allowExact')}</Button>
      <Button size="sm" variant="ghost" disabled={deciding} onClick={() => onDecision(request, 'deny')}>{t('coding.deny')}</Button>
    </div>
  </section>;
}
