const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const {LocalFiles} = require('../.test-build/local-files.js');
const {globFilter} = require('../.test-build/repository-context.js');
const project = require('../../coding-runner/tests/fixtures/discovery-project.json');
const exec = promisify(execFile);
async function fixture(t) {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-discovery-'));
  t.after(() => fs.rm(temporary, {recursive: true, force: true}));
  const root = await fs.realpath(temporary);
  for (const [name, content] of Object.entries(project.files)) {
    await fs.mkdir(path.dirname(path.join(root, name)), {recursive: true});
    await fs.writeFile(path.join(root, name), content);
  }
  await exec('git', ['init', '-b', 'main'], {cwd: root});
  await exec('git', ['add', '.'], {cwd: root});
  await exec('git', ['-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'fixture'], {cwd: root});
  const files = new LocalFiles(root, path.join(root, '.git/sovren-test-baseline.json'));
  await files.initialize();
  return {root, files, op: body => files.operate(body, async () => {throw new Error('Unexpected approval');})};
}
const guarded = (action, body = {}) => ({operation: 'repository_v1', action, instruction_digest: '', ...body});

test('glob matching has bounded wildcard behavior and handles Unicode filenames', () => {
  assert.equal(globFilter('*a'.repeat(90) + 'b')('a'.repeat(1000)), false);
  assert.equal(globFilter('?.ts')('😀.ts'), true);
  assert.equal(globFilter('**/test?.ts')('a/b/test1.ts'), true);
  assert.equal(globFilter('src/*.ts')('src/nested/file.ts'), false);
});

test('scoped filename globs and literal search pages cover every result without duplicates', async t => {
  const {op} = await fixture(t);
  for (const entry of project.glob_cases) {
    const result = await op({operation: 'list', path: 'frontend/src', glob: entry.pattern});
    assert.deepEqual(result.files, entry.names.map(name => 'frontend/src/' + name));
  }
  let cursor = '', matches = [];
  do {
    const page = await op({operation: 'search', path: './frontend/src/', glob: '**/*.ts', query: 'VALIDATOR', page_size: 1, cursor});
    assert.equal(page.matches.length, 1);
    matches.push(...page.matches.map(item => item.path + ':' + item.line));
    cursor = page.next_cursor;
  } while (cursor);
  assert.deepEqual(matches, ['frontend/src/alpha.ts:1', 'frontend/src/alpha.ts:2', 'frontend/src/nested/beta.ts:1']);
  assert.equal(new Set(matches).size, matches.length);
});

test('discovery reaches files past the old root listing limit and detects stale cursors', async t => {
  const {root, op} = await fixture(t);
  await fs.mkdir(path.join(root, 'many'));
  await Promise.all(Array.from({length: 1005}, (_, i) => fs.writeFile(path.join(root, `many/${String(i).padStart(4, '0')}.ts`), 'needle')));
  let cursor = '', count = 0, last;
  do { last = await op({operation: 'list', path: 'many', page_size: 200, cursor}); count += last.files.length; cursor = last.next_cursor; } while (cursor);
  assert.equal(count, 1005); assert.equal(last.files.at(-1), 'many/1004.ts');
  const first = await op({operation: 'search', path: 'frontend/src', query: 'validator', page_size: 1});
  assert.equal((await op({operation: 'search', path: 'frontend/src', query: 'other', page_size: 1, cursor: first.next_cursor})).error_code, 'cursor_stale');
  await fs.writeFile(path.join(root, 'frontend/src/alpha.ts'), 'changed validator');
  assert.equal((await op({operation: 'search', path: 'frontend/src', query: 'validator', page_size: 1, cursor: first.next_cursor})).error_code, 'cursor_stale');
  assert.equal((await op({operation: 'list', cursor: 'invalid!'})).error_code, 'invalid_cursor');
});

test('scope excludes unrelated unsafe files, binary search content and ignored/private paths', async t => {
  const {root, op} = await fixture(t);
  await fs.symlink('/tmp', path.join(root, 'backend/outside'));
  assert.ok((await op({operation: 'list', path: 'frontend'})).files.length);
  await fs.writeFile(path.join(root, 'frontend/binary'), Buffer.from('validator\0'));
  assert.equal((await op({operation: 'search', path: 'frontend', query: 'validator'})).matches.some(item => item.path.endsWith('binary')), false);
  await fs.writeFile(path.join(root, '.env'), 'PRIVATE');
  const rootList = await op({operation: 'list', path: 'frontend'});
  assert.ok(rootList.files.every(name => name.startsWith('frontend/')));
  for (const scope of ['../outside', '/tmp', '.git', 'missing', 'frontend/src/alpha.ts']) await assert.rejects(op({operation: 'list', path: scope}));
  for (const glob of ['../*', '[abc]', '{a,b}', '/tmp/*']) await assert.rejects(op({operation: 'list', glob}));
});

test('guarded file scopes give an actionable directory error, not incomplete instructions', async t => {
  const {op} = await fixture(t);
  for (const action of ['search', 'list', 'instructions']) {
    const result = await op(guarded(action, {path: 'frontend/src/alpha.ts', query: 'validator'}));
    assert.equal(result.error_code, 'invalid_scope');
    assert.equal(result.executed, false);
    assert.equal(result.repository_instructions, undefined);
    assert.deepEqual(result.suggested_arguments, {path: 'frontend/src', glob: 'alpha.ts'});
    assert.ok(!result.error.includes('Command cwd'));
  }
  const result = await op(guarded('search', {path: 'frontend/src', glob: 'alpha.ts', query: 'validator'}));
  assert.equal(result.matches.length, 2);
  assert.equal(result.repository_instructions.complete, true);
});

test('instructions are automatic, ordered, scoped, refreshed and required before mutation or approval', async t => {
  const {root, op, files} = await fixture(t);
  const body = guarded('create', {path: 'frontend/src/new/deep/file.ts', content: 'created'});
  const first = await op(body);
  assert.equal(first.error_code, 'instructions_changed'); assert.equal(first.executed, false);
  assert.deepEqual(first.repository_instructions.files.map(file => file.path), ['AGENTS.md', 'frontend/AGENTS.md', 'frontend/src/AGENTS.md']);
  assert.equal(JSON.stringify(first).includes('Backend rules'), false);
  await assert.rejects(fs.access(path.join(root, body.path)));
  const created = await op({...body, instruction_digest: first.repository_instructions.digest});
  assert.equal(created.status, 'create');
  await fs.writeFile(path.join(root, 'frontend/AGENTS.md'), 'New frontend rules');
  const fresh = await op({...body, instruction_digest: first.repository_instructions.digest});
  assert.equal(fresh.error_code, 'instructions_changed');
  const command = guarded('command_in_directory', {cwd: 'frontend', command: 'touch should-not-run'});
  assert.equal((await op(command)).error_code, 'instructions_changed');
  const rules = await op(guarded('instructions', {path: 'frontend'}));
  const changedWhileApproving = await files.operate({...command, instruction_digest: rules.repository_instructions.digest}, async () => {
    await fs.writeFile(path.join(root, 'AGENTS.md'), 'New root rules during approval'); return true;
  });
  assert.equal(changedWhileApproving.error_code, 'instructions_changed');
  await assert.rejects(fs.access(path.join(root, 'frontend/should-not-run')));
});

test('incomplete, ignored, linked, binary and oversized instructions cannot permit edits', async t => {
  const {root, op} = await fixture(t);
  for (const content of [Buffer.from([255]), Buffer.from('binary\0rules'), Buffer.alloc(16_001)]) {
    await fs.writeFile(path.join(root, 'AGENTS.md'), content);
    const result = await op(guarded('create', {path: 'blocked.ts', content: 'bad'}));
    assert.equal(result.error_code, 'instructions_incomplete');
    await assert.rejects(fs.access(path.join(root, 'blocked.ts')));
  }
  await fs.unlink(path.join(root, 'AGENTS.md'));
  await fs.symlink(path.join(root, 'frontend/AGENTS.md'), path.join(root, 'AGENTS.md'));
  assert.equal((await op(guarded('create', {path: 'blocked.ts'}))).error_code, 'instructions_incomplete');
  const ignored = await op(guarded('instructions', {path: 'ignored'}));
  assert.equal(ignored.repository_instructions.complete, false);
  assert.equal(JSON.stringify(ignored).includes('Do not expose'), false);
});

test('removing instructions invalidates the prior acknowledgement; dropping guarded fields fails closed', async t => {
  const {root, op} = await fixture(t);
  const rules = await op(guarded('instructions'));
  await fs.unlink(path.join(root, 'AGENTS.md'));
  const body = guarded('create', {path: 'new.ts', content: 'new', instruction_digest: rules.repository_instructions.digest});
  const removed = await op(body);
  assert.equal(removed.error_code, 'instructions_changed'); assert.deepEqual(removed.repository_instructions.files, []);
  assert.equal((await op({...body, instruction_digest: removed.repository_instructions.digest})).status, 'create');
  await assert.rejects(op({operation: 'repository_v1', path: 'bad.ts'}));
});
