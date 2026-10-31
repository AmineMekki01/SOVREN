import {useEffect, useState} from 'react';
import {useTranslation} from 'react-i18next';
import {codingApi, type CodingUsage} from './api';

/** User-facing prompt-cache diagnostics. Provider pricing is intentionally hidden. */
export default function CodingUsagePanel({conversationId, version, defaultOpen = false, embedded = false}: {
  conversationId:string; version:number; defaultOpen?:boolean; embedded?:boolean;
}) {
 const {t}=useTranslation();
 const [open,setOpen]=useState(false),[usage,setUsage]=useState<CodingUsage|null>(null),[error,setError]=useState('');
 useEffect(()=>{
  setUsage(null);setError('');
 },[conversationId]);
 useEffect(()=>{
  if(!open && !defaultOpen && !embedded)return;
  let active=true;
  codingApi.usage(conversationId).then(value=>{if(active){setUsage(value);setError('');}})
    .catch(e=>{if(active)setError(e.message);});
  return()=>{active=false;};
 },[conversationId,version,open,defaultOpen,embedded]);
 const number=(value:number|null|undefined)=>value==null?t('coding.usage.unknown'):value.toLocaleString();
 const percent=usage?.summary.cache_share_pct;
 const content=<div className={embedded ? 'space-y-4' : 'space-y-3 border-t border-line p-3'}>
  {error&&<p role="alert" className="text-danger">{error}</p>}
  {!usage&&!error&&<p role="status" className="text-secondary">{t('coding.usage.loading')}</p>}
  {usage&&<>
   <div className="flex flex-wrap items-end justify-between gap-3">
    <div>
     <p className="m-0 text-2xl font-semibold text-primary">{percent==null?t('coding.usage.unknown'):`${Math.round(percent)}%`}</p>
     <p className="m-0 text-xs text-secondary">{t('coding.usage.cacheReuse')}</p>
    </div>
    <p className="m-0 text-xs text-secondary">{t('coding.usage.calls',{count:usage.summary.calls})}</p>
   </div>
   <div className="h-1.5 overflow-hidden rounded-full bg-line" role="img" aria-label={t('coding.usage.cacheReuse')}>
    <div className="h-full rounded-full bg-brand" style={{width:`${Math.max(0,Math.min(100,percent||0))}%`}} />
   </div>
   <p className="m-0 text-xs text-secondary">{t('coding.usage.tokensShort',{input:number(usage.summary.input_tokens),output:number(usage.summary.output_tokens)})}</p>
   <p className="m-0 text-xs text-secondary">{t('coding.usage.coverage',{reported:usage.summary.reported_calls,unknown:usage.summary.unreported_calls})}</p>
   {usage.by_model.map(row=><div key={row.model} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-2 text-xs">
    <span className="break-all font-medium">{row.model}</span>
    <span className="text-secondary">{row.cache_share_pct==null?t('coding.usage.unknown'):`${Math.round(row.cache_share_pct)}% ${t('coding.usage.cached')}`}</span>
   </div>)}
   <details>
    <summary className="cursor-pointer text-xs text-secondary">{t('coding.usage.recent')}</summary>
    <ol className="mt-2 space-y-2 p-0">{usage.recent_calls.map(row=><li key={row.id} className="rounded-lg border border-line p-2 text-xs">
     <p className="m-0 break-all">{row.model} · {row.operation} · {new Date(row.created_at).toLocaleString()}</p>
     <p className="m-0 mt-1 text-secondary">{t('coding.usage.tokensShort',{input:number(row.input_tokens),output:number(row.output_tokens)})}</p>
    </li>)}</ol>
   </details>
  </>}
 </div>;
 if (embedded) return <section aria-label={t('coding.usage.title')}>{content}</section>;
 return <details open={defaultOpen||undefined} className="mt-2 rounded-lg border border-line text-xs" onToggle={event=>setOpen(event.currentTarget.open)}>
  <summary className="cursor-pointer px-3 py-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand">{t('coding.usage.title')}</summary>
  {content}
 </details>;
}
