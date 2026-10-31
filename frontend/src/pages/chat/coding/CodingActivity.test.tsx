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
  it('does not dump truncated browser JSON into the transcript', () => {
    render(<CodingActivity streaming={false} steps={[
      {step:'coding_activity',id:'snap',operation:'browser_snapshot',status:'completed',output:'{"title":"Morrow","snapshot":"' + 'x'.repeat(9000)},
    ]}/>);
    expect(screen.queryByLabelText('coding.activityOutput')).not.toBeInTheDocument();
  });
  it('renders shared artifacts through their temporary URL without embedding base64', () => {
    render(<CodingActivity streaming={false} steps={[
      {step:'coding_activity',id:'shared',operation:'browser_screenshot',status:'completed',artifact_url:'https://bucket.example/artifact.jpg'},
    ]}/>);
    expect(screen.getByRole('img',{name:'coding.runtime.screenshotAlt'})).toHaveAttribute('src','https://bucket.example/artifact.jpg');
  });
  it('hides legacy plan rows, deduplicates actions and repairs truncated successful previews', () => {
    const { container } = render(<CodingActivity streaming={false} steps={[
      { step: 'coding_activity', id: 'plan', operation: 'update_plan', status: 'completed' },
      { step: 'coding_activity', id: 'review', operation: 'review', status: 'running' },
      { step: 'coding_activity', id: 'review', operation: 'review', status: 'failed', truncated: true,
        output: '{"revision":"abc","files":[{"path":"App.js","status":"modified"}],"diff":"+x' },
      { step: 'coding_activity', id: 'read', operation: 'read', status: 'failed',
        output: '{"content":"108: function Header() {' },
    ]} />);
    expect(container.querySelectorAll('summary')).toHaveLength(2);
    expect(screen.queryByText(/update_plan/)).not.toBeInTheDocument();
    expect(screen.queryByText('coding.activityStatus.failed')).not.toBeInTheDocument();
    expect(screen.getAllByText('coding.activityStatus.completed')).toHaveLength(2);
    expect(screen.getByText('coding.operation.review')).toBeInTheDocument();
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
  it('shows actual failed checks with keyboard-accessible output', async () => {
    const user = userEvent.setup();
    const { container } = render(<CodingActivity streaming={false} steps={[
      { step: 'thinking', detail: 'Coding Agent' },
      { step: 'coding_activity', id: 'command', operation: 'command', cwd: 'backend', detail: 'Test the parser', command: 'pytest tests/parser.py', status: 'failed', exit_code: 1, output: '1 failed', duration_ms: 1200 },
    ]} />);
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
