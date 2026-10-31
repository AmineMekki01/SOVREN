import { useEffect, useState } from 'react';
import { Expand, ZoomIn, ZoomOut } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import Modal from '@/components/ui/Modal';
import { safeDocumentUrl } from '../externalContent';

export function activityImageSource(data?: string, url?: string): string | undefined {
  if (data?.startsWith('data:image/jpeg;base64,')) return data;
  return safeDocumentUrl(url);
}

export function isLocalScreenshot(output?: string): boolean {
  if (!output) return false;
  try { const value = JSON.parse(output); return value?.screenshot_local_only === true || value?.artifact_shared === false; }
  catch { return false; }
}

/** Only explicit runtime image evidence is rendered; Markdown cannot fetch remote pixels. */
export default function EvidenceImage({ src, alt }: { src: string; alt: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => { setFailed(false); }, [src]);
  if (failed) return <p role="status" className="text-xs text-secondary">{t('chat.evidence.imageUnavailable')}</p>;
  return <>
    <button type="button" onClick={() => setOpen(true)} className="block w-full overflow-hidden rounded-lg border border-line bg-canvas text-left" aria-label={t('chat.evidence.expandImage')}>
      <img src={src} alt={alt} referrerPolicy="no-referrer" onError={() => setFailed(true)} className="max-h-64 w-full object-contain" />
      <span className="flex items-center justify-between border-t border-line px-3 py-2 text-xs text-secondary">{alt}<Expand className="h-3.5 w-3.5 shrink-0" /></span>
    </button>
    <Modal open={open} onClose={() => { setOpen(false); setZoom(false); }} title={alt} size="wide">
      <div className="overflow-auto bg-canvas p-3"><img src={src} alt={alt} referrerPolicy="no-referrer" className={zoom ? 'max-w-none' : 'max-h-[70dvh] w-full object-contain'} /></div>
      <div className="flex justify-end p-3"><button type="button" className="evidence-small-button" aria-pressed={zoom} onClick={() => setZoom(!zoom)}>{zoom ? <ZoomOut className="h-4 w-4" /> : <ZoomIn className="h-4 w-4" />}{t('chat.evidence.zoom')}</button></div>
    </Modal>
  </>;
}
