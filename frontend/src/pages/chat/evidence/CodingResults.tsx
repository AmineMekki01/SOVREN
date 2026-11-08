import { Code2, Image, ChevronRight } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import type { DisplayMessage } from '../components/MessageList';
import { visibleActivities } from '../coding/CodingActivity';
import { useEvidence } from './EvidenceContext';
import { activityImageSource, isLocalScreenshot } from './EvidenceImage';

export default function CodingResults({ message }: { message: DisplayMessage }) {
  const { t } = useTranslation();
  const evidence = useEvidence();
  if (!evidence || message.streaming) return null;
  const activities = visibleActivities(message.stepsHistory ?? []);
  const review = [...activities].reverse().find(step => step.operation === 'review' && step.status === 'completed');
  const hasEdits = activities.some(step => ['patch','create','write','delete'].includes(step.operation || '') && step.status === 'completed');
  const images = activities.filter(step => activityImageSource(step.image_data, step.artifact_url) || isLocalScreenshot(step.output));
  if (!review && !hasEdits && !images.length) return null;
  function inspect(step: typeof activities[number], section: 'changes' | 'media') {
    evidence!.inspect({kind: 'activity', messageId: message.id, stepId: step.id, index: Math.max(0, message.stepsHistory?.findIndex(original => step.id ? original.id === step.id : original.operation === step.operation && original.path === step.path && original.output === step.output) ?? 0), section, expanded: true});
  }
  return <div className="not-prose my-4 grid min-w-0 gap-3 sm:grid-cols-2">
    {(review || hasEdits) && <button type="button" onClick={() => evidence.inspect({kind:'workspace',messageId:message.id})} className="flex min-w-0 items-center gap-3 rounded-xl border border-line bg-card p-4 text-left hover:bg-hover">
      <Code2 className="h-6 w-6 shrink-0 text-brand" /><span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-primary">{t('chat.evidence.reviewAllChanges')}</span><span className="mt-1 block text-xs text-secondary">{t('chat.evidence.workspaceSummary')}</span></span><ChevronRight className="h-4 w-4 shrink-0 text-secondary" />
    </button>}
    {images.map((step,index) => <button key={step.id || index} type="button" onClick={() => inspect(step, 'media')} className="flex min-w-0 items-center gap-3 rounded-xl border border-line bg-card p-4 text-left hover:bg-hover"><Image className="h-6 w-6 shrink-0 text-brand" /><span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-primary">{t('coding.runtime.screenshotAlt')}</span><span className="mt-1 block text-xs text-secondary">{t(activityImageSource(step.image_data, step.artifact_url) ? 'chat.evidence.openRecordedImage' : 'chat.evidence.localOnly')}</span></span><ChevronRight className="h-4 w-4 shrink-0 text-secondary" /></button>)}
  </div>;
}
