const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const {execFile, spawn} = require("node:child_process");
const {promisify} = require("node:util");
const {LocalFiles, repositoryMetadata, runCommand} = require("../.test-build/local-files.js");
const exec = promisify(execFile);

async function fixture(t) {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), "sovren-local-test-"));
  t.after(() => fs.rm(temporary, {recursive: true, force: true}));
  const root = path.join(temporary, "repo");
  await fs.mkdir(root);
  await fs.writeFile(path.join(root, "calc.cjs"), "exports.add = (a, b) => a - b;\n");
  await fs.writeFile(path.join(root, "test.cjs"), "require('node:assert/strict').equal(require('./calc.cjs').add(2, 3), 5);\n");
  await fs.writeFile(path.join(root, "notes.txt"), "original\n");
  await fs.writeFile(path.join(root, ".gitignore"), ".env\nnode_modules/\n");
  for (const args of [["init", "-b", "main"], ["add", "."], ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "core.hooksPath=/dev/null", "commit", "-m", "fixture"]]) {
    await exec("git", ["-C", root, ...args]);
  }
  // Existing uncommitted work is part of the starting snapshot.
  await fs.writeFile(path.join(root, "notes.txt"), "user's uncommitted work\n");
  const files = new LocalFiles(await fs.realpath(root), path.join(temporary, "cache", "baseline.json"));
  await files.initialize();
  return {temporary, root: files.root, files};
}

test("actual local bug fix: failing test, hash-checked edit, passing test and real diff", async t => {
  const {root, files} = await fixture(t);
  let approvals = 0;
  const approve = async () => {approvals++; return true;};
  const failed = await files.operate({operation: "command", command: "node test.cjs"}, approve);
  assert.notEqual(failed.exit_code, 0);
  const read = await files.operate({operation: "read", path: "calc.cjs"}, approve);
  await files.operate({operation: 'patch', path: 'calc.cjs', expected_sha256: read.sha256, old_text: 'a - b', new_text: 'a + b'}, approve);
  const passed = await files.operate({operation: "command", command: "node test.cjs"}, approve);
  assert.equal(passed.exit_code, 0);
  assert.equal(approvals, 2);
  const review = await files.review();
  assert.equal(passed.revision_before, review.revision);
  assert.equal(passed.revision_after, review.revision);
  assert.notEqual(failed.revision_after, review.revision);
  assert.deepEqual(review.files.map(row => row.path), ["calc.cjs"]);
  assert.match(review.diff, /a \+ b/);
  assert.equal(await fs.readFile(path.join(root, "notes.txt"), "utf8"), "user's uncommitted work\n");
});

test("commands execute in an explicit subproject, report its directory and never persist cwd", async t => {
  const {root, files} = await fixture(t);
  const frontend = path.join(root, 'frontend');
  await fs.mkdir(frontend);
  await fs.writeFile(path.join(frontend, 'package.json'), '{"name":"frontend-fixture"}');
  const approve = async (command, directory) => { assert.equal(directory, frontend); return true; };
  const body = {operation: 'command_in_directory', cwd: 'frontend', command: 'node -e "if(require(\'./package.json\').name!==\'frontend-fixture\')process.exit(1);console.log(process.cwd())"'};
  const result = await files.operate(body, approve);
  assert.equal(result.exit_code, 0);
  assert.equal(result.stdout.trim(), frontend);
  assert.equal(result.cwd, 'frontend');
  assert.equal(result.revision_before, result.revision_after);
  await assert.rejects(fs.access(path.join(root, 'package.json')));
  const next = await runCommand(root, {operation: 'command', command: 'pwd'}, async (_, directory) => {
    assert.equal(directory, root); return true;
  });
  assert.equal(next.cwd, '.');
  assert.equal(next.stdout.trim(), root);
  const legacy = await runCommand(root, {operation: 'command', path: './frontend/', command: 'pwd'}, approve);
  assert.equal(legacy.stdout.trim(), frontend);
});

test("invalid, missing, conflicting or symlink command directories never request approval or execute", async t => {
  const {root, temporary} = await fixture(t);
  await fs.mkdir(path.join(root, 'frontend'));
  await fs.symlink(temporary, path.join(root, 'linked'));
  let approvals = 0;
  const approve = async () => { approvals++; return true; };
  for (const cwd of ['../other', '/tmp', 'C:\\other', 'a/../b', '.git', '.aws', 'missing', 'calc.cjs', 'linked', 'a\nb', 'a\0b']) {
    await assert.rejects(runCommand(root, {operation: 'command', cwd, command: 'touch should-not-exist'}, approve));
  }
  await assert.rejects(runCommand(root, {operation: 'command', cwd: 'frontend', path: 'other', command: 'touch should-not-exist'}, approve), /Conflicting/);
  await assert.rejects(runCommand(root, {operation: 'command_in_directory', command: 'touch should-not-exist'}, approve), /explicit cwd/);
  assert.equal(approvals, 0);
  await assert.rejects(fs.access(path.join(root, 'should-not-exist')));
});

test("a command directory swapped for a symlink during approval is rejected before execution", async t => {
  const {root, temporary} = await fixture(t);
  const folder = path.join(root, 'frontend');
  await fs.mkdir(folder);
  await assert.rejects(runCommand(root, {operation: 'command', cwd: 'frontend', command: 'touch should-not-exist'}, async () => {
    await fs.rmdir(folder);
    await fs.symlink(temporary, folder);
    return true;
  }), /symlinks/);
  await assert.rejects(fs.access(path.join(temporary, 'should-not-exist')));
});

test("review shows contextual hunks for a small change in a large file and cleans private snapshots", async t => {
  const {root, temporary, files} = await fixture(t);
  const name = "large $& file.txt";
  const lines = Array.from({length: 10000}, (_, i) => `original line ${i + 1}`);
  await fs.writeFile(path.join(root, name), lines.join("\n") + "\n");
  const baseline = new LocalFiles(root, path.join(temporary, "large-cache", "baseline.json"));
  await baseline.initialize();
  const read = await baseline.operate({operation: "read", path: name}, async () => true);
  lines[5000] = "changed line 5001";
  await baseline.operate({operation: "write", path: name, expected_sha256: read.sha256, content: lines.join("\n") + "\n"}, async () => true);
  const review = await baseline.review();
  assert.match(review.diff, /@@ -4998,7 \+4998,7 @@/);
  assert.ok(review.diff.includes('--- "a/large $& file.txt"'));
  assert.ok(review.diff.includes('-original line 5001\n+changed line 5001'));
  assert.ok(!review.diff.includes('original line 1\n'));
  assert.ok(review.diff.length < 1000);
  assert.equal(review.truncated, false);
  assert.deepEqual((await fs.readdir(path.join(temporary, "large-cache"))).sort(), ['baseline.json', 'baseline.json.touched']);
  assert.equal((await files.review()).files.length, 1);
});

test("review represents additions, deletions, modes and missing final newlines", async t => {
  const {root, files} = await fixture(t);
  await files.operate({operation: 'write', path: 'new.txt', expected_sha256: 'new', content: 'new content'}, async () => true);
  const old = await files.operate({operation: 'read', path: 'calc.cjs'}, async () => true);
  await files.operate({operation: 'delete', path: 'calc.cjs', expected_sha256: old.sha256}, async () => true);
  await fs.chmod(path.join(root, 'test.cjs'), 0o755);
  const review = await files.review();
  assert.ok(review.diff.includes('--- /dev/null\n+++ b/new.txt'));
  assert.ok(review.diff.includes('--- a/calc.cjs\n+++ /dev/null'));
  assert.ok(review.diff.includes('\\ No newline at end of file'));
  assert.ok(review.diff.includes('old mode 100644\nnew mode 100755'));
  assert.deepEqual(review.files.map(file => [file.path, file.status]), [['calc.cjs', 'deleted'], ['new.txt', 'added'], ['test.cjs', 'modified']]);
});

test("revision captures command edits after approval and supports a later check", async t => {
  const {root, files} = await fixture(t);
  const modified = await files.operate({operation: 'command', command: 'node -e "require(\'node:fs\').writeFileSync(\'calc.cjs\',\'exports.add = (a, b) => a + b;\\n\')"'}, async () => {
    await fs.writeFile(path.join(root, 'notes.txt'), 'user edited while reviewing approval\n');
    return true;
  });
  assert.equal(modified.exit_code, 0);
  assert.notEqual(modified.revision_before, modified.revision_after);
  const checked = await files.operate({operation: 'command', command: 'node test.cjs'}, async () => true);
  const reviewed = await files.review();
  assert.equal(checked.revision_before, reviewed.revision);
  assert.equal(checked.revision_after, reviewed.revision);
  assert.equal(await fs.readFile(path.join(root, 'notes.txt'), 'utf8'), 'user edited while reviewing approval\n');
});

test("truncated review still reports later files and the complete revision", async t => {
  const {root, temporary} = await fixture(t);
  await fs.writeFile(path.join(root, 'aaa-large.txt'), 'a'.repeat(240000));
  const files = new LocalFiles(root, path.join(temporary, 'bounded-cache', 'baseline.json'));
  await files.initialize();
  for (const [name, content] of [['aaa-large.txt', 'b'.repeat(240000)], ['zzz-later.txt', 'small later change\n']]) {
    const expected = name === 'aaa-large.txt' ? (await files.operate({operation: 'read', path: name}, async () => true)).sha256 : 'new';
    await files.operate({operation: 'write', path: name, expected_sha256: expected, content}, async () => true);
  }
  const reviewed = await files.review();
  assert.equal(reviewed.truncated, true);
  assert.ok(reviewed.diff.length <= 128000);
  assert.deepEqual(reviewed.files.map(file => file.path), ['aaa-large.txt', 'zzz-later.txt']);
  assert.equal((await files.review(false)).revision, reviewed.revision);
  assert.ok(!(await fs.readdir(path.join(temporary, 'bounded-cache'))).some(name => name.startsWith('.review-')));
});

test("rejects traversal, private files, symlinks and hard links", async t => {
  const {root, temporary, files} = await fixture(t);
  const outside = path.join(temporary, "private.txt");
  await fs.writeFile(outside, "outside secret");
  await fs.writeFile(path.join(root, ".env"), "private token");
  await fs.symlink(outside, path.join(root, "symlink.txt"));
  await fs.link(outside, path.join(root, "hardlink.txt"));
  for (const name of ["../private.txt", outside, ".git/config", ".env", "symlink.txt", "hardlink.txt"]) {
    await assert.rejects(files.operate({operation: "read", path: name}, async () => true));
  }
  assert.equal(await fs.readFile(outside, "utf8"), "outside secret");
});

test("stale file hashes cannot overwrite local edits", async t => {
  const {root, files} = await fixture(t);
  const read = await files.operate({operation: "read", path: "calc.cjs"}, async () => true);
  await fs.writeFile(path.join(root, "calc.cjs"), "user changed this");
  await assert.rejects(files.operate({operation: "write", path: "calc.cjs", expected_sha256: read.sha256, content: "overwrite"}, async () => true), /changed/);
  assert.equal(await fs.readFile(path.join(root, "calc.cjs"), "utf8"), "user changed this");
});

test('missing test files can be created directly without a read or hash', async t => {
  const {root, files} = await fixture(t);
  const name = 'frontend/src/hooks/useWebSocket.spec.ts';
  const absent = await files.operate({operation: 'read', path: name}, async () => true);
  assert.equal(absent.error_code, 'file_not_found');
  assert.equal(absent.next_operation, 'create');
  assert.doesNotMatch(absent.error, /ignored/);
  const created = await files.operate({operation: 'create', path: name, content: 'export const test = true;\n'}, async () => true);
  assert.equal(created.status, 'create');
  const read = await files.operate({operation: 'read', path: name}, async () => true);
  assert.equal(read.sha256, created.sha256);
  assert.match(read.content, /export const test = true/);
  assert.equal(await fs.readFile(path.join(root, name), 'utf8'), 'export const test = true;\n');
  assert.deepEqual((await files.review()).files.map(file => [file.path, file.status]), [[name, 'added']]);
});

test('create never overwrites existing or empty user files; legacy new-file writes remain compatible', async t => {
  const {root, files} = await fixture(t);
  for (const name of ['notes.txt', 'empty.txt']) {
    if (name === 'empty.txt') await fs.writeFile(path.join(root, name), '');
    const before = await fs.readFile(path.join(root, name));
    for (const body of [{operation: 'create'}, {operation: 'write', expected_sha256: 'new'}]) {
      const result = await files.operate({...body, path: name, content: 'overwrite'}, async () => true);
      assert.equal(result.error_code, 'file_exists');
      assert.equal(result.next_operation, 'read');
      assert.deepEqual(await fs.readFile(path.join(root, name)), before);
    }
  }
  const legacy = await files.operate({operation: 'write', path: 'legacy.txt', expected_sha256: 'new', content: 'compatible'}, async () => true);
  assert.equal(legacy.status, 'write');
  assert.equal(await fs.readFile(path.join(root, 'legacy.txt'), 'utf8'), 'compatible');
});

test('missing-file edits have actionable errors without creating directories, and ignored existing files are distinct', async t => {
  const {root, files} = await fixture(t);
  for (const operation of ['write', 'delete']) {
    const result = await files.operate({operation, path: 'missing/deep/file.ts', content: 'text'}, async () => true);
    assert.equal(result.error_code, 'file_not_found');
    await assert.rejects(fs.access(path.join(root, 'missing')));
  }
  await fs.appendFile(path.join(root, '.gitignore'), 'ignored.txt\n');
  await fs.writeFile(path.join(root, 'ignored.txt'), 'not disclosed');
  const ignored = await files.operate({operation: 'read', path: 'ignored.txt'}, async () => true);
  assert.equal(ignored.error_code, 'file_ignored');
  assert.equal(ignored.content, undefined);
  await fs.mkdir(path.join(root, 'directory'));
  const directory = await files.operate({operation: 'read', path: 'directory'}, async () => true);
  assert.equal(directory.error_code, 'not_a_file');
});

test('create publishes complete content without replacing a file that appeared during the operation', async t => {
  const {root, files} = await fixture(t);
  const link = fs.link;
  t.mock.method(fs, 'link', async (source, target) => {
    await fs.writeFile(target, 'intervening user work', {flag: 'wx'});
    return link(source, target);
  });
  const result = await files.operate({operation: 'create', path: 'raced.txt', content: 'agent content'}, async () => true);
  assert.equal(result.error_code, 'file_exists');
  assert.equal(await fs.readFile(path.join(root, 'raced.txt'), 'utf8'), 'intervening user work');
  assert.equal((await fs.readdir(root)).filter(name => name.startsWith('.sovren-')).length, 0);
});

test('create preserves file access and size limits without shell workarounds', async t => {
  const {root, temporary, files} = await fixture(t);
  await fs.symlink(temporary, path.join(root, 'linked'));
  for (const name of ['../private.txt', '.env', '.git/config', 'linked/private.txt']) {
    await assert.rejects(files.operate({operation: 'create', path: name, content: 'text'}, async () => true));
  }
  await assert.rejects(files.operate({operation: 'create', path: 'oversized/file', content: 'x'.repeat(256001)}, async () => true), /256 KB/);
  await assert.rejects(fs.access(path.join(root, 'oversized')));
  await assert.rejects(fs.access(path.join(temporary, 'private.txt')));
});

test('a focused patch preserves all surrounding bytes, CRLF, BOM and mode in a large file', async t => {
  const {root, temporary} = await fixture(t);
  const name = 'large.txt';
  const source = '\uFEFFheading\r\n' + 'unchanged line\r\n'.repeat(30000) + 'target = "old";\r\nlast line';
  await fs.writeFile(path.join(root, name), source);
  await fs.chmod(path.join(root, name), 0o755);
  const files = new LocalFiles(root, path.join(temporary, 'patch-cache', 'baseline.json'));
  await files.initialize();
  const read = await files.operate({operation: 'read', path: name}, async () => true);
  const result = await files.operate({operation: 'patch', path: name, expected_sha256: read.sha256, old_text: 'target = "old";', new_text: 'target = "new 😀";'}, async () => true);
  assert.equal(result.status, 'patch');
  assert.equal(await fs.readFile(path.join(root, name), 'utf8'), source.replace('target = "old";', 'target = "new 😀";'));
  assert.equal((await fs.stat(path.join(root, name))).mode & 0o777, 0o755);
  assert.equal((await files.operate({operation: 'read', path: name}, async () => true)).sha256, result.sha256);
  const review = await files.review();
  assert.equal(review.files.length, 1);
  assert.ok(review.diff.length < 2000);
  assert.match(review.diff, /\+target = "new 😀";/);
});

test('patch refuses missing, ambiguous, empty or unchanged matches and stale reads', async t => {
  const {root, files} = await fixture(t);
  await fs.writeFile(path.join(root, 'matches.txt'), 'aaa\nunchanged');
  const read = await files.operate({operation: 'read', path: 'matches.txt'}, async () => true);
  for (const [old_text, new_text, code] of [['absent', 'fixed', 'patch_not_found'], ['aa', 'fixed', 'patch_ambiguous'], ['', 'fixed', 'invalid_patch'], ['aaa', 'aaa', 'patch_no_change']]) {
    const result = await files.operate({operation: 'patch', path: 'matches.txt', expected_sha256: read.sha256, old_text, new_text}, async () => true);
    assert.equal(result.error_code, code);
    assert.equal(await fs.readFile(path.join(root, 'matches.txt'), 'utf8'), 'aaa\nunchanged');
  }
  await fs.writeFile(path.join(root, 'matches.txt'), 'user edited');
  await assert.rejects(files.operate({operation: 'patch', path: 'matches.txt', expected_sha256: read.sha256, old_text: 'aaa', new_text: 'fixed'}, async () => true), /changed/);
  assert.equal(await fs.readFile(path.join(root, 'matches.txt'), 'utf8'), 'user edited');
});

test('patch detects an edit while preparing replacement and cleans its temporary file', async t => {
  const {root, files} = await fixture(t);
  const read = await files.operate({operation: 'read', path: 'calc.cjs'}, async () => true);
  const write = fs.writeFile;
  t.mock.method(fs, 'writeFile', async (file, ...args) => {
    if (path.basename(file).startsWith('.sovren-')) await write(path.join(root, 'calc.cjs'), 'intervening user work');
    return write(file, ...args);
  });
  const result = await files.operate({operation: 'patch', path: 'calc.cjs', expected_sha256: read.sha256, old_text: 'a - b', new_text: 'a + b'}, async () => true);
  assert.equal(result.error_code, 'file_changed');
  assert.equal(await fs.readFile(path.join(root, 'calc.cjs'), 'utf8'), 'intervening user work');
  assert.equal((await fs.readdir(root)).filter(name => name.startsWith('.sovren-')).length, 0);
});

test('patch bounds snippets and rejects binary files without mutation', async t => {
  const {root, files} = await fixture(t);
  const read = await files.operate({operation: 'read', path: 'calc.cjs'}, async () => true);
  const oversized = await files.operate({operation: 'patch', path: 'calc.cjs', expected_sha256: read.sha256, old_text: 'a - b', new_text: 'x'.repeat(64001)}, async () => true);
  assert.equal(oversized.error_code, 'invalid_patch');
  const binary = Buffer.from('a\0b');
  await fs.writeFile(path.join(root, 'binary.txt'), binary);
  const digest = require('node:crypto').createHash('sha256').update(binary).digest('hex');
  await assert.rejects(files.operate({operation: 'patch', path: 'binary.txt', expected_sha256: digest, old_text: 'a', new_text: 'b'}, async () => true), /NUL/);
  assert.deepEqual(await fs.readFile(path.join(root, 'binary.txt')), binary);
});

test("denied or cancelled commands never execute", async t => {
  const {root} = await fixture(t);
  const body = {operation: "command", command: "touch should-not-exist"};
  assert.equal((await runCommand(root, body, async () => false)).exit_code, 126);
  const cancel = new AbortController();
  cancel.abort();
  assert.equal((await runCommand(root, body, async () => true, cancel.signal)).exit_code, 130);
  await assert.rejects(fs.access(path.join(root, "should-not-exist")));
});

test('cancellation during final directory validation cannot start a process', async t => {
  const {root} = await fixture(t);
  const cancel = new AbortController(), original = fs.lstat;
  let rootChecks = 0;
  fs.lstat = async (target, ...args) => {
    const stat = await original(target, ...args);
    if (target === root && ++rootChecks === 2) cancel.abort();
    return stat;
  };
  try {
    const result = await runCommand(root, {operation: 'command', command: 'touch cancelled-marker'}, async () => true, cancel.signal);
    assert.equal(result.exit_code, 130);
    await assert.rejects(fs.access(path.join(root, 'cancelled-marker')));
  } finally { fs.lstat = original; }
});

test("bounds command output and terminates timed-out process groups", async t => {
  const {root} = await fixture(t);
  const output = await runCommand(root, {operation: "command", command: "node -e \"process.stdout.write('x'.repeat(150000))\""}, async () => true);
  assert.equal(output.exit_code, 0);
  assert.equal(output.stdout.length, 128000);
  assert.equal(output.output_truncated, true);
  const timeout = await runCommand(root, {operation: "command", command: "node -e \"setInterval(()=>{},1000)\"", timeout_seconds: 1}, async () => true);
  assert.equal(timeout.exit_code, 130);
  assert.match(timeout.error, /stopped or timed out/);
});

test("a selected subfolder stays in folder mode without inheriting parent Git access, and replaced roots are rejected", async t => {
  const {root, temporary, files} = await fixture(t);
  const subfolder = path.join(root, "sub");
  await fs.mkdir(subfolder);
  assert.deepEqual(await repositoryMetadata(subfolder), {name: 'sub', git_status: 'none', branch: '', commit: ''});
  await fs.rename(root, path.join(temporary, "previous"));
  await fs.symlink(path.join(temporary, "previous"), root);
  await assert.rejects(files.operate({operation: "read", path: "calc.cjs"}, async () => true), /folder changed/);
});

test("the independent supervisor stops commands when the desktop process disappears", async t => {
  const {root} = await fixture(t);
  const modulePath = require.resolve("../.test-build/local-files.js");
  const command = "node -e \"require('node:fs').writeFileSync('running.pid',String(process.pid));setInterval(()=>{},1000)\"";
  const script = `require(${JSON.stringify(modulePath)}).runCommand(${JSON.stringify(root)}, {operation:'command',command:${JSON.stringify(command)},timeout_seconds:20},async()=>true)`;
  const desktop = spawn(process.execPath, ["-e", script], {stdio: "ignore"});
  t.after(() => {try {desktop.kill("SIGKILL");} catch {}});
  let pid;
  for (let i = 0; i < 100; i++) {
    try {pid = Number(await fs.readFile(path.join(root, "running.pid"), "utf8")); break;}
    catch {await new Promise(resolve => setTimeout(resolve, 20));}
  }
  assert.ok(pid);
  t.after(() => {try {process.kill(pid, "SIGKILL");} catch {}});
  desktop.kill("SIGKILL");
  let stopped = false;
  for (let i = 0; i < 100; i++) {
    try {process.kill(pid, 0);}
    catch {stopped = true; break;}
    await new Promise(resolve => setTimeout(resolve, 20));
  }
  assert.equal(stopped, true);
});
