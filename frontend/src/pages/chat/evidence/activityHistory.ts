import type { StepPayload } from '../hooks/useChatStream';

/** Persisted logs can contain every state transition for one call. */
export function restoreActivityHistory(rows: ({ activity?: StepPayload } | StepPayload)[] | null | undefined): StepPayload[] {
  const steps: StepPayload[] = [];
  const positions = new Map<string, number>();
  for (const row of rows ?? []) {
    const step = 'activity' in row && row.activity ? row.activity : 'step' in row ? row : undefined;
    if (!step) continue;
    const position = step.id ? positions.get(step.id) : undefined;
    if (position !== undefined) steps[position] = step;
    else {
      if (step.id) positions.set(step.id, steps.length);
      steps.push(step);
    }
  }
  return steps;
}
