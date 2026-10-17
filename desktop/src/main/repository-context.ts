/** Bounded repository discovery and source-labelled AGENTS.md snapshots. */
import {createHash} from 'node:crypto';
import path from 'node:path';
import type {Operation} from './local-files';

const digest = (value: unknown) => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const MAX_PAGE_BYTES = 64_000;
export type InstructionBundle = {version: number; scope: string; digest: string; complete: boolean;
  files: {path: string; scope: string; sha256: string; content: string}[];
  issues: {path: string; code: string}[]};

export function scopedPath(value = ''): string {
  const portable = value.replaceAll('\\', '/'), parts = portable.split('/');
  if (value.length > 1000 || /[\x00-\x1f\x7f]/.test(value) || portable.startsWith('/') || /^[a-zA-Z]:/.test(portable)
    || parts.some(p => ['..', '.git', '.ssh', '.aws'].includes(p))) throw new Error('Scope must stay inside the repository, outside private directories.');
  return parts.filter(p => p && p !== '.').join('/') || '.';
}

export function globFilter(pattern = ''): (name: string) => boolean {
  if (pattern.length > 200 || /[\x00-\x1f\x7f\[\]{}\\]/.test(pattern) || pattern.startsWith('/') || pattern.split('/').includes('..')) throw new Error('Use a relative glob of up to 200 characters with *, ** and ? only.');
  if (!pattern) return () => true;
  const tokens: {kind: string; value?: string}[] = [], chars = Array.from(pattern);
  for (let i = 0; i < chars.length; i++) {
    if (chars[i] === '*' && chars[i + 1] === '*' && chars[i + 2] === '/') { tokens.push({kind: 'dirs'}); i += 2; }
    else if (chars[i] === '*' && chars[i + 1] === '*') { tokens.push({kind: 'all'}); i++; }
    else if (chars[i] === '*') tokens.push({kind: 'star'});
    else if (chars[i] === '?') tokens.push({kind: 'one'});
    else tokens.push({kind: 'literal', value: chars[i]});
  }
  // Dynamic programming avoids shell expansion and regex backtracking on
  // repeated wildcard patterns in the native desktop process.
  return name => {
    const text = Array.from(pattern.includes('/') ? name : path.posix.basename(name));
    let next = new Array<boolean>(text.length + 1).fill(false); next[text.length] = true;
    for (const token of [...tokens].reverse()) {
      const current = new Array<boolean>(text.length + 1).fill(false);
      let directorySuffix = false;
      for (let j = text.length; j >= 0; j--) {
        if (token.kind === 'dirs') {
          directorySuffix ||= j < text.length && text[j] === '/' && next[j + 1];
          current[j] = next[j] || directorySuffix;
        } else if (token.kind === 'star' || token.kind === 'all') current[j] = next[j] || (j < text.length && (token.kind === 'all' || text[j] !== '/') && current[j + 1]);
        else current[j] = j < text.length && next[j + 1] && (token.kind === 'one' ? text[j] !== '/' : token.value === text[j]);
      }
      next = current;
    }
    return next[0];
  };
}

export async function discover(body: Operation, names: string[], stat: (name: string) => Promise<{size: number; mtimeMs: number; ctimeMs: number}>, read: (name: string) => Promise<Buffer>) {
  const scope = scopedPath(body.path), pattern = body.glob || '', filter = globFilter(pattern);
  const selected = names.filter(name => (scope === '.' || name.startsWith(scope + '/')) && filter(scope === '.' ? name : name.slice(scope.length + 1))).sort();
  const metadata = [];
  for (const name of selected) {
    const info = await stat(name);
    metadata.push([name, info.size, info.mtimeMs, info.ctimeMs]);
  }
  const pageSize = Math.min(200, Math.max(1, body.page_size || 100));
  const fingerprint = digest([body.operation, scope, pattern, body.query || '', pageSize, metadata]);
  let offset = 0;
  if (body.cursor) {
    try {
      if (body.cursor.length > 2000 || !/^[A-Za-z0-9_-]+$/.test(body.cursor)) throw new Error();
      const token = JSON.parse(Buffer.from(body.cursor, 'base64url').toString('utf8'));
      if (!Number.isSafeInteger(token.offset) || token.offset < 0 || typeof token.fingerprint !== 'string') throw new Error();
      if (token.fingerprint !== fingerprint) return {error: 'Discovery changed or cursor arguments differ. Restart without a cursor.', error_code: 'cursor_stale'};
      offset = token.offset;
    } catch { return {error: 'Invalid discovery cursor. Restart without a cursor.', error_code: 'invalid_cursor'}; }
  }
  const items: unknown[] = [];
  let seen = 0, bytes = 0, more = false;
  const add = (item: unknown) => {
    if (seen++ < offset) return true;
    const size = Buffer.byteLength(JSON.stringify(item));
    if (items.length >= pageSize || bytes + size > MAX_PAGE_BYTES) { more = true; return false; }
    items.push(item); bytes += size; return true;
  };
  if (body.operation === 'list') {
    for (const name of selected) if (!add(name)) break;
  } else {
    if (!body.query || body.query.length > 300) throw new Error('Supply a literal search query up to 300 characters.');
    const query = body.query.toLowerCase();
    outer: for (const name of selected) {
      const raw = await read(name);
      if (raw.includes(0)) continue;
      for (const [i, line] of raw.toString('utf8').split('\n').entries()) {
        if (line.toLowerCase().includes(query) && !add({path: name, line: i + 1, text: line.slice(0, 500)})) break outer;
      }
    }
  }
  const next = more ? Buffer.from(JSON.stringify({fingerprint, offset: offset + items.length})).toString('base64url') : null;
  return {[body.operation === 'list' ? 'files' : 'matches']: items, scope, glob: pattern, page_size: pageSize, next_cursor: next, truncated: more};
}

export async function repositoryInstructions(scope: string, inspect: (name: string) => Promise<Buffer | null>): Promise<InstructionBundle> {
  scope = scopedPath(scope);
  const parts = scope === '.' ? [] : scope.split('/');
  if (parts.length > 32) throw new Error('Instruction scope exceeds 32 directory levels.');
  const files: InstructionBundle['files'] = [], issues: InstructionBundle['issues'] = [];
  let total = 0;
  for (let depth = 0; depth <= parts.length; depth++) {
    const directory = parts.slice(0, depth).join('/'), name = (directory ? directory + '/' : '') + 'AGENTS.md';
    try {
      const raw = await inspect(name);
      if (raw === null) continue;
      if (raw.length > 16_000 || total + raw.length > 32_000) { issues.push({path: name, code: 'instruction_limit'}); continue; }
      const content = new TextDecoder('utf-8', {fatal: true}).decode(raw);
      if (content.includes('\0')) throw new Error('Binary instructions');
      total += raw.length;
      files.push({path: name, scope: directory || '.', sha256: createHash('sha256').update(raw).digest('hex'), content});
    } catch { issues.push({path: name, code: 'instruction_unavailable'}); }
  }
  return {version: 1, scope, files, issues, complete: issues.length === 0,
    digest: digest([scope, files.map(file => [file.path, file.sha256]), issues])};
}
