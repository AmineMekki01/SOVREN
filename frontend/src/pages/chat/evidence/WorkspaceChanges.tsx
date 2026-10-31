import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import Modal from '@/components/ui/Modal';
import { codingApi, type CodingReview } from '../coding/api';
import FileChanges from './FileChanges';

/** User-requested aggregate workspace review, independent of agent tool-call history. */
export default function WorkspaceChanges({ conversationId, onClose }: { conversationId: string; onClose: () => void }) {
  const { t } = useTranslation();
  const [review, setReview] = useState<CodingReview | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setReview(null); setError('');
    codingApi.review(conversationId).then(value => {
      if (!active) return;
      if (value.error) setError(value.error); else setReview(value);
    }).catch(reason => { if (active) setError(reason instanceof Error ? reason.message : ' '); });
    return () => { active = false; };
  }, [conversationId]);
  return <Modal open onClose={onClose} title={t('chat.evidence.workspaceTitle')} size="wide">
    <div className="space-y-4 p-4 sm:p-5">
      <p className="text-xs leading-6 text-secondary">{t('chat.evidence.workspaceScope')}</p>
      {!review && !error && <p role="status" className="text-sm text-secondary">{t('chat.evidence.loadingWorkspace')}</p>}
      {error && <p role="alert" className="break-words text-sm text-danger">{t('chat.evidence.workspaceUnavailable')} {error}</p>}
      {review && (review.files.length || review.diff) ? <FileChanges diff={review.diff} files={review.files} truncated={review.truncated} /> : review && <p className="text-sm text-secondary">{t('coding.noChanges')}</p>}
    </div>
  </Modal>;
}
