import { useEffect, useState } from 'react';
import { FileText, Globe, Info, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import Plot from '@/components/ui/LazyPlot';
import Modal from '@/components/ui/Modal';
import ChartDataTable, { plotlyTableRows } from '@/components/ui/ChartDataTable';
import type { Agent } from '@/lib/api';
import type { DisplayMessage, SourceInfo } from '../components/MessageList';
import type { StepPayload } from '../hooks/useChatStream';
import { dedupeSources, openSourceDocument } from '../citations';
import { safeDocumentUrl } from '../externalContent';
import { useEvidence } from './EvidenceContext';
import EvidenceBlock, { downloadEvidence } from './EvidenceBlock';


function useWideEvidence() {
  const [wide, setWide] = useState(() => window.matchMedia?.('(min-width: 1280px)').matches ?? window.innerWidth >= 1280);
  useEffect(() => {
    const media = window.matchMedia?.('(min-width: 1280px)');
    const update = () => setWide(media?.matches ?? window.innerWidth >= 1280);
    media?.addEventListener('change', update); window.addEventListener('resize', update);
    return () => { media?.removeEventListener('change', update); window.removeEventListener('resize', update); };
  }, []);
  return wide;
}

export function SourceEvidence({ sources, rank }: { sources: SourceInfo[]; rank?: number }) {
  const { t } = useTranslation();
  const [error, setError] = useState(false);
  const [opening, setOpening] = useState<string | null>(null);
  const { dedupedSources } = dedupeSources(sources);
  if (!dedupedSources.length) return <p className="evidence-note">{t('chat.evidence.noSources')}</p>;
  return <div className="space-y-3">
    <p className="text-xs leading-6 text-secondary">{t('chat.evidence.sourceHint')}</p>
    {dedupedSources.map(source => {
      const href = safeDocumentUrl(source.download_url ?? source.url);
      const content = <><span className="text-xs text-brand">[{source.rank}]</span><span className="block text-sm font-medium text-primary">{source.title}</span>{source.url && <span className="mt-1 block break-all text-xs text-secondary">{safeDocumentUrl(source.url) ? new URL(safeDocumentUrl(source.url)!).hostname : ''}</span>}</>;
      const style = `block rounded-lg border p-3 ${rank === source.rank ? 'border-brand bg-brand-soft' : 'border-line bg-card'}`;
      return href ? <a key={`${source.id}-${source.rank}`} href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer" className={style} aria-busy={opening === source.id || undefined} onClick={source.download_url ? async event => {
        event.preventDefault(); if (opening) return; setOpening(source.id); setError(false);
        try { await openSourceDocument(source.download_url!, t('chat.messages.openingSource')); }
        catch { setError(true); } finally { setOpening(null); }
      } : undefined}>{content}</a> : <div key={`${source.id}-${source.rank}`} className={style}>{content}</div>;
    })}
    {opening && <p role="status" className="text-xs text-secondary">{t('chat.messages.openingSource')}</p>}
    {error && <p role="alert" className="text-xs text-danger">{t('chat.messages.sourceOpenFailed')}</p>}
  </div>;
}

function ChartEvidence({ chart, id }: { chart: unknown; id: string }) {
  const { t } = useTranslation();
  if (!chart || typeof chart !== 'object' || !('data' in chart) || !Array.isArray(chart.data)) return <p className="evidence-note">{t('chat.evidence.chartUnavailable')}</p>;
  const layout = 'layout' in chart && chart.layout && typeof chart.layout === 'object' ? chart.layout : {};
  return <div className="space-y-3">
    <p className="text-xs text-secondary">{t('chat.evidence.savedChart')}</p>
    <Plot data={chart.data as any} layout={{ ...layout, autosize: true, paper_bgcolor: 'transparent', plot_bgcolor: 'transparent', margin: { l: 48, r: 16, t: 40, b: 48 } }} useResizeHandler style={{ width: '100%', height: 360 }} config={{ displaylogo: false, responsive: true, displayModeBar: false }} />
    <ChartDataTable caption={id} columns={[t('a11y.series'), t('a11y.point'), t('a11y.value')]} rows={plotlyTableRows(chart.data)} />
    <button type="button" className="evidence-small-button" onClick={() => downloadEvidence('chart-data.json', JSON.stringify(chart, null, 2), 'application/json')}>{t('chat.evidence.downloadChartData')}</button>
  </div>;
}

function StepEvidence({ step, message, tab }: { step: StepPayload; message: DisplayMessage; tab: string }) {
  const { t } = useTranslation();
  const analysis = step.step === 'analysis_activity';
  const research = message.agent_type === 'deep_research';
  const running = step.status === 'running' && message.streaming;
  const unfinished = step.status === 'running' && !message.streaming;
  if (tab === 'sources') return <><SourceEvidence sources={message.sources ?? []} />{!!step.data_files?.length && <div><h3 className="evidence-label">{t('chat.evidence.dataFiles')}</h3>{step.data_files.map(name => <p key={name} className="break-all font-mono text-xs text-primary">{name}</p>)}</div>}{step.saved_results?.map(result => <section key={result.id} className="space-y-2 rounded-lg border border-line p-3"><h3 className="text-sm font-medium text-primary">{result.label}</h3><p className="break-words text-xs text-secondary">{result.description}</p><dl className="space-y-2 break-all font-mono text-[11px]"><div><dt className="evidence-label">{t('chat.evidence.resultId')}</dt><dd>{result.id}</dd></div><div><dt className="evidence-label">{t('chat.evidence.codeHash')}</dt><dd>{result.code_sha256}</dd></div>{result.files.map(file => <div key={file.id}><dt className="evidence-label">{t('chat.evidence.fileVersion')}</dt><dd>{file.id} · {file.version}</dd></div>)}</dl><p className="evidence-note">{t('chat.evidence.historicalResult')}</p></section>)}</>;
  if (tab === 'input') return <div className="space-y-3">
    <p className="evidence-note">{t('chat.evidence.analysisEnvironment')}</p>
    <EvidenceBlock title={t('chat.evidence.python')} text={step.tool_input?.code ?? ''} filename="calculation.py" dark />
    {step.redacted && <p className="evidence-note">{t('chat.evidence.redacted')}</p>}
    {step.input_truncated && <p className="evidence-note">{t('chat.evidence.inputTruncated')}</p>}
    {!!step.tool_input?.result_ids?.length && <p className="break-all text-xs text-secondary">{t('chat.evidence.savedResults')}: {step.tool_input.result_ids.join(', ')}</p>}
  </div>;
  if (tab === 'output') return <div className="space-y-3">
    {step.output ? <EvidenceBlock title={t('chat.evidence.result')} text={step.output} /> : <p className="evidence-note">{t(running ? 'chat.evidence.waiting' : unfinished ? 'chat.evidence.interrupted' : 'chat.evidence.noOutput')}</p>}
    {step.redacted && <p className="evidence-note">{t('chat.evidence.redacted')}</p>}
    {step.truncated && <p role="status" className="evidence-note">{t('chat.evidence.truncated')}</p>}
    {step.chart_ids?.map(id => <p key={id} className="text-xs text-secondary">{t('chat.evidence.savedChart')}: {id}</p>)}
  </div>;
  if (tab === 'event') return <><EvidenceBlock title={t('chat.evidence.progressEvent')} text={JSON.stringify({ step: step.step, tool: step.tool, detail: step.detail }, null, 2)} filename="progress-event.json" /><p className="evidence-note mt-3">{t(research ? 'chat.evidence.phaseBoundary' : 'chat.evidence.progressBoundary')}</p></>;
  return <div className="space-y-5">
    <section><h3 className="evidence-label">{t('chat.evidence.what')}</h3><p className="whitespace-pre-wrap break-words text-sm leading-7 text-primary">{step.detail || step.tool || t('chat.evidence.progress')}</p>{step.url && <p className="mt-2 break-all text-xs text-secondary">{step.url}</p>}</section>
    {analysis ? <dl className="grid grid-cols-2 gap-4 text-xs">
      <div><dt className="evidence-label">{t('chat.evidence.status')}</dt><dd>{t(unfinished ? 'chat.evidence.activityStatus.interrupted' : step.status === 'completed' ? 'chat.evidence.returned' : `chat.evidence.activityStatus.${step.status || 'running'}`)}</dd></div>
      {step.duration_ms !== undefined && <div><dt className="evidence-label">{t('chat.evidence.duration')}</dt><dd>{(step.duration_ms / 1000).toFixed(1)}s</dd></div>}
    </dl> : <p className="evidence-note">{t(research ? 'chat.evidence.phaseBoundary' : 'chat.evidence.progressBoundary')}</p>}
    {analysis && <p className="evidence-note">{t('chat.evidence.analysisEnvironment')}</p>}
  </div>;
}

export default function ActivityInspector({ messages, agents, conversationId }: { messages: DisplayMessage[]; agents: Agent[]; conversationId: string | null }) {
  const { t } = useTranslation();
  const evidence = useEvidence();
  const wide = useWideEvidence();
  const [tab, setTab] = useState('overview');
  const target = evidence?.target;
  const message = messages.find(m => m.id === target?.messageId);
  useEffect(() => { evidence?.close(); }, [conversationId]); // Selection never crosses conversation boundaries.
  useEffect(() => { setTab(target?.kind === 'activity' ? target.section ?? 'overview' : 'overview'); }, [target]);
  if (!target || !message || !evidence) return null;
  const type = message.agent_type ?? agents.find(a => a.slug === message.agent_id)?.agent_type;
  const steps = message.stepsHistory?.length ? message.stepsHistory : message.step ? [{step: message.step, tool: message.stepTool, detail: message.stepDetail}] : [];
  const step = target.kind === 'activity' ? target.stepId ? [...steps].reverse().find(s => s.id === target.stepId) : steps[target.index] : undefined;
  const analysis = step?.step === 'analysis_activity';
  const tabs = step ? [
    ['overview', t('chat.evidence.overview')],
    ...(analysis ? [['input', t('chat.evidence.calculation')], ['output', t('chat.evidence.result')]] : [['event', t('chat.evidence.progressEvent')]]),
    ['sources', t(analysis ? 'chat.evidence.dataFiles' : 'chat.evidence.sources')],
  ] : [];
  const activeTab = tabs.some(([id]) => id === tab) ? tab : 'overview';
  const title = target.kind === 'sources' ? t('chat.evidence.sources') : target.kind === 'chart' ? t('chat.evidence.chart') : target.kind === 'attachment' ? message.attachments?.[target.index]?.filename ?? t('chat.evidence.files') : step?.detail || step?.tool || t('chat.evidence.progress');
  const body = <>
    <header className="shrink-0 border-b border-line bg-card p-4">
      <div className="mb-3 flex items-center justify-between gap-2"><span className="evidence-label mb-0 flex items-center gap-2">{type === 'deep_research' ? <Globe className="h-4 w-4" /> : <Info className="h-4 w-4" />}{t('chat.evidence.inspector')}</span><button type="button" className="evidence-icon-button" onClick={evidence.close} aria-label={t('chat.evidence.close')}><X className="h-4 w-4" /></button></div>
      <h2 className="break-words text-base font-semibold leading-6 text-primary">{title}</h2>
      <p className="mt-2 text-xs text-secondary">{agents.find(a => a.slug === message.agent_id)?.name ?? message.agent_id}</p>
      {!!tabs.length && <div role="group" aria-label={t('chat.evidence.sections')} className="mt-4 flex gap-4 overflow-x-auto">{tabs.map(([id, name]) => <button type="button" key={id} aria-pressed={activeTab === id} onClick={() => setTab(id)} className={`shrink-0 border-b-2 pb-2 text-xs ${activeTab === id ? 'border-brand font-medium text-brand' : 'border-transparent text-secondary'}`}>{name}</button>)}</div>}
    </header>
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      {target.kind === 'activity' && (step ? <StepEvidence step={step} message={{ ...message, agent_type: type }} tab={activeTab} /> : <p className="evidence-note">{t('chat.evidence.noRecordedInput')}</p>)}
      {target.kind === 'sources' && <SourceEvidence sources={message.sources ?? []} rank={target.rank} />}
      {target.kind === 'chart' && <ChartEvidence chart={message.chart_data?.[target.chartId]} id={target.chartId} />}
      {target.kind === 'attachment' && <><p className="evidence-note">{message.attachments?.[target.index]?.extractionStatus || t('chat.evidence.extractionUnknown')}</p>{message.attachments?.[target.index]?.extractedText ? <EvidenceBlock title={t('chat.evidence.extractedContent')} text={message.attachments[target.index].extractedText!} /> : <p className="evidence-note">{t('chat.evidence.noExtractedContent')}</p>}</>}
    </div>
    <footer className="flex shrink-0 items-center gap-2 border-t border-line p-3 text-[11px] text-secondary"><FileText className="h-3.5 w-3.5" />{t('chat.evidence.recordedEvidence')}</footer>
  </>;
  return target.kind === 'activity' && target.expanded ? <Modal open onClose={evidence.close} ariaLabel={t('chat.evidence.inspector')} size="wide" className="flex max-h-[92dvh] flex-col">{body}</Modal> : wide ? <aside aria-label={t('chat.evidence.inspector')} className="flex h-full w-[380px] min-w-0 shrink-0 flex-col border-l border-line bg-app-surface 2xl:w-[420px]">{body}</aside> : <Modal open onClose={evidence.close} ariaLabel={t('chat.evidence.inspector')} overlayClassName="items-stretch justify-end p-0 sm:p-0" className="flex h-full max-w-lg flex-col rounded-none">{body}</Modal>;
}
