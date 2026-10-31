import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import Button from '@/components/ui/Button';
import { getFreshToken } from '@/lib/api-client';
import { codingApi, type CodingWorkspace, type RuntimeJob } from './api';
import { desktopErrorMessage } from './desktopBridge';

export interface RuntimeArtifact {artifact_id:string;kind?:string;mime?:string;bytes?:number;sha256:string;created_at:string;url:string;title:string;width?:number;height?:number;shared:boolean}
export interface RuntimeInfo {browser:{enabled:boolean;installed:boolean;running:boolean;installing?:boolean;origins?:string[];share_images?:boolean};jobs:RuntimeJob[];artifacts?:RuntimeArtifact[];artifact?:RuntimeArtifact;detected_origins?:string[];image_data?:string}
function detectedApps(origins: string[] | undefined): string[] {
  const byPort = new Map<string, string>();
  for (const value of origins || []) {
    try {
      const url = new URL(value);
      const current = byPort.get(url.port);
      if (!current || (url.hostname === 'localhost' && !current.startsWith('localhost'))) {
        byPort.set(url.port, `${url.hostname}:${url.port}`);
      }
    } catch {}
  }
  return [...byPort.values()];
}
export default function CodingRuntimePanel({workspace, defaultOpen = false, embedded = false}: {workspace:CodingWorkspace; defaultOpen?: boolean; embedded?: boolean}) {
 const {t} = useTranslation();
 const [info,setInfo] = useState<RuntimeInfo | null>(null), [error,setError] = useState(''), [connectionError,setConnectionError] = useState(''), [working,setWorking] = useState(false);
 const [share,setShare] = useState(false), [image,setImage] = useState(''), [selectedArtifact,setSelectedArtifact] = useState<RuntimeArtifact | null>(null);
 const initialized = useRef(false);
 const bridge = window.electronAPI?.localCoding?.runtime;
 const local = workspace.execution_kind === 'local';
 const call = useCallback(async (action:string, extra:Record<string,unknown>={}) => {
  if (!local) {
   if (action === 'cancel_job') await codingApi.cancelJob(workspace.conversation_id, String(extra.job_id));
   else if (action !== 'status') throw new Error('Unsupported job action.');
   const result = await codingApi.jobs(workspace.conversation_id);
   return {browser:{enabled:false,installed:false,running:false},jobs:result.jobs};
  }
  if (!bridge) throw new Error(t('coding.localRestartRequired'));
  const token = await getFreshToken(420);if (!token) throw new Error(t('coding.localSessionUnavailable'));
  try {return await bridge({token,workspace_id:workspace.id,conversation_id:workspace.conversation_id,action,...extra});}
  catch(error) {throw new Error(desktopErrorMessage(error,t));}
 },[bridge,workspace.id,workspace.conversation_id,local,t]);
 useEffect(() => {
  if ((local && !bridge) || workspace.status !== 'ready') return;
  let active = true;let timer: ReturnType<typeof setTimeout>;
  const load = async () => {
   try {const value = await call('status');if (active) {setInfo(value);setConnectionError('');if (!value.browser.enabled) setImage('');}}
   catch(e) {if (active) setConnectionError((e as Error).message);}
   finally {if (active) timer = setTimeout(() => {void load();},5000);}
  };
  void load();return () => {active=false;clearTimeout(timer);};
 },[call,bridge,local,workspace.status]);
 useEffect(() => {
  // Reflect the active grant once, without overwriting edits during the 5s poll.
  if (!info?.browser.enabled || initialized.current) return;
  initialized.current = true;
  setShare(info.browser.share_images === true);
 }, [info]);
 async function act(action:string, extra:Record<string,unknown>={}) {
  setWorking(true);setError('');
  try {const value = await call(action,extra);if (action === 'capture' || action === 'artifact') {setImage(value.image_data || '');setSelectedArtifact(value.artifact || null);}else if (action !== 'reveal_artifact') setInfo(value);}
  catch(e) {setError((e as Error).message);}finally {setWorking(false);}
 }
 if (local && !bridge) return <p className="mt-2 text-xs text-secondary">{t('coding.localRestartRequired')}</p>;
 return <details open={embedded || defaultOpen || undefined} className={embedded ? 'text-xs' : 'mt-2 rounded-lg border border-line text-xs'}>
  <summary className={embedded ? 'hidden' : 'cursor-pointer px-3 py-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand'}>{local ? t('coding.runtime.title') : t('coding.runtime.jobs')}{local && ` · ${info?.browser.enabled ? t('coding.runtime.enabled') : t('coding.runtime.disabled')}`}</summary>
  <div className={embedded ? 'space-y-3' : 'space-y-3 border-t border-line p-3'}>
   {local && <>
   <div className="space-y-1">
    <p className="m-0 font-medium">{t('coding.runtime.detected')}: {detectedApps(info?.detected_origins).length ? <span className="break-all">{detectedApps(info?.detected_origins).join(', ')}</span> : <span className="text-secondary">{t('coding.runtime.noneDetected')}</span>}</p>
    <p className="m-0 text-secondary">{t('coding.runtime.detectHint')}</p>
   </div>
   <label className="flex items-start gap-2"><input type="checkbox" checked={share} onChange={e=>{const checked=e.target.checked;setShare(checked);void act('configure',{origins:[...new Set([...(info?.browser.origins || []), ...(info?.detected_origins || [])])],share_images:checked});}} /><span>{t('coding.runtime.shareImages')}</span></label>
   <p className="m-0">{t('coding.runtime.enabled')} · {info?.browser.share_images ? t('coding.runtime.imagesShared') : t('coding.runtime.imagesLocal')}</p>
   <div className="flex flex-wrap gap-2">
    {!info?.browser.installed && <Button size="sm" variant="secondary" disabled={working || info?.browser.installing} onClick={()=>void act('install')}>{t('coding.runtime.install')}</Button>}
   </div>
   {!info?.browser.installed && <p className="text-secondary">{t('coding.runtime.installHint')}</p>}</>}
   <p role="status" aria-live="polite">{working ? t('coding.working') : info?.browser.installing ? t('coding.preparing') : ''}</p>
   {(error || connectionError) && <p role="alert" className="break-words text-danger">{error || connectionError}</p>}
   {image && (!selectedArtifact || selectedArtifact.mime?.startsWith('image/')) && <img src={image} alt={t('coding.runtime.screenshotAlt')} className="max-h-80 max-w-full rounded-lg border border-line object-contain" />}
   {image && selectedArtifact && !selectedArtifact.mime?.startsWith('image/') && <a href={image} download={selectedArtifact.artifact_id} className="text-brand underline">{t('coding.openArtifact')}</a>}
   {!!info?.artifacts?.length && <section aria-label={t('coding.artifacts')} className="space-y-2">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="m-0 font-medium">{t('coding.artifacts')} ({info.artifacts.length})</h3>
      <Button size="sm" variant="ghost" disabled={working} onClick={()=>void act('reveal_session')}>{t('coding.runtime.openSessionFolder')}</Button>
    </div>
    <ul className="space-y-2 p-0">
     {info.artifacts.slice(0, 5).map(artifact => <li key={artifact.artifact_id} className="flex flex-wrap items-center gap-2 rounded border border-line p-2">
      <span className="min-w-0 flex-1 break-all">{new Date(artifact.created_at).toLocaleString()} · {artifact.kind || 'screenshot'}{artifact.shared ? ` · ${t('coding.shared')}` : ''}</span>
      <Button size="sm" variant="secondary" aria-label={t('coding.viewArtifact')} disabled={working} onClick={()=>void act('artifact',{artifact_id:artifact.artifact_id})}>{t('coding.runtime.viewShort')}</Button>
      <Button size="sm" variant="ghost" aria-label={t('coding.runtime.reveal')} disabled={working} onClick={()=>void act('reveal_artifact',{artifact_id:artifact.artifact_id})}>{t('coding.runtime.folderShort')}</Button>
     </li>)}
    </ul>
   </section>}
   {!!info?.jobs.length && <section aria-label={t('coding.runtime.jobs')} className="space-y-2">
    <h3 className="font-medium">{t('coding.runtime.jobs')}</h3>
    {info.jobs.map(job=><details key={job.job_id} className="rounded-lg border border-line p-2">
     <summary className="cursor-pointer break-words">{job.command} · {t(`coding.runtime.jobState.${job.state}`,{defaultValue:job.state})}{job.exit_code !== undefined ? ` · ${t('coding.activityExit',{code:job.exit_code})}` : ''}</summary>
     <p className="mt-1 break-all">{t('coding.approvalDirectory')}: {job.cwd}</p>
     <pre tabIndex={0} aria-label={t('coding.activityOutput')} className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-canvas p-2">{job.stdout || t('coding.activityWaiting')}</pre>
     {job.output_truncated && <p>{t('coding.truncated')}</p>}
     {job.error && <p className="text-danger">{job.error}</p>}
     {['queued','running'].includes(job.state) && <Button size="sm" variant="secondary" disabled={working} onClick={()=>void act('cancel_job',{job_id:job.job_id})}>{t('coding.runtime.stopJob')}</Button>}
    </details>)}
   </section>}
  </div>
 </details>;
}
