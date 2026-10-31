import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Code2, GitBranch, RefreshCw, Settings2 } from 'lucide-react';
import { getFreshToken, getToken } from "@/lib/api-client";
import { ApiError } from '@/lib/api-client';
import Button from '@/components/ui/Button';
import Modal from '@/components/ui/Modal';
import Input from '@/components/ui/Input';
import Textarea from '@/components/ui/Textarea';
import CodingRuntimePanel from './CodingRuntimePanel';
import CodingUsagePanel from './CodingUsagePanel';
import CodingModelPicker from './CodingModelPicker';
import { desktopErrorMessage } from './desktopBridge';
import { codingApi, type CodingRepository, type CodingReview, type CodingWorkspace } from './api';

export default function CodingWorkspacePanel({ conversationId, agentSlug, projectId, ensureConversation, busy, activityVersion, preferredRepository, onOpenConversation, model, reasoningLevel, agentModel, onModelChange }: {
  conversationId: string | null; agentSlug: string; projectId?: string | null; ensureConversation: () => Promise<string>; busy: boolean; activityVersion: number; preferredRepository?: string | null;
  onOpenConversation?:(id:string)=>void;
  model?: string; reasoningLevel?: string; agentModel?: string;
  onModelChange?: (model: string, reasoningLevel: string) => void;
}) {
  const { t } = useTranslation();
  const [repositories, setRepositories] = useState<CodingRepository[]>([]);
  const [connector, setConnector] = useState('');
  const [workspace, setWorkspace] = useState<CodingWorkspace | null>(null);
  const [review, setReview] = useState<CodingReview | null>(null);
  const [error, setError] = useState('');
  const [working, setWorking] = useState(false);
  const [open, setOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsTab, setSettingsTab] = useState<'environment' | 'usage' | 'approvals'>('environment');
  const [cachePct, setCachePct] = useState<number | null | undefined>(undefined);
  const [publishing, setPublishing] = useState(false);
  const [closing, setClosing] = useState(false);
  const [handoff,setHandoff]=useState(false),[continued,setContinued]=useState('');
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const loadVersion = useRef(0);
  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    if (!conversationId) { setWorkspace(null); return; }
    try {
      const row = await codingApi.workspace(conversationId);
      if (version !== loadVersion.current) return;
      setWorkspace(row.status === 'closed' ? null : row); setError('');
    } catch (e) {
      if (version !== loadVersion.current) return;
      if (e instanceof ApiError && e.status === 404) { setWorkspace(null); setError(''); }
      else setError((e as Error).message);
    }
  }, [conversationId]);
  useEffect(() => {
    let active = true;
    codingApi.repositories().then(rows => {
      if (!active) return;
      const available = rows.filter(r => r.agent_slug === agentSlug);
      setRepositories(available); setConnector(current => available.some(r => r.id === current) ? current : available.find(r => r.id === preferredRepository)?.id || available[0]?.id || '');
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [agentSlug, preferredRepository]);
  useEffect(() => { setReview(null); setWorkspace(null); setError(''); void load(); return () => { loadVersion.current++; }; }, [load]);
  useEffect(() => { if (!busy) void load(); }, [busy, activityVersion, load]);
  useEffect(() => {
    let active = true;
    if (!conversationId || workspace?.status !== 'ready') { setCachePct(undefined); return; }
    void (async () => {
      try {
        const value = await codingApi.usage(conversationId);
        if (active) setCachePct(value?.summary?.cache_share_pct ?? null);
      } catch {
        if (active) setCachePct(null);
      }
    })();
    return () => { active = false; };
  }, [conversationId, activityVersion, workspace?.status]);

  useEffect(() => {
    if (workspace?.status !== 'provisioning' || working) return;
    const timer = window.setInterval(() => { void load(); }, 2000);
    return () => window.clearInterval(timer);
  }, [workspace?.status, working, load]);
  async function act(action: () => Promise<void>) {
    setWorking(true); setError('');
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setWorking(false); }
  }
  async function requireLocalDesktop(capability?:'handoff_support') {
    const bridge = window.electronAPI?.localCoding;
    if (!bridge?.info || !bridge.process) throw new Error(t('coding.localDesktopRequired'));
    const token = await getFreshToken(420);
    if (!token) throw new Error(t('coding.localSessionUnavailable'));
    try { const info=await bridge.info({token}); if(capability&&!info[capability])throw new Error(t('coding.localRestartRequired')); }
    catch (e) { throw new Error(desktopErrorMessage(e, t)); }
  }
  const gitLabel = workspace?.git_status === 'none' ? t('coding.gitNotInitialized')
    : workspace?.git_status === 'unknown' ? t('coding.gitStatusUnknown') : null;
  const gitCommit = workspace?.git_status && workspace.git_status !== 'ready' ? '' : workspace?.git_commit ?? workspace?.base_commit;
  const owner=repositories.find(row=>row.id===connector)?.active_conversation_id;
  return <section aria-label={t('coding.workspace')} className="shrink-0 border-b border-line bg-card px-3 py-2 sm:px-5">
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <Code2 aria-hidden="true" className="h-4 w-4 shrink-0 text-brand" />
      {workspace ? <>
        <span className="min-w-0 flex-1 break-words font-medium">{workspace.repository}</span>
        <span className="flex min-w-0 items-center gap-1 break-all text-secondary"><GitBranch aria-hidden="true" className="h-3 w-3 shrink-0" />{gitLabel ?? workspace.git_branch ?? workspace.working_branch}{workspace.git_status === 'unborn' ? ` · ${t('coding.gitNoCommits')}` : ''}</span>
        {workspace.status === 'failed' && <Button size="sm" disabled={working || busy} onClick={() => act(async () => {
          const repositoryId = workspace.personal_repository_id || workspace.connector_id;
          if (!repositoryId) throw new Error(t('coding.noRepositories'));
          if (workspace.execution_kind === 'local') await requireLocalDesktop();
          await codingApi.start(conversationId!, agentSlug, repositoryId, workspace.execution_kind === 'local' ? 'local' : workspace.personal_repository_id ? 'personal' : 'organization');
          await load();
        })}>{working ? t('coding.preparing') : t('coding.retrySetup')}</Button>}
        <Button size="sm" variant="secondary" aria-label={t('coding.review')} disabled={working || busy || workspace.status !== 'ready'} onClick={() => act(async () => { const result = await codingApi.review(conversationId!); if (result.error) throw new Error(result.error); setReview(result); setOpen(true); await load(); })}>{t('coding.reviewShort')}</Button>
        <Button size="sm" variant="ghost" disabled={working||busy||workspace.status!=='ready'} aria-label={t('coding.ownership.continue')} onClick={()=>setHandoff(true)}>{t('coding.ownership.continueShort')}</Button>
      </> : <>
        <label className="sr-only" htmlFor="coding-repository">{t('coding.repository')}</label>
        <select id="coding-repository" className="min-w-0 max-w-full flex-1 rounded-lg border border-line bg-canvas p-2 text-primary" value={connector} onChange={e => setConnector(e.target.value)}>
          {!repositories.length && <option value="">{t('coding.noRepositories')}</option>}
          {repositories.map(r => <option key={r.id} value={r.id}>{r.name} · {r.default_branch || t('coding.localProjectFolder')}</option>)}
        </select>
        {owner&&owner!==conversationId&&<a className="text-brand underline" href={`/${owner}`}>{t('coding.ownership.openOwner')}</a>}
        {owner&&owner!==conversationId&&projectId&&repositories.find(row=>row.id===connector)?.connection_type==='local'&&<Button size="sm" variant="secondary" disabled={working || busy} onClick={() => act(async () => {
          const bridge = window.electronAPI?.localCoding;
          if (!bridge?.connect) throw new Error(t('coding.localDesktopRequired'));
          const token = await getFreshToken(420);
          if (!token) throw new Error(t('coding.localSessionUnavailable'));
          const fork = await bridge.connect({token, project_id: projectId, agent_slug: agentSlug, worktree_from: connector});
          if (!fork) return;
          const id = await ensureConversation();
          await codingApi.start(id, agentSlug, (fork as CodingRepository).id, 'local');
          const ready = await codingApi.workspace(id);
          loadVersion.current++; setWorkspace(ready); setError('');
        })}>{t('coding.ownership.worktree')}</Button>}
        <Button size="sm" disabled={!connector || working || busy || !!owner&&owner!==conversationId} onClick={() => act(async () => {
          const row = repositories.find(r => r.id === connector);
          if (row?.connection_type === 'local' || row?.provider === 'local') await requireLocalDesktop();
          const id = await ensureConversation();
          if (row?.connection_type === 'personal' || row?.connection_type === 'local') await codingApi.start(id, agentSlug, connector, row.connection_type);
          else await codingApi.start(id, agentSlug, connector);
          const ready = await codingApi.workspace(id);
          loadVersion.current++; setWorkspace(ready); setError('');
        })}>{working ? t('coding.preparing') : t('coding.start')}</Button>
      </>}
    </div>
    <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-line pt-2">
      {onModelChange && <CodingModelPicker agentModel={agentModel} model={model || ''} reasoningLevel={reasoningLevel || ''} onChange={onModelChange} />}
      {cachePct !== undefined && workspace?.status === 'ready' && <button type="button" onClick={() => {setSettingsTab('usage');setSettingsOpen(true);}} className="rounded-full border border-line px-2.5 py-1 text-xs text-secondary hover:bg-hover">{cachePct == null ? t('coding.cacheUnknown') : t('coding.cachePercent',{percent:Math.round(cachePct)})}</button>}
      {workspace?.status === 'ready' && <Button size="sm" variant="secondary" aria-label={t('coding.workspaceSettings')} title={t('coding.workspaceSettings')} disabled={working || busy} onClick={() => {setSettingsTab('environment');setSettingsOpen(true);}}><Settings2 aria-hidden="true" className="h-4 w-4" /></Button>}
    </div>
    {continued&&<a className="mt-2 block text-sm text-brand underline" href={`/${continued}`}>{t('coding.ownership.openContinued')}</a>}
    {handoff&&workspace&&<div role="group" aria-label={t('coding.ownership.continue')} className="mt-2 space-y-2 rounded border border-line p-3 text-sm">
     <p>{t('coding.ownership.hint')}</p>
     <Button disabled={working||busy} size="sm" onClick={()=>void act(async()=>{
      if(workspace.execution_kind==='local')await requireLocalDesktop('handoff_support');
      const result=await codingApi.handoff(conversationId!,workspace);
      setHandoff(false);setWorkspace(null);setContinued(result.conversation_id);onOpenConversation?.(result.conversation_id);
     })}>{t('coding.ownership.confirm')}</Button>
     <Button variant="ghost" size="sm" disabled={working} onClick={()=>setHandoff(false)}>{t('coding.cancel')}</Button>
    </div>}
    {!workspace && <p className="mt-1 text-xs text-secondary">{t(repositories.find(r => r.id === connector)?.connection_type === 'local' ? 'coding.localSetupHint' : 'coding.setupHint')}</p>}
    {workspace?.execution_kind === 'local' && workspace.git_status === 'none' && <p className="mt-1 text-xs text-secondary">{t('coding.gitOptionalHint')}</p>}
    {workspace?.execution_kind === 'local' && workspace.git_status === 'unknown' && <p role="status" className="mt-1 text-xs text-secondary">{t('coding.gitStatusUnknownHint')}</p>}
    {workspace?.status === 'provisioning' && <p role="status" aria-live="polite" className="mt-1 text-xs text-secondary">{t('coding.preparing')}</p>}
    {workspace?.status === 'failed' && !error && <p role="alert" className="mt-1 text-sm text-danger">{workspace.operations.find(op => op.operation === 'initialize' && op.result.error)?.result.error || t('coding.workspaceFailed')}</p>}
    {error && <p role="alert" className="mt-2 break-words text-sm text-danger">{error}</p>}
    <Modal open={settingsOpen} onClose={() => setSettingsOpen(false)} title={t('coding.workspaceSettings')} className="max-w-3xl">
      <div className="space-y-4 p-4">
        <div role="tablist" aria-label={t('coding.workspaceSettings')} className="flex flex-wrap gap-1 border-b border-line pb-2">
          {(['environment','usage','approvals'] as const).map(tab => <button key={tab} role="tab" aria-selected={settingsTab===tab} onClick={()=>setSettingsTab(tab)} className={`rounded px-3 py-1.5 text-xs ${settingsTab===tab ? 'bg-soft font-medium text-primary' : 'text-secondary hover:bg-hover'}`}>{t(`coding.settingsTab.${tab}`)}</button>)}
        </div>
        {settingsTab === 'environment' && <>
          {workspace?.execution_kind && workspace.status === 'ready' && <CodingRuntimePanel key={workspace.id} workspace={workspace} embedded />}
        </>}
        {settingsTab === 'usage' && conversationId && workspace && <CodingUsagePanel conversationId={conversationId} version={activityVersion} embedded />}
        {settingsTab === 'approvals' && workspace?.execution_kind === 'local' && <section className="space-y-2 rounded-lg border border-line p-3">
          <h3 className="m-0 text-sm font-medium">{t('coding.commandApprovals')}</h3>
          <p className="m-0 text-xs text-secondary">{t('coding.commandApprovalsHint')}</p>
          <Button size="sm" variant="secondary" disabled={working || busy} onClick={() => void act(async () => { const bridge = window.electronAPI?.localCoding; const token = getToken(); if (!bridge?.clearCommandRules || !token) throw new Error(t('coding.localRestartRequired')); await bridge.clearCommandRules({token, workspace_id: workspace.id}); })}>{t('coding.resetCommandRules')}</Button>
        </section>}
        {error && <p role="alert" className="m-0 break-words text-sm text-danger">{error}</p>}
      </div>
    </Modal>
    <Modal open={open} onClose={() => { setOpen(false); setPublishing(false); setClosing(false); }} title={t('coding.review')} className="max-w-4xl">
      <div className="space-y-4 p-4">
        <p className="break-all text-xs text-secondary">{workspace?.repository} · {gitLabel ?? workspace?.git_branch ?? workspace?.base_branch}{gitCommit ? ` · ${gitCommit.slice(0, 12)}` : ''}</p>
        <h3 className="font-medium">{t('coding.changes', { count: review?.files.length || 0 })}</h3>
        <ul className="max-h-32 overflow-y-auto text-sm">{review?.files.map(f => <li key={f.path} className="break-all">{f.status} · {f.path}{f.binary ? ' (binary)' : ''}</li>)}</ul>
        <pre tabIndex={0} aria-label={t('coding.diff')} className="max-h-80 overflow-auto rounded-lg border border-line bg-canvas p-3 text-xs">{review?.diff || t('coding.noChanges')}</pre>
        {review?.truncated && <p role="status" className="text-sm text-warning">{t('coding.truncated')}</p>}
        <h3 className="font-medium">{t('coding.commands')}</h3>
        <div className="max-h-64 space-y-2 overflow-y-auto">{workspace?.operations.filter(op => op.operation === 'command').map(op => <details key={op.id} className="rounded-lg border border-line p-2 text-xs">
          <summary className="cursor-pointer break-words">{op.detail} · {op.status}{op.result.exit_code !== undefined ? ` · exit ${op.result.exit_code}` : ''}</summary>
          <pre tabIndex={0} className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words">{op.result.error || op.result.stdout || t('coding.noOutput')}</pre>
          {op.result.output_truncated && <p>{t('coding.truncated')}</p>}
        </details>)}</div>
        {workspace?.review_url && <a href={workspace.review_url} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer" className="text-sm text-brand underline">{t('coding.openReview')}</a>}
        {publishing ? <form onSubmit={e => { e.preventDefault(); void act(async () => { const result = await codingApi.publish(conversationId!, review!.revision, title, description); setWorkspace(w => w ? {...w, review_url: result.url} : w); setPublishing(false); }); }} className="space-y-3 rounded-lg border border-line p-3">
          <p className="text-sm">{t('coding.publishHint', { branch: workspace?.working_branch })}</p>
          <label className="block text-sm">{t('coding.title')}<Input value={title} maxLength={200} onChange={e => setTitle(e.target.value)} required /></label>
          <label className="block text-sm">{t('coding.description')}<Textarea value={description} maxLength={12000} onChange={e => setDescription(e.target.value)} /></label>
          <Button type="submit" disabled={working || !title.trim()}>{t('coding.confirmPublish')}</Button>
          <Button type="button" variant="ghost" onClick={() => setPublishing(false)}>{t('coding.cancel')}</Button>
        </form> : <div className="flex flex-wrap gap-2">
          {workspace?.execution_kind !== 'local' && <Button disabled={working || !review?.files.length || !!workspace?.review_url} onClick={() => { setPublishing(true); setTitle(''); }}>{t('coding.publish')}</Button>}
          <Button variant="secondary" disabled={working} onClick={() => act(async () => { setReview(await codingApi.review(conversationId!)); await load(); })}><RefreshCw aria-hidden="true" className="mr-1 h-3 w-3" />{t('coding.refresh')}</Button>
          <Button variant="ghost" disabled={working} onClick={() => setClosing(true)}>{t('coding.close')}</Button>
        </div>}
        {workspace?.execution_kind === 'local' && <p className="text-xs text-secondary">{t('coding.localReviewHint')}</p>}
        {closing && <div role="group" aria-label={t('coding.close')} className="space-y-2 rounded-lg border border-danger p-3 text-sm"><p>{t(workspace?.execution_kind === 'local' ? 'coding.localCloseHint' : 'coding.closeHint')}</p><Button disabled={working} onClick={() => act(async () => { await codingApi.close(conversationId!); setWorkspace(null); setReview(null); setClosing(false); setOpen(false); })}>{t(workspace?.execution_kind === 'local' ? 'coding.localConfirmClose' : 'coding.confirmClose')}</Button><Button variant="ghost" onClick={() => setClosing(false)}>{t('coding.cancel')}</Button></div>}
        <p role="status" aria-live="polite" className="text-xs text-secondary">{working ? t('coding.working') : ''}</p>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      </div>
    </Modal>
  </section>;
}
