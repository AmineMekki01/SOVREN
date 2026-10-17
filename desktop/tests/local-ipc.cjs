/** Evaluate the actual compiled entry with Electron stubs; no GUI is launched. */
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const {EventEmitter} = require("node:events");
const {createRequire} = require("node:module");
const {execFile} = require("node:child_process");
const {promisify} = require("node:util");
const exec = promisify(execFile);

test("compiled startup registers all local IPC handlers before opening a window", async t => {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), "sovren-ipc-test-"));
  t.after(() => fs.rm(temporary, {recursive: true, force: true}));
  await fs.mkdir(path.join(temporary, "selected-checkout"));
  const checkout = await fs.realpath(path.join(temporary, "selected-checkout"));
  await fs.writeFile(path.join(checkout, "user-change.txt"), "keep my uncommitted changes");
  const stateFile = path.join(temporary, "local-coding", "state.json");
  await fs.mkdir(path.dirname(stateFile));
  const workspaceId = "00000000-0000-4000-8000-000000000001";
  await fs.writeFile(stateFile, JSON.stringify({
    device_id: "00000000-0000-4000-8000-000000000002", device_key: "test-device-proof",
    grants: {grant: {root: checkout, origin: "http://localhost:5173", user_id: "owner"}},
    workspaces: {[workspaceId]: {grant_id: "grant"}},
    command_rules: [{grant_id: 'grant', user_id: 'owner', kind: 'prefix', value: ['npm', 'run', 'build'], label: 'npm run build'}],
  }));
  const requests = [];
  let userId = "owner";
  let job;
  let activeWorkspaceIds = [];
  for (const args of [["init", "-b", "main"], ["add", "."], ["-c", "user.name=Test", "-c", "user.email=test@example.invalid", "-c", "core.hooksPath=/dev/null", "commit", "-m", "fixture"]]) await exec("git", ["-C", checkout, ...args]);
  const handlers = new Map(), order = [], windows = [];
  const app = new EventEmitter();
  Object.assign(app, {
    isPackaged: false, whenReady: () => Promise.resolve(),
    getPath: () => temporary, quit: () => {},
  });
  class FakeWindow extends EventEmitter {
    constructor() {
      super();
      order.push("window");
      this.webContents = new EventEmitter();
      Object.assign(this.webContents, {
        id: windows.length + 1,
        mainFrame: {url: "http://localhost:5173/", routingId: 1, processId: 7},
        openDevTools: () => {}, send: () => {}, goBack: () => {},
      });
      windows.push(this);
    }
    loadURL() {}
    loadFile() {}
    static getAllWindows() { return windows; }
  }
  class FakeTray extends EventEmitter {
    setToolTip() {}
    setContextMenu() {}
  }
  const image = {isEmpty: () => true, setTemplateImage: () => {}};
  const electron = {
    app, BrowserWindow: FakeWindow, Tray: FakeTray,
    ipcMain: {
      handle(name, fn) {
        assert.ok(!handlers.has(name), "duplicate handler " + name);
        order.push(name); handlers.set(name, fn);
      },
      on: () => {},
    },
    nativeImage: {createFromPath: () => image, createEmpty: () => image},
    Menu: {buildFromTemplate: () => ({})},
    globalShortcut: {register: () => true, isRegistered: () => false, unregister: () => {}},
    shell: {openExternal: () => {}},
    dialog: {
      showOpenDialog: () => { throw new Error("Tests must not open native dialogs"); },
      showMessageBox: () => { throw new Error("Tests must not open native dialogs"); },
    },
  };
  const file = path.resolve(__dirname, "../.test-build/runtime/main/index.js");
  const actualRequire = createRequire(file);
  const script = await fs.readFile(file, "utf8");
  vm.runInNewContext(script, {
    require: name => name === "electron" ? electron : actualRequire(name),
    module: {exports: {}}, exports: {}, __dirname: path.dirname(file), __filename: file,
    process: {env: {}, platform: "darwin", execPath: process.execPath},
    console, URL, Buffer, TextDecoder, TextEncoder, AbortController, AbortSignal,
    fetch: async (url, options) => {
      requests.push({url, body: options.body ? JSON.parse(options.body) : null});
      let value = {status: "running"};
      if (url.endsWith("/auth/me")) value = {id: userId};
      else if (url.endsWith("/sessions/reconcile")) value = {active_workspace_ids: activeWorkspaceIds};
      else if (url.endsWith("/claim")) value = job;
      return {ok: true, json: async () => value};
    },
    setTimeout, clearTimeout, setInterval, clearInterval,
  }, {filename: file});
  await new Promise(resolve => setImmediate(resolve));
  for (const name of ["local-coding-info", "local-coding-connect", "local-coding-process", "local-coding-cancel", "local-coding-command-decision", "local-coding-clear-command-rules"]) {
    assert.equal(typeof handlers.get(name), "function", name);
    assert.ok(order.indexOf(name) < order.indexOf("window"), name + " registered too late");
  }
  const contents = windows[0].webContents;
  const event = {sender: contents, senderFrame: contents.mainFrame};
  const info = await handlers.get("local-coding-info")(event);
  assert.match(info.device_id, /^[a-f\d-]{36}$/);
  assert.deepEqual(Object.keys(info), ["device_id"]);
  await handlers.get("local-coding-info")(event, {token: "test-auth-token"});
  assert.deepEqual((JSON.parse(await fs.readFile(stateFile, "utf8"))).workspaces, {});
  assert.equal(JSON.parse(await fs.readFile(stateFile, "utf8")).command_rules[0].directory, checkout);
  assert.equal(await fs.readFile(path.join(checkout, "user-change.txt"), "utf8"), "keep my uncommitted changes");
  assert.equal(requests[1].url, "http://localhost:5173/api/coding/local/sessions/reconcile");
  assert.equal(requests[1].body.workspace_ids[0], workspaceId);
  // Exercise the actual compiled native command path with an in-chat decision.
  // Native dialog stubs still throw: no GUI approval is available in this test.
  activeWorkspaceIds = [workspaceId];
  job = {workspace_id: workspaceId, conversation_id: "chat", grant_id: "grant", claim_token: "claim", request: {operation: "initialize"}};
  await handlers.get("local-coding-process")(event, {token: "test-auth-token", operation_id: "00000000-0000-4000-8000-000000000003"});
  await handlers.get("local-coding-clear-command-rules")(event, {token: "test-auth-token", workspace_id: workspaceId});
  await fs.mkdir(path.join(checkout, 'frontend'));
  const commandDirectory = path.join(checkout, 'frontend');
  job = {...job, request: {operation: "command_in_directory", cwd: 'frontend', command: "printf approved > approved-marker.txt", task: "Write a test marker", reason: "Prove no command executes before explicit approval"}};
  const run = handlers.get("local-coding-process")(event, {token: "test-auth-token", operation_id: "00000000-0000-4000-8000-000000000004"});
  let pending;
  for (let attempt = 0; attempt < 100; attempt++) {
    const state = await handlers.get("local-coding-info")(event, {token: "test-auth-token"});
    pending = state.approvals?.[0];
    if (pending) break;
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  assert.ok(pending);
  assert.equal(pending.command, job.request.command);
  assert.equal(pending.reason, job.request.reason);
  assert.equal(pending.directory, commandDirectory);
  await assert.rejects(fs.access(path.join(checkout, "approved-marker.txt")));
  await assert.rejects(fs.access(path.join(commandDirectory, "approved-marker.txt")));
  userId = "different-account";
  await assert.rejects(handlers.get("local-coding-command-decision")(event, {token: "test-auth-token", request_id: pending.id, decision: "once"}), /another account/);
  userId = "owner";
  await handlers.get("local-coding-command-decision")(event, {token: "test-auth-token", request_id: pending.id, decision: "always"});
  await run;
  assert.equal(await fs.readFile(path.join(commandDirectory, "approved-marker.txt"), "utf8"), "approved");
  assert.equal((await handlers.get("local-coding-info")(event, {token: "test-auth-token"})).approvals.length, 0);
  const savedRules = JSON.parse(await fs.readFile(stateFile, "utf8")).command_rules;
  assert.equal(savedRules.length, 1);
  assert.equal(savedRules[0].kind, "exact");
  assert.equal(savedRules[0].directory, commandDirectory);
  assert.ok(!JSON.stringify(savedRules).includes(job.request.command));
  await fs.unlink(path.join(commandDirectory, "approved-marker.txt"));
  await handlers.get("local-coding-process")(event, {token: "test-auth-token", operation_id: "00000000-0000-4000-8000-000000000005"});
  assert.equal(await fs.readFile(path.join(commandDirectory, "approved-marker.txt"), "utf8"), "approved");
  await handlers.get("local-coding-clear-command-rules")(event, {token: "test-auth-token", workspace_id: workspaceId});
  assert.equal(JSON.parse(await fs.readFile(stateFile, "utf8")).command_rules.length, 0);
  await fs.unlink(path.join(commandDirectory, "approved-marker.txt"));
  const denied = handlers.get("local-coding-process")(event, {token: "test-auth-token", operation_id: "00000000-0000-4000-8000-000000000006"});
  pending = null;
  for (let attempt = 0; attempt < 100; attempt++) {
    pending = (await handlers.get("local-coding-info")(event, {token: "test-auth-token"})).approvals?.[0];
    if (pending) break;
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  assert.ok(pending);
  await handlers.get("local-coding-command-decision")(event, {token: "test-auth-token", request_id: pending.id, decision: "deny"});
  await denied;
  await assert.rejects(fs.access(path.join(checkout, "approved-marker.txt")));
  await assert.rejects(fs.access(path.join(commandDirectory, "approved-marker.txt")));

  job = {...job, request: {operation: 'create', path: 'frontend/src/regression.spec.ts', content: 'export const fixture = true;\n'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000007'});
  assert.equal(await fs.readFile(path.join(commandDirectory, 'src/regression.spec.ts'), 'utf8'), 'export const fixture = true;\n');
  assert.equal((await handlers.get('local-coding-info')(event, {token: 'test-auth-token'})).approvals.length, 0);

  job = {...job, request: {operation: 'patch', path: 'frontend/src/regression.spec.ts', expected_sha256: require('node:crypto').createHash('sha256').update('export const fixture = true;\n').digest('hex'), old_text: 'true', new_text: 'false'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000008'});
  assert.equal(requests.at(-1).body.result.error, undefined);
  assert.equal(requests.at(-1).body.result.status, 'patch');
  assert.equal(await fs.readFile(path.join(commandDirectory, 'src/regression.spec.ts'), 'utf8'), 'export const fixture = false;\n');

  await fs.writeFile(path.join(commandDirectory, 'package.json'), '{"scripts":{"test":"node --test"}}');
  job = {...job, request: {operation: 'tooling', cwd: 'frontend'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000009'});
  const inventory = requests.at(-1).body.result;
  assert.equal(inventory.error, undefined);
  assert.equal(inventory.cwd, 'frontend');
  assert.equal(JSON.parse(inventory.files.find(file => file.path === 'frontend/package.json').content).scripts.test, 'node --test');

  await fs.writeFile(path.join(checkout, 'AGENTS.md'), 'Preserve existing work.');
  job = {...job, request: {operation: 'repository_v1', action: 'create', instruction_digest: '', path: 'frontend/src/guarded.ts', content: 'guarded'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000010'});
  const deferred = requests.at(-1).body.result;
  assert.equal(deferred.error_code, 'instructions_changed');
  assert.equal(deferred.executed, false);
  await assert.rejects(fs.access(path.join(commandDirectory, 'src/guarded.ts')));
  job.request.instruction_digest = deferred.repository_instructions.digest;
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000011'});
  assert.equal(requests.at(-1).body.result.status, 'create');
  assert.equal(await fs.readFile(path.join(commandDirectory, 'src/guarded.ts'), 'utf8'), 'guarded');


  await assert.rejects(
    handlers.get("local-coding-info")({sender: contents, senderFrame: {...contents.mainFrame, routingId: 2}}),
    /Untrusted/,
  );
  await assert.rejects(
    handlers.get("local-coding-info")({sender: contents, senderFrame: {...contents.mainFrame, url: "https://other.example/"}}),
    /Untrusted/,
  );
});
