/** Fixed metadata paths only: never execute project scripts or read registry credentials. */
import * as fs from 'node:fs/promises';
import { createHash } from 'node:crypto';

const contents = new Set(['package.json', 'pyproject.toml', '.nvmrc', '.node-version', '.python-version']);
const markers = ['package-lock.json', 'npm-shrinkwrap.json', 'pnpm-lock.yaml', 'yarn.lock', 'bun.lock', 'bun.lockb',
  'uv.lock', 'poetry.lock', 'Pipfile.lock', 'requirements.txt', 'pytest.ini', 'tox.ini', 'pnpm-workspace.yaml'];

export async function toolingFiles(cwd: string, resolve: (name: string) => Promise<string>, read: (name: string) => Promise<Buffer>, visible: Set<string>) {
  const parts = cwd === '.' ? [] : cwd.split('/');
  if (parts.length > 16) throw new Error('Inspect tooling from a project directory within 16 levels of the repository root.');
  const files: {path: string; content?: string; sha256?: string}[] = [];
  const issues: {path: string; code: string}[] = [];
  let bytes = 0;
  for (let depth = parts.length; depth >= 0; depth--) {
    for (const name of [...contents, ...markers]) {
      const relative = [...parts.slice(0, depth), name].join('/');
      try {
        const target = await resolve(relative);
        const stat = await fs.stat(target);
        if (!stat.isFile()) { issues.push({path: relative, code: 'not_a_file'}); continue; }
        if (!visible.has(relative)) { issues.push({path: relative, code: 'file_ignored'}); continue; }
        if (!contents.has(name)) { files.push({path: relative}); continue; }
        if (stat.size > 64_000 || bytes + stat.size > 128_000) { issues.push({path: relative, code: 'metadata_limit'}); continue; }
        const raw = await read(relative);
        if (raw.length > 64_000 || bytes + raw.length > 128_000) { issues.push({path: relative, code: 'metadata_limit'}); continue; }
        bytes += raw.length;
        files.push({path: relative, content: new TextDecoder('utf-8', {fatal: true}).decode(raw), sha256: createHash('sha256').update(raw).digest('hex')});
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') issues.push({path: relative, code: 'metadata_unavailable'});
      }
    }
  }
  return {cwd, files, issues, truncated: issues.some(issue => issue.code === 'metadata_limit')};
}
