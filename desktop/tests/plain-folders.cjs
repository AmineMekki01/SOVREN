/** Exercise real folder-only file operations; never initialize the user's folder implicitly. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const {LocalFiles, repositoryMetadata} = require('../.test-build/local-files.js');
const exec = promisify(execFile);
async function fixture(t) {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-plain-folder-'));
  t.after(() => fs.rm(temporary, {recursive: true, force: true}));
  const root = path.join(await fs.realpath(temporary), 'project');
  await fs.mkdir(root);
  await fs.writeFile(path.join(root, 'calc.cjs'), 'exports.add = (a, b) => a - b;\n');
  await fs.writeFile(path.join(root, 'test.cjs'), "require('node:assert/strict').equal(require('./calc.cjs').add(2, 3), 5);\n");
  await fs.writeFile(path.join(root, 'notes.txt'), 'user work');
  await fs.writeFile(path.join(root, '.gitignore'), 'ignored/\n*.private\n!visible.private\n');
  const files = new LocalFiles(root, path.join(temporary, 'private-state/baseline.json'));
  return {root, files};
}
test('plain folders connect, reproduce a real bug, patch, test and review without .git', async t => {
  const {root, files} = await fixture(t);
  assert.deepEqual(await repositoryMetadata(root), {name: 'project', git_status: 'none', branch: '', commit: ''});
  const initial = await files.operate({operation: 'initialize'}, async () => {throw new Error('Unexpected command approval');});
  assert.equal(initial.status, 'ready'); assert.equal(initial.commit, '');
  const command = {operation: 'repository_v1', action: 'command', instruction_digest: '', command: 'node test.cjs'};
  const failed = await files.operate(command, async () => true);
  assert.notEqual(failed.exit_code, 0); assert.equal(failed.git_status, 'none');
  const read = await files.operate({operation: 'repository_v1', action: 'read', instruction_digest: '', path: 'calc.cjs'}, async () => true);
  const edited = await files.operate({operation: 'repository_v1', action: 'patch', instruction_digest: read.repository_instructions.digest,
    path: 'calc.cjs', expected_sha256: read.sha256, old_text: 'a - b', new_text: 'a + b'}, async () => true);
  assert.equal(edited.status, 'patch');
  const passed = await files.operate(command, async () => true);
  const review = await files.operate({operation: 'review'}, async () => true);
  assert.equal(passed.exit_code, 0);
  assert.equal(passed.revision_before, review.revision); assert.equal(passed.revision_after, review.revision);
  assert.deepEqual(review.files.map(file => file.path), ['calc.cjs']);
  assert.ok(review.diff.includes('+exports.add = (a, b) => a + b;'));
  assert.equal(await fs.readFile(path.join(root, 'notes.txt'), 'utf8'), 'user work');
  await assert.rejects(fs.access(path.join(root, '.git')));
});
test('folder-only discovery/instructions honor real Git ignore and private-file rules without a user index', async t => {
  const {root, files} = await fixture(t);
  await fs.mkdir(path.join(root, 'ignored'));
  await fs.writeFile(path.join(root, 'ignored/AGENTS.md'), 'HIDDEN_RULE');
  await fs.writeFile(path.join(root, '.env'), 'HIDDEN_SECRET');
  await fs.writeFile(path.join(root, 'hidden.private'), 'HIDDEN_PRIVATE');
  await fs.writeFile(path.join(root, 'visible.private'), 'visible');
  await files.initialize();
  const listed = await files.operate({operation: 'repository_v1', action: 'list', instruction_digest: ''}, async () => true);
  assert.ok(listed.files.includes('visible.private'));
  assert.ok(!listed.files.some(name => name === '.env' || name.startsWith('ignored/') || name === 'hidden.private'));
  const read = await files.operate({operation: 'read', path: 'hidden.private'}, async () => true);
  assert.equal(read.error_code, 'file_ignored');
  const rules = await files.operate({operation: 'repository_v1', action: 'instructions', instruction_digest: '', path: 'ignored'}, async () => true);
  assert.equal(rules.repository_instructions.complete, false);
  assert.ok(!JSON.stringify(rules).includes('HIDDEN_RULE'));
  await assert.rejects(fs.access(path.join(root, '.git')));
});
test('Git initialization happens only through a separately approved command and makes no initial commit', async t => {
  const {root, files} = await fixture(t);
  await files.initialize();
  const command = {operation: 'repository_v1', action: 'command', instruction_digest: '', command: 'git init -b main'};
  const denied = await files.operate(command, async () => false);
  assert.equal(denied.exit_code, 126); await assert.rejects(fs.access(path.join(root, '.git')));
  let approvals = 0;
  const approved = await files.operate(command, async () => {approvals++; return true;});
  assert.equal(approved.exit_code, 0); assert.equal(approvals, 1);
  assert.equal(approved.git_status, 'unborn'); assert.equal(approved.branch, 'main'); assert.equal(approved.commit, '');
  const ready = await files.operate({operation: 'initialize'}, async () => true);
  assert.equal(ready.status, 'ready'); assert.equal(ready.git_status, 'unborn');
  const beforeCommit = await files.review();
  assert.deepEqual(beforeCommit.files, []);
  await exec('git', ['-C', root, 'add', '.']);
  await exec('git', ['-C', root, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'Explicit fixture commit']);
  const metadata = await files.operate({operation: 'review'}, async () => true);
  assert.equal(metadata.git_status, 'ready'); assert.match(metadata.commit, /^[a-f0-9]{40,64}$/);
  assert.deepEqual(metadata.files, []);
});
test('malformed Git metadata is a friendly repair error, never mistaken for an ordinary folder', async t => {
  const {root} = await fixture(t);
  await fs.writeFile(path.join(root, '.git'), 'not valid Git metadata');
  await assert.rejects(repositoryMetadata(root), error => /Git metadata that could not be read/.test(error.message) && !error.message.includes('rev-parse'));
});
