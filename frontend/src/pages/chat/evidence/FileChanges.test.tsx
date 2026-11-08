import { describe, expect, it } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import FileChanges, { patchFiles } from './FileChanges';
import { comparisonRows, diffRows } from './DiffView';

const first = 'diff --git a/App.tsx b/App.tsx\n--- a/App.tsx\n+++ b/App.tsx\n@@ -2,2 +2,2 @@\n-old\n+new\n context\n';
const second = 'diff --git a/test.ts b/test.ts\n--- a/test.ts\n+++ b/test.ts\n@@ -0,0 +1 @@\n+actual test\n';
describe('file review', () => {
  it('selects the actual file patch and pairs side-by-side changes with recorded hunk numbers', async () => {
    expect(patchFiles(first + second).map(file => file.path)).toEqual(['App.tsx','test.ts']);
    expect(diffRows(first).find(row => row.text === '-old')?.before).toBe(2);
    expect(diffRows(first).find(row => row.text === '+new')?.after).toBe(2);
    const user = userEvent.setup();
    render(<FileChanges diff={first + second} />);
    expect(screen.getByLabelText('coding.diff')).toHaveTextContent('old');
    expect(screen.getByLabelText('coding.diff')).not.toHaveTextContent('actual test');
    await user.click(within(screen.getByRole('navigation')).getByRole('button',{name:'test.ts'}));
    expect(screen.getByLabelText('coding.diff')).toHaveTextContent('actual test');
    expect(screen.getByLabelText('coding.diff')).not.toHaveTextContent('old');
    await user.click(screen.getByRole('button',{name:'chat.evidence.split'}));
    expect(screen.getByText('chat.evidence.before')).toBeInTheDocument();
    expect(screen.queryByRole('button',{name:/final file/i})).not.toBeInTheDocument();
    expect(screen.getByLabelText('chat.evidence.after')).toHaveClass('overflow-auto');
    expect(screen.getByText('+actual test')).toHaveClass('whitespace-pre');
  });
  it('aligns replacements and preserves indentation and unequal change blocks', () => {
    const pairs = comparisonRows(diffRows('@@ -5,3 +5,2 @@\n-old one\n-old two\n+  new line\n context'));
    expect(pairs[1].before?.text).toBe('-old one');
    expect(pairs[1].after?.text).toBe('+  new line');
    expect(pairs[2].before?.text).toBe('-old two');
    expect(pairs[2].after).toBeUndefined();
    expect(pairs[3].before?.before).toBe(7);
    expect(pairs[3].after?.after).toBe(6);
  });
  it('labels binary files and partial downloads without fabricating file contents', () => {
    render(<FileChanges diff="" files={[{path:'logo.png',binary:true}]} truncated />);
    expect(screen.getByText('chat.evidence.binaryFile')).toBeInTheDocument();
    expect(screen.getByRole('button',{name:'chat.evidence.downloadPartialPatch'})).toBeDisabled();
  });
});
