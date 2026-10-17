import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { expectAccessible } from '@/test/axe';
import CommandApprovalCard from './CommandApprovalCard';
import type { CommandApproval } from './desktopBridge';

const request: CommandApproval = {id: 'approval', user_id: 'owner', workspace_id: 'workspace', conversation_id: 'chat', operation_id: 'operation', directory: '/my/repository', command: 'npm run build', task: 'Build the frontend', reason: 'Verify the updated message component compiles', rule_kind: 'prefix', rule_label: 'npm run build', expires_at: Date.now() + 180000};

describe('command approval in the chat', () => {
  it('shows the exact command, folder, effect and purpose before an explicit decision', async () => {
    const user = userEvent.setup();
    const decide = vi.fn();
    const {container} = render(<CommandApprovalCard request={request} deciding={false} onDecision={decide} />);
    expect(decide).not.toHaveBeenCalled();
    expect(screen.getByLabelText('coding.approvalExactCommand')).toHaveTextContent('npm run build');
    expect(screen.getByText(request.reason)).toBeInTheDocument();
    expect(screen.getByText(request.task)).toBeInTheDocument();
    expect(screen.getByText('/my/repository')).toBeInTheDocument();
    await user.click(screen.getByRole('button', {name: 'coding.allowOnce'}));
    expect(decide).toHaveBeenCalledWith(request, 'once');
    await user.click(screen.getByRole('button', {name: 'coding.allowType'}));
    expect(decide).toHaveBeenCalledWith(request, 'always');
    await user.click(screen.getByRole('button', {name: 'coding.deny'}));
    expect(decide).toHaveBeenCalledWith(request, 'deny');
    await expectAccessible(container);
  });
  it('keeps long scripts scrollable and labels the saved permission as exact-only', async () => {
    const decide = vi.fn();
    const script = "python3 - <<'PY'\n" + 'print("test")\n'.repeat(300) + 'PY';
    render(<CommandApprovalCard request={{...request, command: script, rule_kind: 'exact'}} deciding onDecision={decide} />);
    const command = screen.getByLabelText('coding.approvalExactCommand');
    expect(command.textContent).toBe(script);
    expect(command).toHaveAttribute('tabindex', '0');
    expect(command).toHaveClass('max-h-72', 'overflow-auto');
    expect(screen.getByRole('button', {name: 'coding.allowExact'})).toBeDisabled();
    expect(screen.getByText('coding.approvalRuleExact')).toBeInTheDocument();
  });
});
