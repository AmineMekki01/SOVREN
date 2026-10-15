import { useSyncExternalStore } from "react";

const query = "(prefers-reduced-motion: reduce)";
const snapshot = () => window.matchMedia?.(query).matches ?? false;
const subscribe = (onChange: () => void) => {
  const media = window.matchMedia?.(query);
  media?.addEventListener?.("change", onChange);
  return () => media?.removeEventListener?.("change", onChange);
};

export function useReducedMotion() {
  return useSyncExternalStore(subscribe, snapshot, () => false);
}
