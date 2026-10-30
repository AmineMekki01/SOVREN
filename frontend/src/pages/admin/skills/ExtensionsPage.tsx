import {useCallback,useEffect,useState} from 'react';
import {useTranslation} from 'react-i18next';
import Button from '@/components/ui/Button';
import {request} from '@/lib/api-client';

interface Extension {slug:string;version:string;name:string;description:string;digest:string;enabled:boolean;manifest:{handlers:string[];deny_handlers?:string[];audit_tools?:boolean}}
interface Assignment {slug:string;version:string;digest:string;tools:Record<string,string>}
interface Agent {slug:string;name:string;published:boolean;assignments:Assignment[]}
interface Tool {slug:string;name:string;handler_key:string;read_only:boolean}

export default function ExtensionsPage({staff=false}:{staff?:boolean}){
 const {t}=useTranslation('admin');
 const [rows,setRows]=useState<Extension[]>([]),[agents,setAgents]=useState<Agent[]>([]),[tools,setTools]=useState<Tool[]>([]);
 const [agent,setAgent]=useState(''),[choice,setChoice]=useState(''),[selected,setSelected]=useState<string[]>([]),[review,setReview]=useState(false);
 const [error,setError]=useState(''),[busy,setBusy]=useState(false),[loading,setLoading]=useState(true);
 const [manifest,setManifest]=useState(JSON.stringify({slug:'repository-tools',version:'1.0.0',name:'Repository tools',description:'Read, edit and verify an assigned repository.',handlers:['coding_workspace'],deny_handlers:[],audit_tools:true},null,2));
 const load=useCallback(async()=>{
  setLoading(true);
  try{
   if(staff)setRows(await request<Extension[]>('/platform/extensions'));
   else{
    const [data,definitions]=await Promise.all([request<{catalogue:Extension[];agents:Agent[]}>('/admin/extensions'),request<Tool[]>('/admin/tool-definitions')]);
    setRows(data.catalogue);setAgents(data.agents);setTools(definitions);setAgent(current=>data.agents.some(row=>row.slug===current)?current:data.agents[0]?.slug||'');
   }
  }catch(e){setError((e as Error).message);}finally{setLoading(false);}
 },[staff]);
 useEffect(()=>{void load();},[load]);
 async function act(action:()=>Promise<unknown>){setBusy(true);setError('');try{await action();setReview(false);await load();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 const extension=rows.find(row=>`${row.slug}@${row.version}`===choice);
 const target=agents.find(row=>row.slug===agent);
 return <div className="space-y-5 p-1">
  <h1 className="text-xl font-semibold">{t('extensions.title')}</h1>
  <p className="max-w-3xl text-sm text-secondary">{t(staff?'extensions.staffHint':'extensions.tenantHint')}</p>
  {error&&<p role="alert" className="rounded border border-danger p-3 text-sm text-danger">{error}</p>}
  {loading&&<p role="status">{t('extensions.loading')}</p>}
  {staff?<form className="space-y-3 rounded-xl border border-line bg-card p-4" onSubmit={event=>{event.preventDefault();void act(async()=>{await request('/platform/extensions',{method:'POST',body:JSON.stringify(JSON.parse(manifest))});});}}>
   <label className="block text-sm">{t('extensions.manifest')}<textarea required className="mt-1 block min-h-64 w-full rounded border border-line bg-canvas p-3 font-mono text-xs" value={manifest} onChange={e=>setManifest(e.target.value)} /></label>
   <Button disabled={busy} type="submit">{t('extensions.approve')}</Button>
  </form>:<section className="space-y-3 rounded-xl border border-line bg-card p-4">
   <label className="block text-sm">{t('extensions.agent')}<select className="ml-2 max-w-full rounded border border-line bg-card p-2" value={agent} onChange={e=>{setAgent(e.target.value);setReview(false);}}>{agents.map(row=><option key={row.slug} value={row.slug}>{row.name||row.slug}</option>)}</select></label>
   <label className="block text-sm">{t('extensions.version')}<select className="ml-2 max-w-full rounded border border-line bg-card p-2" value={choice} onChange={e=>{setChoice(e.target.value);setSelected([]);setReview(false);}}><option value="">{t('extensions.choose')}</option>{rows.map(row=><option key={row.slug+row.version} value={`${row.slug}@${row.version}`}>{row.name} · {row.version}</option>)}</select></label>
   {extension&&<>
    <p className="text-sm">{extension.description}</p>
    <fieldset className="space-y-2"><legend className="mb-2 text-sm font-medium">{t('extensions.tools')}</legend>{tools.filter(tool=>extension.manifest.handlers.includes(tool.handler_key)).map(tool=><label key={tool.slug} className="flex items-start gap-2 text-sm"><input type="checkbox" checked={selected.includes(tool.slug)} disabled={busy||review} onChange={e=>setSelected(current=>e.target.checked?[...current,tool.slug]:current.filter(value=>value!==tool.slug))}/><span>{tool.name} · {t(tool.read_only?'extensions.readOnly':'extensions.canWrite')}</span></label>)}</fieldset>
    {!!extension.manifest.deny_handlers?.length&&<p className="text-sm">{t('extensions.denied')}: {extension.manifest.deny_handlers.join(', ')}</p>}
    {review?<div className="space-y-2 rounded border border-line p-3 text-sm"><p>{t('extensions.review',{agent:target?.name||agent,version:`${extension.name} ${extension.version}`,tools:selected.join(', ')})}</p><p>{t(target?.published?'extensions.draft':'extensions.immediate')}</p><Button disabled={busy} onClick={()=>void act(()=>request(`/admin/agents/${encodeURIComponent(agent)}/extensions`,{method:'PUT',body:JSON.stringify({slug:extension.slug,version:extension.version,digest:extension.digest,tool_slugs:selected})}))}>{t('extensions.install')}</Button><Button variant="ghost" disabled={busy} onClick={()=>setReview(false)}>{t('extensions.cancel')}</Button></div>:<Button disabled={busy||!agent||!selected.length} onClick={()=>setReview(true)}>{t('extensions.reviewAction')}</Button>}
   </>}
   {target?.assignments?.map(item=><div key={item.slug} className="flex flex-wrap items-center gap-3 border-t border-line pt-3 text-sm"><span className="break-all">{item.slug} · {item.version}</span><Button variant="secondary" size="sm" disabled={busy} onClick={()=>void act(()=>request(`/admin/agents/${encodeURIComponent(agent)}/extensions/${encodeURIComponent(item.slug)}`,{method:'DELETE'}))}>{t('extensions.remove')}</Button></div>)}
  </section>}
  <div className="grid gap-3 md:grid-cols-2">{rows.map(row=><article key={row.slug+row.version} className="space-y-2 rounded-xl border border-line bg-card p-4"><h2 className="font-semibold">{row.name} · {row.version}</h2><p className="text-sm text-secondary">{row.description}</p><p className="break-all text-xs text-tertiary">SHA256: {row.digest}</p><details className="text-xs"><summary className="cursor-pointer">{t('extensions.manifest')}</summary><pre tabIndex={0} className="mt-2 overflow-auto whitespace-pre-wrap">{JSON.stringify(row.manifest,null,2)}</pre></details>{staff&&<Button size="sm" variant="secondary" disabled={busy} onClick={()=>void act(()=>request(`/platform/extensions/${encodeURIComponent(row.slug)}/${encodeURIComponent(row.version)}`,{method:'PUT',body:JSON.stringify({enabled:!row.enabled})}))}>{t(row.enabled?'extensions.revoke':'extensions.enable')}</Button>}</article>)}</div>
 </div>;
}
