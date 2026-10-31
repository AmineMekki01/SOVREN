/** Discover only loopback servers whose process cwd is inside the workspace. */
import { execFile } from 'node:child_process';
import fs from 'node:fs/promises';
import path from 'node:path';
import { promisify } from 'node:util';

const exec = promisify(execFile);

type Runner = (file: string, args: string[]) => Promise<string>;

async function run(file: string, args: string[]): Promise<string> {
  const { stdout } = await exec(file, args, { timeout: 5_000, maxBuffer: 2_000_000 });
  return stdout;
}

export type Listener = { pid: number; ports: number[] };

export function parseListeners(output: string): Listener[] {
  const rows = new Map<number, Set<number>>();
  for (const line of output.split(/\r?\n/)) {
    if (!line.includes('(LISTEN)')) continue;
    const columns = line.trim().split(/\s+/);
    if (columns.length < 3) continue;
    const pid = Number(columns[1]);
    const address = columns.at(-2) || '';
    const ports = [...address.matchAll(/:(\d+)$/g)].map(match => Number(match[1]));
    if (!Number.isInteger(pid) || pid <= 0) continue;
    for (const port of ports) {
      if (port < 1 || port > 65_535) continue;
      const values = rows.get(pid) || new Set<number>();
      values.add(port);
      rows.set(pid, values);
    }
  }
  return [...rows].map(([pid, ports]) => ({ pid, ports: [...ports] })).sort((a, b) => a.pid - b.pid);
}

async function processCwd(pid: number, runner: Runner): Promise<string> {
  const output = await runner('lsof', ['-a', '-p', String(pid), '-d', 'cwd', '-Fn']);
  const line = output.split(/\r?\n/).find(value => value.startsWith('n'));
  return line ? line.slice(1) : '';
}

export async function workspaceOrigins(root: string, runner: Runner = run): Promise<string[]> {
  try {
    const listeners = parseListeners(await runner('lsof', ['-nP', '-iTCP', '-sTCP:LISTEN']));
    const resolvedRoot = path.resolve(root);
    const discovered = new Set<string>();
    for (const listener of listeners) {
      let cwd = '';
      try { cwd = await fs.realpath(await processCwd(listener.pid, runner)); } catch { continue; }
      if (!cwd || (cwd !== resolvedRoot && !cwd.startsWith(resolvedRoot + path.sep))) continue;
      for (const port of listener.ports) {
        discovered.add(`http://127.0.0.1:${port}`);
        discovered.add(`http://localhost:${port}`);
      }
    }
    return [...discovered].sort();
  } catch {
    return [];
  }
}
