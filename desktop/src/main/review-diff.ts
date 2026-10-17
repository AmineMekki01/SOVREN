/** Bounded contextual Git diffs from private snapshots, never the user's index. */
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { spawn } from 'node:child_process';

const quotePath = (name: string) => /^[\x21-\x7e]+$/.test(name) && !/["\\]/.test(name) ? name : JSON.stringify(name);

export async function contextualDiff(parent: string, name: string, before: Buffer | null, after: Buffer | null,
  oldMode: string, newMode: string, limit: number): Promise<{diff: string; truncated: boolean}> {
  const temporary = await fs.mkdtemp(path.join(parent, '.review-'));
  try {
    if (before !== null) await fs.writeFile(path.join(temporary, 'old'), before, {mode: oldMode === '100755' ? 0o700 : 0o600});
    if (after !== null) await fs.writeFile(path.join(temporary, 'new'), after, {mode: newMode === '100755' ? 0o700 : 0o600});
    const result = await new Promise<{output: string; truncated: boolean}>((resolve, reject) => {
      const child = spawn('git', ['--no-pager', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null',
        '-c', 'color.ui=false', 'diff', '--no-index', '--no-ext-diff', '--no-textconv', '--text', '--unified=3', '--src-prefix=a/', '--dst-prefix=b/',
        '--', before === null ? '/dev/null' : 'old', after === null ? '/dev/null' : 'new'],
      {cwd: temporary, stdio: ['ignore', 'pipe', 'ignore'], env: {...process.env, GIT_TERMINAL_PROMPT: '0'}});
      let output = Buffer.alloc(0), truncated = false, timedOut = false;
      const timer = setTimeout(() => { timedOut = true; child.kill('SIGKILL'); }, 10_000);
      child.stdout.on('data', (data: Buffer) => {
        const room = Math.max(0, limit + 1 - output.length);
        output = Buffer.concat([output, data.subarray(0, room)]);
        if (data.length > room || output.length > limit) { truncated = true; child.kill('SIGKILL'); }
      });
      child.once('error', error => { clearTimeout(timer); reject(error); });
      child.once('close', code => {
        clearTimeout(timer);
        if (timedOut || (!truncated && code !== 0 && code !== 1)) {
          reject(new Error('Could not generate the local review diff. Retry review before completing.'));
        } else resolve({output: output.subarray(0, limit).toString('utf8'), truncated});
      });
    });
    const a = quotePath('a/' + name), b = quotePath('b/' + name);
    const diff = result.output
      .replace(/^diff --git [^\n]*\n/m, () => `diff --git ${a} ${b}\n`)
      .replace(/^--- [^\n]*\n/m, () => `--- ${before === null ? '/dev/null' : a}\n`)
      .replace(/^\+\+\+ [^\n]*\n/m, () => `+++ ${after === null ? '/dev/null' : b}\n`);
    return {diff: diff.slice(0, limit), truncated: result.truncated || diff.length > limit};
  } finally {
    await fs.rm(temporary, {recursive: true, force: true});
  }
}
