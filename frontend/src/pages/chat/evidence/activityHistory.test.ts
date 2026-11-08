import { describe, expect, it } from 'vitest';
import { restoreActivityHistory, retainedJsonText } from './activityHistory';

describe('recorded activity restoration', () => {
  it('uses the latest transition for each ID while preserving execution order', () => {
    const rows = restoreActivityHistory([
      {activity:{step:'coding_activity',id:'read',status:'running'}},
      {activity:{step:'coding_activity',id:'patch',status:'running'}},
      {activity:{step:'coding_activity',id:'read',status:'completed',output:'actual text'}},
      {step:'thinking',detail:'phase'},
      {activity:{step:'coding_activity',id:'patch',status:'failed',output:'actual error'}},
    ]);
    expect(rows.map(row => [row.id,row.status])).toEqual([['read','completed'],['patch','failed'],[undefined,undefined]]);
    expect(rows[0].output).toBe('actual text');
  });
  it('decodes only a retained JSON text prefix, without inventing its missing tail', () => {
    expect(retainedJsonText('{"content":"line 1\\nline \\"2\\"\\u00e9', 'content')).toBe('line 1\nline "2"é');
    expect(retainedJsonText('{"diff":"+a\\n+b\\u00', 'diff')).toBe('+a\n+b');
    expect(retainedJsonText('{"content":"actual\\ntext\n… [truncated]', 'content')).toBe('actual\ntext');
    expect(retainedJsonText('unstructured output', 'content')).toBeUndefined();
  });
});
