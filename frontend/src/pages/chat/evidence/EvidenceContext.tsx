import { createContext, useContext, useRef, useState, type ReactNode } from 'react';

export type EvidenceTarget = { messageId: string } & (
  | { kind: 'activity'; index: number; stepId?: string; section?: 'changes' | 'media' | 'output'; expanded?: boolean }
  | { kind: 'workspace' }
  | { kind: 'sources'; rank?: number }
  | { kind: 'chart'; chartId: string }
  | { kind: 'attachment'; index: number }
);
interface EvidenceContextValue {
  target: EvidenceTarget | null;
  inspect: (target: EvidenceTarget) => void;
  close: () => void;
}
const EvidenceContext = createContext<EvidenceContextValue | null>(null);

export function EvidenceProvider({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<EvidenceTarget | null>(null);
  const trigger = useRef<HTMLElement | null>(null);
  return <EvidenceContext.Provider value={{ target, inspect: next => {
    trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setTarget(next);
  }, close: () => {
    setTarget(null);
    if (trigger.current?.isConnected) trigger.current.focus();
  } }}>{children}</EvidenceContext.Provider>;
}

/** Optional so message and activity components still work as standalone views. */
export function useEvidence() { return useContext(EvidenceContext); }
