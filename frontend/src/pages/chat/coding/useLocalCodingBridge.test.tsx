import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getFreshToken } from '@/lib/api-client';
import { useLocalCodingBridge } from './useLocalCodingBridge';
import { codingApi } from './api';
import type { CommandApproval } from './desktopBridge';
vi.mock('@/stores/auth', () => ({useAuth: (select: (state: {user: {id: string}}) => unknown) => select({user: {id: 'owner'}})}));
vi.mock('@/lib/api-client', () => ({getToken: () => 'token', getFreshToken: vi.fn()}));
vi.mock('./api', () => ({codingApi: {pendingLocal: vi.fn()}}));
afterEach(() => { delete window.electronAPI; vi.useRealTimers(); });
beforeEach(() => { vi.clearAllMocks(); vi.mocked(getFreshToken).mockResolvedValue('token'); });

describe('desktop approvals in a running chat', () => {
  it('renews credentials before native dispatch and never replays a failed process call', async () => {
    vi.useFakeTimers();
    vi.mocked(getFreshToken).mockResolvedValue('renewed-token');
    const bridge = {info: vi.fn().mockResolvedValue({device_id: 'device', approvals: []}),
      connect: vi.fn(), cancel: vi.fn().mockResolvedValue(undefined),
      process: vi.fn().mockRejectedValue(new Error('Desktop connection request failed (HTTP 401).'))};
    window.electronAPI = {isElectron: true, localCoding: bridge, openExternal: vi.fn(), focusMain: vi.fn(), onNavigate: vi.fn(), onScreenshotCaptured: vi.fn()};
    vi.mocked(codingApi.pendingLocal).mockResolvedValueOnce([{id: 'operation'}]).mockResolvedValue([]);
    const {result, unmount} = renderHook(() => useLocalCodingBridge());
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(result.current.error).toContain('HTTP 401');
    expect(getFreshToken).toHaveBeenCalledWith(420);
    expect(bridge.info).toHaveBeenCalledWith({token: 'renewed-token'});
    expect(bridge.process).toHaveBeenCalledExactlyOnceWith({token: 'renewed-token', operation_id: 'operation'});
    await act(async () => { await vi.advanceTimersByTimeAsync(3000); });
    expect(result.current.error).toContain('HTTP 401');
    expect(bridge.process).toHaveBeenCalledOnce();
    expect(bridge.info).toHaveBeenCalledOnce();
    unmount();
  });
  it('checks the authenticated session once and then polls pending work without re-authenticating', async () => {
    vi.useFakeTimers();
    const bridge = {info: vi.fn().mockResolvedValue({device_id: 'device', approvals: []}),
      connect: vi.fn(), cancel: vi.fn().mockResolvedValue(undefined), process: vi.fn()};
    window.electronAPI = {isElectron: true, localCoding: bridge, openExternal: vi.fn(), focusMain: vi.fn(), onNavigate: vi.fn(), onScreenshotCaptured: vi.fn()};
    vi.mocked(codingApi.pendingLocal).mockResolvedValue([]);
    const {unmount} = renderHook(() => useLocalCodingBridge());
    await act(async () => { await vi.advanceTimersByTimeAsync(0); });
    expect(bridge.info).toHaveBeenCalledOnce();
    expect(codingApi.pendingLocal).toHaveBeenCalledOnce();
    await act(async () => { await vi.advanceTimersByTimeAsync(6000); });
    expect(bridge.info).toHaveBeenCalledOnce();
    expect(codingApi.pendingLocal).toHaveBeenCalledTimes(3);
    await act(async () => { await vi.advanceTimersByTimeAsync(54_000); });
    expect(bridge.info).toHaveBeenCalledTimes(2);
    unmount();
  });
  it('does not claim or execute work when session refresh is unavailable', async () => {
    vi.mocked(getFreshToken).mockResolvedValue(null);
    const bridge = {info: vi.fn(), connect: vi.fn(), cancel: vi.fn().mockResolvedValue(undefined), process: vi.fn()};
    window.electronAPI = {isElectron: true, localCoding: bridge, openExternal: vi.fn(), focusMain: vi.fn(), onNavigate: vi.fn(), onScreenshotCaptured: vi.fn()};
    const {result, unmount} = renderHook(() => useLocalCodingBridge());
    await waitFor(() => expect(result.current.error).toBe('coding.localSessionUnavailable'));
    expect(bridge.info).not.toHaveBeenCalled();
    expect(bridge.process).not.toHaveBeenCalled();
    unmount();
  });
  it('does not silently treat a cancelled native operation as successful', async () => {
    const bridge = {info: vi.fn().mockResolvedValue({device_id: 'device', approvals: []}), connect: vi.fn(),
      cancel: vi.fn().mockResolvedValue(undefined), process: vi.fn().mockResolvedValue({cancelled: true})};
    window.electronAPI = {isElectron: true, localCoding: bridge, openExternal: vi.fn(), focusMain: vi.fn(), onNavigate: vi.fn(), onScreenshotCaptured: vi.fn()};
    vi.mocked(codingApi.pendingLocal).mockResolvedValue([{id: 'operation'}]);
    const {result, unmount} = renderHook(() => useLocalCodingBridge());
    await waitFor(() => expect(result.current.error).toBe('coding.localOperationInterrupted'));
    expect(bridge.process).toHaveBeenCalledOnce();
    unmount();
  });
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
