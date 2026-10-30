import {useEffect, useState} from 'react';
import {useTranslation} from 'react-i18next';
import {codingApi, type CodingUsage} from './api';

export default function CodingUsagePanel({conversationId, version}: {conversationId:string;version:number}) {
 const {t}=useTranslation();
 const [open,setOpen]=useState(false),[usage,setUsage]=useState<CodingUsage|null>(null),[error,setError]=useState('');
 useEffect(()=>{
  setUsage(null);setError('');
 },[conversationId]);
 useEffect(()=>{
  if(!open)return;
  let active=true;
  codingApi.usage(conversationId).then(value=>{if(active){setUsage(value);setError('');}}).catch(e=>{if(active)setError(e.message);});
  return()=>{active=false;};
 },[conversationId,version,open]);
 const number=(value:number|null|undefined)=>value==null?t('coding.usage.unknown'):value.toLocaleString(undefined,{maximumFractionDigits:4});
 return <details className="mt-2 rounded-lg border border-line text-xs" onToggle={event=>setOpen(event.currentTarget.open)}>
  <summary className="cursor-pointer px-3 py-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand">{t('coding.usage.title')}</summary>
  {open&&<div className="space-y-3 border-t border-line p-3">
   {error&&<p role="alert" className="text-danger">{error}</p>}
   {!usage&&!error&&<p role="status">{t('coding.usage.loading')}</p>}
   {usage&&<>
    <p>{t('coding.usage.overview',{calls:usage.summary.calls,share:usage.summary.cache_share_pct==null?number(null):`${number(usage.summary.cache_share_pct)}%`,credits:number(usage.summary.credits)})}</p>
    <p className="text-secondary">{t('coding.usage.coverage',{reported:usage.summary.reported_calls,unknown:usage.summary.unreported_calls})}</p>
    {!!usage.summary.unpriced_calls&&<p role="status" className="text-warning">{t('coding.usage.unpriced',{count:usage.summary.unpriced_calls})}</p>}
    <p className="text-secondary">{t('coding.usage.hint')}</p>
    {usage.by_model.map(row=><div key={row.model} className="space-y-1 rounded border border-line p-2">
     <p className="break-all font-medium">{row.model}</p>
     <p>{t('coding.usage.tokens',{input:number(row.input_tokens),output:number(row.output_tokens),read:number(row.cache_read_tokens),write:number(row.cache_write_tokens),reasoning:number(row.reasoning_tokens)})}</p>
     {row.provider_cost_usd!=null&&<p>{t('coding.usage.providerCost',{cost:number(row.provider_cost_usd)})}</p>}
    </div>)}
    <details><summary className="cursor-pointer">{t('coding.usage.recent')}</summary><ol className="mt-2 space-y-2">{usage.recent_calls.map(row=><li key={row.id} className="rounded border border-line p-2">
     <p className="break-all">{row.model} · {row.operation} · {new Date(row.created_at).toLocaleString()}</p>
     <p>{t('coding.usage.tokens',{input:number(row.input_tokens),output:number(row.output_tokens),read:number(row.cache_read_tokens),write:number(row.cache_write_tokens),reasoning:number(row.reasoning_tokens)})}</p>
     <p>{t('coding.usage.costStatus')}: {row.cost_status}</p>
    </li>)}</ol></details>
   </>}
  </div>}
 </details>;
}
