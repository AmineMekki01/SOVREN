import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { expectAccessible } from '@/test/axe';
import CodingActivity from './CodingActivity';

describe('inline coding work', () => {
  it('keeps managed jobs distinct from successful checks and shows consented image evidence', () => {
    render(<CodingActivity streaming={false} steps={[
      {step:'coding_activity',id:'started',operation:'command_start',status:'completed',job_id:'owned',job_state:'running',command:'npm test',output:'Testing…'},
      {step:'coding_activity',id:'image',operation:'browser_screenshot',status:'completed',url:'http://localhost:8081',image_data:'data:image/jpeg;base64,/9j/4A=='},
    ]}/>);
    expect(screen.getByText('coding.activityStatus.started')).toBeInTheDocument();
    expect(screen.getByText('Testing…')).toBeInTheDocument();
    expect(screen.getByRole('img',{name:'coding.runtime.screenshotAlt'})).toHaveAttribute('src','data:image/jpeg;base64,/9j/4A==');
    expect(screen.getByText('http://localhost:8081')).toBeInTheDocument();
  });
  it('shows the scope of an external blocker and the actual prerequisite task', () => {
    render(<CodingActivity streaming={false} steps={[{
      step: 'coding_plan', id: 'coding-plan', tasks: [
        { id: 'storage', title: 'Working storage', requirement: 'notes', acceptance: 'Persist notes.', kind: 'change', verification: 'command', status: 'completed', paths: ['storage.py'], evidence_call_ids: ['edit'], verification_call_ids: ['check'], note: '' },
        { id: 'visual', title: 'Device walkthrough', requirement: 'notes', acceptance: 'Confirm the layout on a device.', kind: 'inspect', verification: 'manual', status: 'blocked', paths: [], evidence_call_ids: [], verification_call_ids: [], note: 'The user tests the device.', depends_on: ['storage'], blocker: 'manual_verification' },
      ],
    }]} />);
    expect(screen.getByText('coding.plan.blockerType.manual_verification')).toBeInTheDocument();
    expect(screen.getByText('coding.plan.dependsOn')).toBeInTheDocument();
    expect(screen.getAllByText('Working storage')).toHaveLength(2);
    expect(screen.getByText('coding.plan.status.blocked')).toBeInTheDocument();
  });
  it('renders a saved plan without actions, exposes criteria by keyboard, and keeps unresolved work visible', async () => {
    const user = userEvent.setup();
    const { container } = render(<CodingActivity streaming={false} steps={[{
      step: 'coding_plan', id: 'coding-plan', tasks: [
        { id: 'storage', title: 'Persist notes', requirement: 'persistent storage', acceptance: 'Saved notes survive restart.', kind: 'change', verification: 'command', status: 'completed', paths: ['storage.py'], evidence_call_ids: ['edit-1'], verification_call_ids: ['check-1'], note: '' },
        { id: 'search', title: 'Search notes', requirement: 'working search', acceptance: 'Find matching saved notes.', kind: 'change', verification: 'command', status: 'in_progress', paths: ['search.py'], evidence_call_ids: [], verification_call_ids: [], note: 'Search still needs a behavioral check.' },
        { id: 'tags', title: 'Tag notes', requirement: 'tagging', acceptance: 'Filter by tag.', kind: 'change', verification: 'manual', status: 'needs_verification', paths: [], evidence_call_ids: [], verification_call_ids: [], note: '' },
      ],
    }]} />);
    expect(screen.getByRole('region', { name: 'coding.plan.title' })).toBeInTheDocument();
    expect(screen.getByText('coding.plan.status.completed')).toBeInTheDocument();
    expect(screen.getByText('coding.plan.status.paused')).toBeInTheDocument();
    expect(screen.getByText('coding.plan.status.needs_verification')).toBeInTheDocument();
    const summary = screen.getByText('Persist notes').closest('summary')!;
    summary.focus();
    await user.keyboard('{Enter}');
    expect(summary).toHaveFocus();
    expect(screen.getByText('Saved notes survive restart.')).toBeInTheDocument();
    expect(screen.getByText('edit-1, check-1')).toBeInTheDocument();
    expect(screen.getByText('Search still needs a behavioral check.')).toBeInTheDocument();
    await expectAccessible(container);
  });
  it('distinguishes empty discovery and absent instructions from missing output', () => {
    render(<CodingActivity streaming={false} steps={[
      {step: 'coding_activity', id: 'files', operation: 'list', status: 'completed', output: ''},
      {step: 'coding_activity', id: 'rules', operation: 'instructions', status: 'completed',
        output: '', instructions: [], instructions_complete: true},
    ]} />);
    expect(screen.getByText('coding.activityEmptyList')).toBeInTheDocument();
    expect(screen.getByText('coding.activityNoInstructions')).toBeInTheDocument();
    expect(screen.queryByText('coding.noOutput')).not.toBeInTheDocument();
  });
  it('shows public progress and actual failed checks, with keyboard-accessible output', async () => {
    const user = userEvent.setup();
    const { container } = render(<CodingActivity streaming={false} steps={[
      { step: 'thinking', detail: 'Coding Agent' },
      { step: 'coding_progress', id: 'note', detail: 'The parser fix is in place. Checking edge cases now.' },
      { step: 'coding_activity', id: 'command', operation: 'command', cwd: 'backend', detail: 'Test the parser', command: 'pytest tests/parser.py', status: 'failed', exit_code: 1, output: '1 failed', duration_ms: 1200 },
    ]} />);
    expect(screen.getByText('The parser fix is in place. Checking edge cases now.')).toBeInTheDocument();
    expect(screen.getByText('coding.activityStatus.failed')).toBeInTheDocument();
    expect(screen.getByLabelText('coding.activityOutput')).toHaveTextContent('1 failed');
    expect(screen.getByText('backend')).toBeInTheDocument();
    expect(screen.queryByText('Coding Agent')).not.toBeInTheDocument();
    const summary = container.querySelector('summary')!;
    summary.focus();
    await user.keyboard('{Enter}');
    expect(summary).toHaveFocus();
    await expectAccessible(container);
  });
  it('marks an unfinished operation interrupted after stop instead of claiming success', () => {
    render(<CodingActivity streaming={false} stopped steps={[
      { step: 'coding_activity', id: 'pending', operation: 'write', path: 'main.py', status: 'running' },
    ]} />);
    expect(screen.getByText('coding.activityStatus.interrupted')).toBeInTheDocument();
    expect(screen.queryByText('coding.activityStatus.completed')).not.toBeInTheDocument();
  });
  it.each(['create', 'patch', 'tooling'])('shows an explicit %s action without exposing its file body', operation => {
    render(<CodingActivity streaming={false} steps={[
      { step: 'coding_activity', id: 'new-file', operation, path: 'src/validator.spec.ts', status: 'completed' },
    ]} />);
    expect(screen.getByText(`coding.operation.${operation} · src/validator.spec.ts`)).toBeInTheDocument();
    expect(screen.getByText('coding.activityStatus.completed')).toBeInTheDocument();
  });
  it('keeps the original failure visible and identifies a blocked retry as not executed', async () => {
    const { container } = render(<CodingActivity streaming={false} steps={[
      { step: 'coding_activity', id: 'failed', operation: 'command', command: 'npm test', status: 'failed', exit_code: 1, output: 'Original test failure' },
      { step: 'coding_activity', id: 'blocked', operation: 'command', command: 'npm test', status: 'blocked', executed: false, output: 'Inspect the original failure before retrying.' },
    ]} />);
    expect(screen.getByText('Original test failure')).toBeInTheDocument();
    expect(screen.getByText('Inspect the original failure before retrying.')).toBeInTheDocument();
    expect(screen.getByText('coding.activityStatus.failed')).toBeInTheDocument();
    expect(screen.getByText('coding.activityStatus.blocked')).toBeInTheDocument();
    expect(screen.getByText('coding.activityNotExecuted')).toBeInTheDocument();
    expect(screen.queryByText('coding.activityStatus.completed')).not.toBeInTheDocument();
    await expectAccessible(container);
  });
  it('shows instruction source paths and a discovery filter in keyboard-accessible details', async () => {
    const { container } = render(<CodingActivity streaming={false} steps={[
      { step: 'coding_activity', id: 'scoped', operation: 'list', path: 'frontend', glob: '**/*.ts', status: 'completed',
        instructions: [{ path: 'AGENTS.md', sha256: '0123456789abcdef' }, { path: 'frontend/AGENTS.md', sha256: 'abcdef0123456789' }], instructions_complete: true },
      { step: 'coding_activity', id: 'unreadable', operation: 'create', status: 'blocked', executed: false, instructions_complete: false },
    ]} />);
    expect(screen.getByText('frontend/AGENTS.md')).toBeInTheDocument();
    expect(screen.getByText('**/*.ts')).toBeInTheDocument();
    expect(screen.getByText('coding.activityInstructionsIncomplete')).toBeInTheDocument();
    await expectAccessible(container);
  });
});
