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
  await files.operate({operation: "write", path: "calc.cjs", expected_sha256: read.sha256, content: "exports.add = (a, b) => a + b;\n"}, approve);
  const passed = await files.operate({operation: "command", command: "node test.cjs"}, approve);
  assert.equal(passed.exit_code, 0);
  assert.equal(approvals, 2);
  const review = await files.review();
  assert.deepEqual(review.files.map(row => row.path), ["calc.cjs"]);
  assert.match(review.diff, /a \+ b/);
  assert.equal(await fs.readFile(path.join(root, "notes.txt"), "utf8"), "user's uncommitted work\n");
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

test("denied or cancelled commands never execute", async t => {
  const {root} = await fixture(t);
  const body = {operation: "command", command: "touch should-not-exist"};
  assert.equal((await runCommand(root, body, async () => false)).exit_code, 126);
  const cancel = new AbortController();
  cancel.abort();
  assert.equal((await runCommand(root, body, async () => true, cancel.signal)).exit_code, 130);
  await assert.rejects(fs.access(path.join(root, "should-not-exist")));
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

test("requires the selected Git root and detects replaced roots", async t => {
  const {root, temporary, files} = await fixture(t);
  const subfolder = path.join(root, "sub");
  await fs.mkdir(subfolder);
  await assert.rejects(repositoryMetadata(subfolder), /root folder/);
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
