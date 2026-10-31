import type { StepPayload } from '../hooks/useChatStream';

/** Historical coding logs can contain every state transition for one call. */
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

/** Recover only the retained prefix of a JSON string; no missing text is invented. */
export function retainedJsonText(output: string, field: 'content' | 'diff'): string | undefined {
  const marker = new RegExp(`(?:^|[,{])\\s*"${field}"\\s*:\\s*"`).exec(output);
  if (!marker) return undefined;
  const start = marker.index + marker[0].length;
  let end = start;
  while (end < output.length) {
    if (output.charCodeAt(end) < 32) break;
    if (output[end] === '"') {
      try { return JSON.parse(`"${output.slice(start, end)}"`) as string; } catch { return undefined; }
    }
    if (output[end] === '\\') {
      if (end + 1 >= output.length) break;
      if (output[end + 1] === 'u') {
        if (!/^[0-9a-fA-F]{4}$/.test(output.slice(end + 2, end + 6))) break;
        end += 6;
      } else end += 2;
    } else end++;
  }
  try { return JSON.parse(`"${output.slice(start, end)}"`) as string; } catch { return undefined; }
}
