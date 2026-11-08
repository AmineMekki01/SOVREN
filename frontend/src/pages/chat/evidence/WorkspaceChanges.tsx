import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import Modal from '@/components/ui/Modal';
import { ApiError } from '@/lib/api-client';
import { codingApi, type CodingReview } from '../coding/api';
import FileChanges from './FileChanges';

const REVIEW_ERROR_KEYS: Record<string, string> = {
  coding_desktop_unavailable: 'reviewDesktopUnavailable',
  coding_executor_unavailable: 'reviewExecutorUnavailable',
  coding_desktop_timed_out: 'reviewTimedOut',
};

/** User-requested aggregate workspace review, independent of agent tool-call history. */
export default function WorkspaceChanges({ conversationId, onClose }: { conversationId: string; onClose: () => void }) {
  const { t } = useTranslation();
  const [review, setReview] = useState<CodingReview | null>(null);
  const [error, setError] = useState<{message:string;code?:string;retryable:boolean} | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setReview(null); setError(null);
    codingApi.review(conversationId).then(value => {
      if (!active) return;
      if (value.error) setError({message:value.error,retryable:true}); else setReview(value);
    }).catch(reason => {
      if (!active) return;
      // Network failures never reached the API, so a retry is reasonable.
      if (reason instanceof ApiError) setError({message:reason.message,code:reason.code,retryable:reason.retryable});
      else setError({message:reason instanceof Error ? reason.message : '',retryable:true});
    });
    return () => { active = false; };
  }, [conversationId, attempt]);
  // Non-retryable errors (e.g. not configured) keep the server's specific guidance.
  const errorKey = error?.retryable && error.code ? REVIEW_ERROR_KEYS[error.code] : undefined;
  return <Modal open onClose={onClose} title={t('chat.evidence.workspaceTitle')} size="wide">
    <div className="space-y-4 p-4 sm:p-5">
      <p className="text-xs leading-6 text-secondary">{t('chat.evidence.workspaceScope')}</p>
      {!review && !error && <p role="status" className="text-sm text-secondary">{t('chat.evidence.loadingWorkspace')}</p>}
      {error && <div className="space-y-3">
        <p role="alert" className="break-words text-sm text-danger">{errorKey ? t(`chat.evidence.${errorKey}`) : `${t('chat.evidence.workspaceUnavailable')} ${error.message}`}</p>
        <div className="flex flex-wrap items-center gap-3">
          {error.code === 'coding_desktop_unavailable' && <a className="text-sm text-brand underline" href={`sovren://conversation/${encodeURIComponent(conversationId)}`}>{t('coding.openInDesktop')}</a>}
          {error.retryable && <button type="button" className="evidence-small-button" onClick={() => setAttempt(value=>value+1)}>{t('coding.refresh')}</button>}
        </div>
      </div>}
      {review && (review.files.length || review.diff) ? <FileChanges diff={review.diff} files={review.files} truncated={review.truncated} /> : review && <p className="text-sm text-secondary">{t('coding.noChanges')}</p>}
    </div>
  </Modal>;
}
