import { useEffect, useRef, useState } from 'react';
import { codingApi, type CodingActionEvidence } from '../coding/api';

export function useRetainedEvidence(conversation: string | undefined, message: string, call: string | undefined, enabled: boolean) {
  const key = enabled && conversation && call && /^[0-9a-f-]{36}$/i.test(message) ? `${conversation}:${message}:${call}` : '';
  const [state, setState] = useState<{ key: string; value: CodingActionEvidence | null; loading: boolean; error: boolean }>({ key: '', value: null, loading: false, error: false });
  const controller = useRef<AbortController | null>(null);
  useEffect(() => {
    if (!key || !conversation || !call) return;
    const request = new AbortController(); controller.current = request;
    setState({ key, value: null, loading: true, error: false });
    codingApi.actionEvidence(conversation, message, call, 0, request.signal).then(value => {
      if (!request.signal.aborted) setState({ key, value, loading: false, error: false });
    }).catch(() => {
      if (!request.signal.aborted) setState({ key, value: null, loading: false, error: true });
    });
    return () => request.abort();
  }, [key, conversation, message, call]);

  const value = state.key === key ? state.value : null;
  async function loadMore() {
    if (!key || !conversation || !call || !value || value.next_offset === null || state.loading) return;
    const signal = controller.current?.signal;
    setState(previous => ({ ...previous, loading: true, error: false }));
    try {
      const next = await codingApi.actionEvidence(conversation, message, call, value.next_offset, signal);
      if (!signal?.aborted) setState(previous => previous.key === key ? { key, value: { ...next, output: (previous.value?.output ?? '') + (next.output ?? '') }, loading: false, error: false } : previous);
    } catch {
      if (!signal?.aborted) setState(previous => previous.key === key ? { ...previous, loading: false, error: true } : previous);
    }
  }
  return { value, loading: Boolean(key) && (state.key !== key || state.loading), unavailable: state.key === key && state.error, loadMore };
}
