import { describe, expect, it } from 'vitest';
import { restoreActivityHistory } from './activityHistory';

describe('recorded activity restoration', () => {
  it('uses the latest transition for each ID while preserving execution order', () => {
    const rows = restoreActivityHistory([
      {activity:{step:'analysis_activity',id:'read',status:'running'}},
      {activity:{step:'analysis_activity',id:'patch',status:'running'}},
      {activity:{step:'analysis_activity',id:'read',status:'completed',output:'actual text'}},
      {step:'thinking',detail:'phase'},
      {activity:{step:'analysis_activity',id:'patch',status:'failed',output:'actual error'}},
    ]);
    expect(rows.map(row => [row.id,row.status])).toEqual([['read','completed'],['patch','failed'],[undefined,undefined]]);
    expect(rows[0].output).toBe('actual text');
  });
});
