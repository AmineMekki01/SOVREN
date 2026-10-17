import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useLocalCodingBridge } from './useLocalCodingBridge';
import { codingApi } from './api';
import type { CommandApproval } from './desktopBridge';
vi.mock('@/stores/auth', () => ({useAuth: (select: (state: {user: {id: string}}) => unknown) => select({user: {id: 'owner'}})}));
vi.mock('@/lib/api-client', () => ({getToken: () => 'token'}));
vi.mock('./api', () => ({codingApi: {pendingLocal: vi.fn()}}));
afterEach(() => { delete window.electronAPI; });

describe('desktop approvals in a running chat', () => {
  it('receives a waiting approval while process is blocked, and sends only the decision and request ID', async () => {
    let notify: (() => void) | undefined;
    let finishProcess: ((value: {completed: boolean}) => void) | undefined;
    const unsubscribe = vi.fn();
    const decideCommand = vi.fn().mockResolvedValue({accepted: true});
    const request: CommandApproval = {id: 'request', user_id: 'owner', workspace_id: 'workspace', conversation_id: 'chat', operation_id: 'operation', command: 'npm run build', directory: '/repo', task: 'Compile frontend', reason: 'Verify the changes', rule_kind: 'prefix', rule_label: 'npm run build', expires_at: Date.now() + 180000};
    let approvals: CommandApproval[] = [];
    const bridge = {info: vi.fn(async () => ({device_id: 'device', approvals})), connect: vi.fn(), cancel: vi.fn().mockResolvedValue(undefined), decideCommand,
      onApprovalsChanged: (callback: () => void) => { notify = callback; return unsubscribe; },
      process: vi.fn(() => new Promise<{completed: boolean}>(resolve => {finishProcess = resolve;})),
    };
    window.electronAPI = {isElectron: true, localCoding: bridge, openExternal: vi.fn().mockResolvedValue(undefined), focusMain: vi.fn().mockResolvedValue(undefined), onNavigate: vi.fn(), onScreenshotCaptured: vi.fn()};
    vi.mocked(codingApi.pendingLocal).mockResolvedValue([{id: 'operation'}]);
    const {result, unmount} = renderHook(() => useLocalCodingBridge());
    await waitFor(() => expect(bridge.process).toHaveBeenCalled());
    approvals = [request, {...request, id: 'another', user_id: 'another-account'}];
    act(() => notify?.());
    await waitFor(() => expect(result.current.approvals).toEqual([request]));
    await act(async () => { await result.current.decide(request, 'always'); });
    expect(decideCommand).toHaveBeenCalledWith({token: 'token', request_id: 'request', decision: 'always'});
    expect(result.current.approvals).toEqual([]);
    await act(async () => finishProcess?.({completed: true}));
    unmount();
    expect(unsubscribe).toHaveBeenCalledOnce();
    expect(bridge.cancel).toHaveBeenCalled();
  });
});
