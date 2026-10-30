import {useEffect,useState} from 'react';
import {useTranslation} from 'react-i18next';
import Button from '@/components/ui/Button';
import Modal from '@/components/ui/Modal';
import Input from '@/components/ui/Input';
import {skillsApi,type Skill,type BundlePreview,type SkillRevision} from './api';

export function SkillBundleImport({skill,onClose,onSaved}:{skill?:Skill;onClose:()=>void;onSaved:()=>Promise<void>}) {
 const {t}=useTranslation('admin');
 const [preview,setPreview]=useState<BundlePreview|null>(null),[source,setSource]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 async function inspect(file:File) {
  setBusy(true);setError('');setPreview(null);
  try{
   if(file.size>512000)throw new Error(t('skills.bundle.limit'));
   const result=file.name.toLowerCase().endsWith('.zip')?await skillsApi.previewSkillArchive(file):await skillsApi.previewSkillBundle({files:{'SKILL.md':await file.text()},source:file.name});
   setPreview(result);setSource(result.source||'');
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function publish(){
  if(!preview)return;setBusy(true);setError('');
  try{
   const body={files:preview.files,source,expected_revision:skill?.revision};
   if(skill)await skillsApi.replaceSkillBundle(skill.id,body);else await skillsApi.importSkillBundle(body);
   await onSaved();onClose();
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 return <Modal open onClose={()=>{if(!busy)onClose();}} title={t('skills.bundle.import')} className="max-w-2xl">
  <div className="space-y-4 p-5">
   <p className="text-sm text-secondary">{t('skills.bundle.hint')}</p>
   <label className="block text-sm">{t('skills.bundle.file')}<input className="mt-1 block w-full" type="file" accept=".md,.zip" disabled={busy} onChange={e=>{const file=e.target.files?.[0];if(file)void inspect(file);}} /></label>
   {preview&&<>
    <h3 className="font-semibold">{preview.name}{skill&&` · v${(skill.revision||1)+1}`}</h3>
    <p className="text-sm">{preview.description}</p>
    <label className="block text-sm">{t('skills.bundle.source')}<Input value={source} maxLength={2000} onChange={e=>setSource(e.target.value)} disabled={busy}/></label>
    <pre tabIndex={0} className="max-h-64 overflow-auto whitespace-pre-wrap rounded border border-line bg-canvas p-3 text-xs">{preview.content}</pre>
    <ul className="text-xs">{Object.keys(preview.resources).map(path=><li key={path} className="break-all">{path}</li>)}</ul>
    <p className="break-all text-xs text-tertiary">SHA256: {preview.digest}</p>
    <Button disabled={busy} onClick={()=>void publish()}>{t('skills.bundle.publish')}</Button>
   </>}
   {busy&&<p role="status">{t('skills.saving')}</p>}
   {error&&<p role="alert" className="text-sm text-danger">{error}</p>}
  </div>
 </Modal>;
}

export function SkillRevisionHistory({skill,onSaved}:{skill:Skill;onSaved:()=>Promise<void>}){
 const {t}=useTranslation('admin');
 const [rows,setRows]=useState<SkillRevision[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 useEffect(()=>{let active=true;skillsApi.skillRevisions(skill.id).then(value=>{if(active)setRows(value);}).catch(e=>{if(active)setError(e.message);});return()=>{active=false;};},[skill.id,skill.revision]);
 async function rollback(revision:number){setBusy(true);setError('');try{await skillsApi.rollbackSkill(skill.id,revision);await onSaved();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <details className="rounded border border-line p-3 text-sm"><summary className="cursor-pointer">{t('skills.bundle.history')} · v{skill.revision||1}</summary>
  <p className="mt-2 break-all text-xs text-secondary">{skill.source}</p>
  {rows.map(row=><details key={row.revision} className="mt-2 rounded border border-line p-2"><summary className="cursor-pointer">v{row.revision} · {row.name}</summary>
   <pre tabIndex={0} className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap text-xs">{row.content}</pre>
   {Object.entries(row.resources).map(([path,content])=><details key={path} className="mt-2"><summary className="cursor-pointer break-all">{path}</summary><pre tabIndex={0} className="max-h-48 overflow-auto whitespace-pre-wrap text-xs">{content}</pre></details>)}
   {row.revision!==(skill.revision||1)&&<Button size="sm" disabled={busy} onClick={()=>void rollback(row.revision)}>{t('skills.bundle.rollback',{revision:row.revision})}</Button>}
  </details>)}
  {error&&<p role="alert" className="text-danger">{error}</p>}
 </details>;
}

export function SkillRevisionPicker({slug,skill}:{slug:string;skill:Skill}){
 const {t}=useTranslation('admin');
 const [revision,setRevision]=useState(skill.assigned_revision||skill.revision||1),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 async function pin(value:number){setBusy(true);setError('');try{await skillsApi.pinSkillRevision(slug,skill.id,value);setRevision(value);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <div onClick={event=>event.stopPropagation()}><label className="text-xs">{t('skills.bundle.pinned')}<select className="ml-2 rounded border border-line bg-card p-1" value={revision} disabled={busy} onChange={e=>void pin(Number(e.target.value))}>{Array.from({length:skill.revision||1},(_,index)=>index+1).map(value=><option key={value} value={value}>v{value}</option>)}</select></label>{error&&<p role="alert" className="text-xs text-danger">{error}</p>}</div>;
}
