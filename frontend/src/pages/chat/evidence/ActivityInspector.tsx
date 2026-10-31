import { useEffect, useState } from 'react';
import { Code2, FileText, Globe, Info, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import Plot from 'react-plotly.js';
import Modal from '@/components/ui/Modal';
import ChartDataTable, { plotlyTableRows } from '@/components/ui/ChartDataTable';
import type { Agent } from '@/lib/api';
import type { DisplayMessage, SourceInfo } from '../components/MessageList';
import type { StepPayload } from '../hooks/useChatStream';
import { dedupeSources, openSourceDocument } from '../citations';
import { safeDocumentUrl } from '../externalContent';
import { visibleActivities } from '../coding/CodingActivity';
import { useEvidence } from './EvidenceContext';
import EvidenceBlock, { downloadEvidence } from './EvidenceBlock';
import EvidenceImage, { activityImageSource, isLocalScreenshot } from './EvidenceImage';
import DiffView from './DiffView';
import FileChanges from './FileChanges';
import WorkspaceChanges from './WorkspaceChanges';
import CommandMeaning from './CommandMeaning';
import { retainedJsonText } from './activityHistory';
import { useRetainedEvidence } from './useRetainedEvidence';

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

function returnedText(step: StepPayload): string | undefined {
  if (!step.output) return step.output;
  // Older coding histories wrapped file reads and reviews in a JSON result.
  if (step.operation === 'read' || step.operation === 'review') {
    try {
      const parsed = JSON.parse(step.output);
      const text = step.operation === 'read' ? parsed.content : parsed.diff;
      if (typeof text === 'string') return text;
    } catch {
      if (step.truncated) return retainedJsonText(step.output, step.operation === 'read' ? 'content' : 'diff') ?? step.output;
    }
  }
  return step.output;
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

function StepEvidence({ step, message, tab, conversationId }: { step: StepPayload; message: DisplayMessage; tab: string; conversationId?: string }) {
  const { t } = useTranslation();
  const coding = step.step === 'coding_activity';
  const analysis = step.step === 'analysis_activity';
  const research = message.agent_type === 'deep_research';
  const retained = useRetainedEvidence(conversationId, message.serverId || message.id, step.id, coding && !message.streaming);
  const output = retained.value?.output ?? returnedText(step);
  const image = activityImageSource(step.image_data, step.artifact_url);
  const jobRunning = ['running', 'queued'].includes(step.job_state || '');
  const running = jobRunning || step.status === 'running' && message.streaming;
  const unfinished = !jobRunning && step.status === 'running' && !message.streaming;
  const input = analysis ? step.tool_input : retained.value?.input ?? Object.fromEntries(Object.entries({ command: step.command, cwd: step.cwd, path: step.path, query: step.query, glob: step.glob }).filter(([, value]) => value !== undefined));
  if (tab === 'sources') return <><SourceEvidence sources={message.sources ?? []} />{!!step.data_files?.length && <div><h3 className="evidence-label">{t('chat.evidence.dataFiles')}</h3>{step.data_files.map(name => <p key={name} className="break-all font-mono text-xs text-primary">{name}</p>)}</div>}{step.saved_results?.map(result => <section key={result.id} className="space-y-2 rounded-lg border border-line p-3"><h3 className="text-sm font-medium text-primary">{result.label}</h3><p className="break-words text-xs text-secondary">{result.description}</p><dl className="space-y-2 break-all font-mono text-[11px]"><div><dt className="evidence-label">{t('chat.evidence.resultId')}</dt><dd>{result.id}</dd></div><div><dt className="evidence-label">{t('chat.evidence.codeHash')}</dt><dd>{result.code_sha256}</dd></div>{result.files.map(file => <div key={file.id}><dt className="evidence-label">{t('chat.evidence.fileVersion')}</dt><dd>{file.id} · {file.version}</dd></div>)}</dl><p className="evidence-note">{t('chat.evidence.historicalResult')}</p></section>)}</>;
  if (tab === 'changes') return <div className="space-y-3">{step.operation === 'review' && <p className="evidence-note">{t('chat.evidence.agentReviewScope')}</p>}{step.operation === 'patch' && <p className="evidence-note">{t('chat.evidence.recordedEditHint')}</p>}{retained.loading && <p role="status" className="text-xs text-secondary">{t('chat.evidence.loadingDetails')}</p>}{(step.operation === 'patch' ? retained.value?.edit_diff : output) ? step.operation === 'review' ? <FileChanges diff={output!} files={retained.value?.files ?? step.files} truncated={!!retained.value?.next_offset || retained.value?.output_limited || !!step.truncated && !retained.value} /> : <DiffView diff={retained.value!.edit_diff!} /> : <p className="evidence-note">{t('chat.evidence.editUnavailable')}</p>}{(step.truncated && !retained.value || retained.value?.input_truncated || retained.value?.next_offset !== null && retained.value?.next_offset !== undefined) && <p className="evidence-note">{t('coding.truncated')}</p>}{retained.value?.next_offset !== null && retained.value?.next_offset !== undefined && <button type="button" disabled={retained.loading} className="evidence-small-button" onClick={() => void retained.loadMore()}>{t('chat.evidence.loadMore')}</button>}</div>;
  if (tab === 'media') return image ? <EvidenceImage src={image} alt={t('coding.runtime.screenshotAlt')} /> : <p className="evidence-note">{t('chat.evidence.localImage')}</p>;
  if (tab === 'input') return <div className="space-y-3">
    <p className="evidence-note">{t(analysis ? 'chat.evidence.analysisEnvironment' : 'chat.evidence.recordedInput')}</p>
    {retained.loading && <p role="status" className="text-xs text-secondary">{t('chat.evidence.loadingDetails')}</p>}
    {retained.unavailable && <p className="evidence-note">{t('chat.evidence.detailsUnavailable')}</p>}
    {analysis && step.tool_input?.code !== undefined ? <EvidenceBlock title={t('chat.evidence.python')} text={step.tool_input.code} filename="calculation.py" dark /> : step.command ? <EvidenceBlock title={t('coding.activityCommand')} text={typeof retained.value?.input.command === 'string' ? retained.value.input.command : step.command} filename="command.txt" dark /> : <EvidenceBlock title={t('chat.evidence.input')} text={JSON.stringify(input, null, 2)} filename="recorded-input.json" />}
    {(step.redacted || retained.value?.redacted) && <p className="evidence-note">{t('chat.evidence.redacted')}</p>}
    {retained.value && step.command && <EvidenceBlock title={t('chat.evidence.input')} text={JSON.stringify(retained.value.input,null,2)} filename="recorded-input.json" />}
    {retained.value && !Object.keys(retained.value.input).length && <p className="evidence-note">{t('chat.evidence.noArguments')}</p>}
    {step.command && <CommandMeaning command={step.command} />}
    {(step.input_truncated || retained.value?.input_truncated) && <p className="evidence-note">{t('chat.evidence.inputTruncated')}</p>}
    {!!step.tool_input?.result_ids?.length && <p className="break-all text-xs text-secondary">{t('chat.evidence.savedResults')}: {step.tool_input.result_ids.join(', ')}</p>}
  </div>;
  if (tab === 'output') return <div className="space-y-3">
    {step.executed === false && <p className="evidence-note">{t('coding.activityNotExecuted')}</p>}
    {output ? <EvidenceBlock title={t(coding ? 'coding.activityOutput' : 'chat.evidence.result')} text={output} /> : <p className="evidence-note">{t(running ? 'coding.activityWaiting' : unfinished ? 'coding.activityInterrupted' : 'coding.noOutput')}</p>}
    {(step.redacted || retained.value?.redacted) && <p className="evidence-note">{t('chat.evidence.redacted')}</p>}
    {(step.truncated && !retained.value || retained.value?.output_limited) && <p role="status" className="evidence-note">{t('coding.truncated')}</p>}
    {retained.loading && <p role="status" className="text-xs text-secondary">{t('chat.evidence.loadingDetails')}</p>}
    {retained.unavailable && <p className="evidence-note">{t('chat.evidence.detailsUnavailable')}</p>}
    {retained.value && <p className="text-xs text-secondary">{t('chat.evidence.outputPage', {loaded: output?.length ?? 0, total:retained.value.total_chars})}</p>}
    {retained.value?.next_offset !== null && retained.value?.next_offset !== undefined && <button type="button" disabled={retained.loading} className="evidence-small-button" onClick={() => void retained.loadMore()}>{t('chat.evidence.loadMore')}</button>}
    {step.chart_ids?.map(id => <p key={id} className="text-xs text-secondary">{t('chat.evidence.savedChart')}: {id}</p>)}
  </div>;
  if (tab === 'event') return <><EvidenceBlock title={t('chat.evidence.progressEvent')} text={JSON.stringify({ step: step.step, tool: step.tool, detail: step.detail }, null, 2)} filename="progress-event.json" /><p className="evidence-note mt-3">{t(research ? 'chat.evidence.phaseBoundary' : 'chat.evidence.progressBoundary')}</p></>;
  return <div className="space-y-5">
    <section><h3 className="evidence-label">{t('chat.evidence.what')}</h3><p className="whitespace-pre-wrap break-words text-sm leading-7 text-primary">{step.detail || step.path || step.tool || step.operation || t('chat.evidence.progress')}</p>{step.path && <code className="mt-2 block break-all text-xs text-secondary">{step.path}</code>}{step.url && <p className="mt-2 break-all text-xs text-secondary">{step.url}</p>}</section>
    {step.reason && <section><h3 className="evidence-label">{t('chat.evidence.why')}</h3><p className="text-sm leading-7 text-primary">{step.reason}</p></section>}
    {step.command && <EvidenceBlock title={t('coding.activityCommand')} text={step.command} filename="command.txt" dark />}
    {step.command && <CommandMeaning command={step.command} />}
    {(coding || analysis) ? <dl className="grid grid-cols-2 gap-4 text-xs">
      {coding && step.cwd && <div><dt className="evidence-label">{t('coding.approvalDirectory')}</dt><dd className="break-all font-mono">{step.cwd}</dd></div>}
      <div><dt className="evidence-label">{t('chat.evidence.status')}</dt><dd>{t(jobRunning ? 'coding.activityStatus.started' : unfinished ? 'coding.activityStatus.interrupted' : analysis && step.status === 'completed' ? 'chat.evidence.returned' : `coding.activityStatus.${step.status || 'running'}`)}</dd></div>
      {step.total_lines !== undefined && <div><dt className="evidence-label">{t('coding.activityLines', {count: step.total_lines})}</dt><dd>{step.total_lines}</dd></div>}
      {coding && step.exit_code !== undefined && <div><dt className="evidence-label">{t('chat.evidence.exitCode')}</dt><dd>{step.exit_code}</dd></div>}
      {step.duration_ms !== undefined && <div><dt className="evidence-label">{t('chat.evidence.duration')}</dt><dd>{(step.duration_ms / 1000).toFixed(1)}s</dd></div>}
      {coding && step.approval_source && <div><dt className="evidence-label">{t('chat.evidence.permission')}</dt><dd>{t(`coding.approvalSource.${step.approval_source}`)}</dd></div>}
      {step.job_id && <div><dt className="evidence-label">{t('coding.runtime.jobId')}</dt><dd className="break-all">{step.job_id} · {step.job_state}</dd></div>}
    </dl> : <p className="evidence-note">{t(research ? 'chat.evidence.phaseBoundary' : 'chat.evidence.progressBoundary')}</p>}
    {step.executed === false && <p className="evidence-note">{t('coding.activityNotExecuted')}</p>}
    {!!step.files?.length && <section><h3 className="evidence-label">{t('chat.evidence.files')}</h3><ul className="space-y-2">{step.files.map(file => <li key={file.path} className="break-all font-mono text-xs">{file.status} · {file.path}</li>)}</ul></section>}
    {!!step.instructions?.length && <section><h3 className="evidence-label">{t('coding.activityInstructions')}</h3>{step.instructions.map(file => <p key={file.path} className="break-all font-mono text-xs">{file.path} · {file.sha256.slice(0, 8)}</p>)}</section>}
    {step.instructions_complete === false && <p className="evidence-note">{t('coding.activityInstructionsIncomplete')}</p>}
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
  if (target.kind === 'workspace') return conversationId ? <WorkspaceChanges key={`${conversationId}:${message.id}`} conversationId={conversationId} onClose={evidence.close} /> : null;
  const type = message.agent_type ?? agents.find(a => a.slug === message.agent_id)?.agent_type;
  const steps = message.stepsHistory?.length ? message.stepsHistory : message.step ? [{step: message.step, tool: message.stepTool, detail: message.stepDetail}] : [];
  const raw = target.kind === 'activity' ? target.stepId ? [...steps].reverse().find(s => s.id === target.stepId) : steps[target.index] : undefined;
  const step = raw?.step === 'coding_activity' ? visibleActivities([raw])[0] : raw;
  const coding = step?.step === 'coding_activity';
  const analysis = step?.step === 'analysis_activity';
  const image = activityImageSource(step?.image_data, step?.artifact_url);
  const tabs = step ? [
    ['overview', t('chat.evidence.overview')],
    ...(coding || analysis ? [['input', t(analysis ? 'chat.evidence.calculation' : 'chat.evidence.input')], ['output', t(analysis ? 'chat.evidence.result' : 'chat.evidence.output')]] : [['event', t('chat.evidence.progressEvent')]]),
    ...(['review','patch'].includes(step.operation || '') ? [['changes', t('chat.evidence.changes')]] : []),
    ...(image || step?.operation === 'browser_screenshot' && isLocalScreenshot(step.output) ? [['media', t('chat.evidence.image')]] : []),
    ...(!coding ? [['sources', t(analysis ? 'chat.evidence.dataFiles' : 'chat.evidence.sources')]] : []),
  ] : [];
  const activeTab = tabs.some(([id]) => id === tab) ? tab : 'overview';
  const title = target.kind === 'sources' ? t('chat.evidence.sources') : target.kind === 'chart' ? t('chat.evidence.chart') : target.kind === 'attachment' ? message.attachments?.[target.index]?.filename ?? t('chat.evidence.files') : step?.detail || step?.path || step?.operation || t('chat.evidence.progress');
  const body = <>
    <header className="shrink-0 border-b border-line bg-card p-4">
      <div className="mb-3 flex items-center justify-between gap-2"><span className="evidence-label mb-0 flex items-center gap-2">{coding ? <Code2 className="h-4 w-4" /> : type === 'deep_research' ? <Globe className="h-4 w-4" /> : <Info className="h-4 w-4" />}{t('chat.evidence.inspector')}</span><button type="button" className="evidence-icon-button" onClick={evidence.close} aria-label={t('chat.evidence.close')}><X className="h-4 w-4" /></button></div>
      <h2 className="break-words text-base font-semibold leading-6 text-primary">{title}</h2>
      <p className="mt-2 text-xs text-secondary">{agents.find(a => a.slug === message.agent_id)?.name ?? message.agent_id}</p>
      {!!tabs.length && <div role="group" aria-label={t('chat.evidence.sections')} className="mt-4 flex gap-4 overflow-x-auto">{tabs.map(([id, name]) => <button type="button" key={id} aria-pressed={activeTab === id} onClick={() => setTab(id)} className={`shrink-0 border-b-2 pb-2 text-xs ${activeTab === id ? 'border-brand font-medium text-brand' : 'border-transparent text-secondary'}`}>{name}</button>)}</div>}
    </header>
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-4">
      {target.kind === 'activity' && (step ? <StepEvidence step={step} message={{ ...message, agent_type: type }} tab={activeTab} conversationId={conversationId ?? undefined} /> : <p className="evidence-note">{t('chat.evidence.noRecordedInput')}</p>)}
      {target.kind === 'sources' && <SourceEvidence sources={message.sources ?? []} rank={target.rank} />}
      {target.kind === 'chart' && <ChartEvidence chart={message.chart_data?.[target.chartId]} id={target.chartId} />}
      {target.kind === 'attachment' && <><p className="evidence-note">{message.attachments?.[target.index]?.extractionStatus || t('chat.evidence.extractionUnknown')}</p>{message.attachments?.[target.index]?.extractedText ? <EvidenceBlock title={t('chat.evidence.extractedContent')} text={message.attachments[target.index].extractedText!} /> : <p className="evidence-note">{t('chat.evidence.noExtractedContent')}</p>}</>}
    </div>
    <footer className="flex shrink-0 items-center gap-2 border-t border-line p-3 text-[11px] text-secondary"><FileText className="h-3.5 w-3.5" />{t('chat.evidence.recordedEvidence')}</footer>
  </>;
  return target.kind === 'activity' && target.expanded ? <Modal open onClose={evidence.close} ariaLabel={t('chat.evidence.inspector')} size="wide" className="flex max-h-[92dvh] flex-col">{body}</Modal> : wide ? <aside aria-label={t('chat.evidence.inspector')} className="flex h-full w-[380px] min-w-0 shrink-0 flex-col border-l border-line bg-app-surface 2xl:w-[420px]">{body}</aside> : <Modal open onClose={evidence.close} ariaLabel={t('chat.evidence.inspector')} overlayClassName="items-stretch justify-end p-0 sm:p-0" className="flex h-full max-w-lg flex-col rounded-none">{body}</Modal>;
}
