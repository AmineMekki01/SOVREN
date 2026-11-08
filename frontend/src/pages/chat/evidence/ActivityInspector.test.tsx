import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { EvidenceProvider, useEvidence } from './EvidenceContext';
import ActivityInspector from './ActivityInspector';
import type { DisplayMessage } from '../components/MessageList';
import { activityImageSource } from './EvidenceImage';
import { codingApi } from '../coding/api';
import { expectAccessible } from '@/test/axe';

vi.mock('react-plotly.js', () => ({ default: () => <div data-testid="evidence-plot" /> }));

function Workbench({ messages, conversationId = 'conversation' }: { messages: DisplayMessage[]; conversationId?: string }) {
  const evidence = useEvidence();
  return <><button onClick={() => evidence?.inspect({ kind: 'activity', messageId: messages[0].id, stepId: messages[0].stepsHistory?.[0]?.id, index: 0 })}>Inspect first</button><button onClick={() => evidence?.inspect({ kind: 'sources', messageId: messages[0].id })}>Sources</button><button onClick={() => evidence?.inspect({ kind: 'chart', messageId: messages[0].id, chartId: 'counts' })}>Chart</button><button onClick={() => evidence?.inspect({ kind: 'attachment', messageId: messages[0].id, index: 0 })}>File</button><ActivityInspector messages={messages} agents={[]} conversationId={conversationId} /></>;
}
function page(messages: DisplayMessage[], conversationId?: string) { return <EvidenceProvider><Workbench messages={messages} conversationId={conversationId} /></EvidenceProvider>; }
const message = (overrides: Partial<DisplayMessage> = {}): DisplayMessage => ({ id: 'message', role: 'assistant', content: 'Answer', agent_id: 'analysis', ...overrides });

describe('live activity inspector', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
  });

  it('keeps the selected action and tab while other actions arrive, and uses its latest result', async () => {
    const user = userEvent.setup();
    const first = { step: 'analysis_activity', id: 'analysis:first', tool: 'execute_code', detail: 'Count source records', status: 'running' as const, tool_input: { code: 'print(len(df))' } };
    const { rerender } = render(page([message({ streaming: true, stepsHistory: [first] })]));
    await user.click(screen.getByRole('button', { name: 'Inspect first' }));
    await user.click(screen.getByRole('button', { name: 'chat.evidence.calculation' }));
    expect(screen.getByLabelText('chat.evidence.python')).toHaveTextContent('print(len(df))');
    rerender(page([message({ streaming: true, stepsHistory: [{ ...first, status: 'completed', output: '480' }, { step: 'analysis_activity', id: 'analysis:second', detail: 'Build a chart', output: 'different output' }] })]));
    expect(screen.getByRole('button', { name: 'chat.evidence.calculation' })).toHaveAttribute('aria-pressed', 'true');
    await user.click(screen.getByRole('button', { name: 'chat.evidence.result' }));
    expect(screen.getByLabelText('chat.evidence.result')).toHaveTextContent('480');
    expect(screen.queryByText('different output')).not.toBeInTheDocument();
    expect(screen.queryByText('chat.evidence.permission')).not.toBeInTheDocument();
  });

  it('presents research as an observed phase without fabricated input, result, time, or approvals', async () => {
    const user = userEvent.setup();
    render(page([message({ agent_type: 'deep_research', stepsHistory: [{ step: 'searching', detail: 'Searching the web…', tool_input: { code: 'must not render' } }] })]));
    await user.click(screen.getByRole('button', { name: 'Inspect first' }));
    expect(screen.getByText('chat.evidence.phaseBoundary')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'chat.evidence.input' })).not.toBeInTheDocument();
    expect(screen.queryByText('chat.evidence.duration')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'chat.evidence.progressEvent' }));
    expect(screen.getByLabelText('chat.evidence.progressEvent')).toHaveTextContent('searching');
    expect(screen.queryByText('must not render')).not.toBeInTheDocument();
  });

  it('keeps denied commands not executed and background jobs distinct from completed checks', async () => {
    const user = userEvent.setup();
    const { rerender } = render(page([message({ stepsHistory: [{ step: 'coding_activity', id: 'command', operation: 'command', status: 'blocked', executed: false, command: 'npm test', output: 'Denied' }] })]));
    await user.click(screen.getByRole('button', { name: 'Inspect first' }));
    expect(screen.getByText('coding.activityNotExecuted')).toBeInTheDocument();
    expect(screen.queryByText('chat.evidence.exitCode')).not.toBeInTheDocument();
    rerender(page([message({ stepsHistory: [{ step: 'coding_activity', id: 'command', operation: 'command_start', status: 'completed', command: 'npm test', job_id: 'job', job_state: 'running' }] })]));
    expect(screen.getByText('coding.activityStatus.started')).toBeInTheDocument();
    expect(screen.queryByText('coding.activityStatus.completed')).not.toBeInTheDocument();
  });

  it('makes source availability explicit and rejects unsafe source destinations', async () => {
    const user = userEvent.setup();
    render(page([message({ sources: [{ rank: 1, title: 'Policy', id: 'policy', url: 'javascript:alert(1)' }] })]));
    await user.click(screen.getByRole('button', { name: 'Sources' }));
    expect(screen.getByText('Policy')).toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
    expect(screen.getByText('chat.evidence.sourceHint')).toBeInTheDocument();
  });

  it('shows actual extracted file content and saved chart data rather than a synthetic preview', async () => {
    const user = userEvent.setup();
    render(page([message({ attachments: [{ filename: 'notes.txt', extractedText: 'Uploaded source text', extractionStatus: 'completed' }], chart_data: { counts: { data: [{ x: ['A'], y: [4], type: 'bar' }] } } })]));
    await user.click(screen.getByRole('button', { name: 'File' }));
    expect(screen.getByLabelText('chat.evidence.extractedContent')).toHaveTextContent('Uploaded source text');
    await user.click(screen.getByRole('button', { name: 'Chart' }));
    expect(screen.getByTestId('evidence-plot')).toBeInTheDocument();
    await user.click(screen.getByText('a11y.viewChartData'));
    expect(await screen.findByRole('table')).toHaveTextContent('4');
  });

  it('uses a modal drawer on small screens and returns focus to the inspection trigger', async () => {
    vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })));
    const user = userEvent.setup();
    render(page([message({ stepsHistory: [{ step: 'thinking', detail: 'HR' }] })]));
    const trigger = screen.getByRole('button', { name: 'Inspect first' });
    await user.click(trigger);
    expect(screen.getByRole('dialog', { name: 'chat.evidence.inspector' })).toHaveAttribute('aria-modal', 'true');
    await expectAccessible(document.body);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it('clears inspection when navigating to another conversation', async () => {
    const user = userEvent.setup();
    const { rerender } = render(page([message({ stepsHistory: [{ step: 'thinking' }] })]));
    await user.click(screen.getByRole('button', { name: 'Inspect first' }));
    expect(screen.getByRole('complementary')).toBeInTheDocument();
    rerender(page([message()], 'another'));
    expect(screen.queryByRole('complementary')).not.toBeInTheDocument();
  });

  it('labels bounded or redacted analysis input and retains truncation on returned output', async () => {
    const user = userEvent.setup();
    render(page([message({ stepsHistory: [{ step: 'analysis_activity', id: 'analysis:a', detail: 'Analyze data', status: 'completed', tool_input: { code: 'print("[redacted]")' }, input_truncated: true, truncated: true, redacted: true, output: 'bounded result' }] })]));
    await user.click(screen.getByRole('button', { name: 'Inspect first' }));
    await user.click(screen.getByRole('button', { name: 'chat.evidence.calculation' }));
    expect(screen.getByText('chat.evidence.inputTruncated')).toBeInTheDocument();
    expect(screen.getByText('chat.evidence.redacted')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'chat.evidence.result' }));
    expect(screen.getByText('coding.truncated')).toBeInTheDocument();
  });

  it('inspects the finished transition in a restored start/finish pair and labels local-only screenshots', async () => {
    const user = userEvent.setup();
    render(page([message({ stepsHistory: [
      {step:'coding_activity',id:'image',operation:'browser_screenshot',status:'running'},
      {step:'coding_activity',id:'image',operation:'browser_screenshot',status:'completed',output:'{"screenshot_local_only":true,"artifact_shared":false}'},
    ] })]));
    await user.click(screen.getByRole('button',{name:'Inspect first'}));
    expect(screen.getByText('coding.activityStatus.completed')).toBeInTheDocument();
    expect(screen.queryByText('coding.activityStatus.interrupted')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button',{name:'chat.evidence.image'}));
    expect(screen.getByText('chat.evidence.localImage')).toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });

  it('loads recorded viewport arguments and paged output without rerunning the action', async () => {
    const user = userEvent.setup();
    const value = {call_id:'viewport',operation:'browser_viewport',input:{width:320,height:740},input_truncated:false,output:'first recorded page',total_chars:40,next_offset:19,output_limited:false,redacted:false,edit_diff:null};
    const read = vi.spyOn(codingApi,'actionEvidence').mockResolvedValueOnce(value).mockResolvedValueOnce({...value,output:' second recorded page',next_offset:null});
    render(page([message({id:'ac042868-603e-4622-a7f1-1f4ed072467b',stepsHistory:[{step:'coding_activity',id:'viewport',operation:'browser_viewport',status:'completed'}]})]));
    await user.click(screen.getByRole('button',{name:'Inspect first'}));
    await user.click(screen.getByRole('button',{name:'chat.evidence.input'}));
    expect(await screen.findByLabelText('chat.evidence.input')).toHaveTextContent('320');
    expect(screen.getByLabelText('chat.evidence.input')).toHaveTextContent('740');
    await user.click(screen.getByRole('button',{name:'chat.evidence.output'}));
    await user.click(screen.getByRole('button',{name:'chat.evidence.loadMore'}));
    expect(await screen.findByLabelText('coding.activityOutput')).toHaveTextContent('first recorded page second recorded page');
    expect(read).toHaveBeenCalledTimes(2);
    expect(read.mock.calls[1][3]).toBe(19);
  });

  it('accepts consented runtime images but rejects executable or credential-bearing URLs', () => {
    expect(activityImageSource(undefined, 'javascript:alert(1)')).toBeUndefined();
    expect(activityImageSource(undefined, 'https://user:password@example.com/a.jpg')).toBeUndefined();
    expect(activityImageSource('data:image/svg+xml,<svg/>')).toBeUndefined();
    expect(activityImageSource('data:image/jpeg;base64,abc')).toBe('data:image/jpeg;base64,abc');
  });
});
