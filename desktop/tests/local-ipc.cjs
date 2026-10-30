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
  let statusFailure = 0;
  let completionFailure = 0;
  const monitorCallbacks = [];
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
      if (statusFailure && url.endsWith('/status')) return {ok: false, status: statusFailure};
      if (completionFailure && url.endsWith('/complete')) return {ok: false, status: completionFailure};
      let value = {status: "running"};
      if (url.endsWith("/auth/me")) value = {id: userId};
      else if (url.endsWith("/sessions/reconcile")) value = {active_workspace_ids: activeWorkspaceIds};
      else if (url.endsWith('/workspace')) value = {id:workspaceId,execution_kind:'local',status:'ready'};
      else if (url.endsWith("/claim")) value = job;
      else if (url.endsWith('/local-repositories')) value = {id: 'folder-connection', provider: 'local', git_status: 'none', default_branch: ''};
      return {ok: true, json: async () => value};
    },
    setTimeout, clearTimeout, setInterval: (callback, delay) => {
      monitorCallbacks.push(callback);
      return setInterval(callback, delay);
    }, clearInterval,
  }, {filename: file});
  await new Promise(resolve => setImmediate(resolve));
  for (const name of ["local-coding-info", "local-coding-connect", "local-coding-process", "local-coding-cancel", "local-coding-command-decision", "local-coding-clear-command-rules", "local-coding-runtime"]) {
    assert.equal(typeof handlers.get(name), "function", name);
    assert.ok(order.indexOf(name) < order.indexOf("window"), name + " registered too late");
  }
  const contents = windows[0].webContents;
  const event = {sender: contents, senderFrame: contents.mainFrame};
  const info = await handlers.get("local-coding-info")(event);
  assert.match(info.device_id, /^[a-f\d-]{36}$/);
  assert.deepEqual(Object.keys(info), ["device_id"]);
  const capabilities=await handlers.get("local-coding-info")(event, {token: "test-auth-token"});
  assert.equal(capabilities.worktree_support,true);assert.equal(capabilities.handoff_support,true);
  const authCalls = () => requests.filter(row => row.url.endsWith('/auth/me')).length;
  const reconcileCalls = () => requests.filter(row => row.url.endsWith('/sessions/reconcile')).length;
  const authBefore = authCalls(), reconcileBefore = reconcileCalls();
  await handlers.get("local-coding-info")(event, {token: "test-auth-token"});
  assert.equal(authCalls(), authBefore, "repeated status polling must reuse the verified session");
  assert.equal(reconcileCalls(), reconcileBefore, "reconciliation must be throttled");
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
  const runtimeArgs={token:'test-auth-token',workspace_id:workspaceId,conversation_id:'00000000-0000-4000-8000-000000000029'};
  let runtime=await handlers.get('local-coding-runtime')(event,{...runtimeArgs,action:'configure',origins:['http://127.0.0.1:8081'],share_images:false});
  assert.equal(runtime.browser.enabled,true);assert.equal(runtime.browser.share_images,false);assert.equal(runtime.browser.running,false);
  await assert.rejects(handlers.get('local-coding-runtime')(event,{...runtimeArgs,action:'configure',origins:['https://example.com:8081']}));
  await assert.rejects(handlers.get('local-coding-runtime')(event,{...runtimeArgs,workspace_id:'00000000-0000-4000-8000-000000000099',action:'status'}),/unavailable/);
  runtime=await handlers.get('local-coding-runtime')(event,{...runtimeArgs,action:'revoke'});assert.equal(runtime.browser.enabled,false);
  const artifactId='2026-10-30T23-40-12Z-cb296484.jpg';
  const artifactDir=path.join(checkout,'.sovren','artifacts',workspaceId);
  await fs.mkdir(path.join(artifactDir,'screenshots'),{recursive:true});
  await fs.writeFile(path.join(artifactDir,'screenshots',artifactId),Buffer.from([255,216,255,224,0,1]));
  const artifact={artifact_id:artifactId,sha256:'780806275d97563cce1485a1bd48f4398ca42c7d0cf279b63d00a4a67ab7cd43',created_at:'2026-10-30T23:40:12Z',url:'http://127.0.0.1:8081/',title:'Morrow',width:320,height:800,shared:false};
  await fs.writeFile(path.join(artifactDir,'index.json'),JSON.stringify({artifacts:[artifact]}));
  await fs.writeFile(path.join(artifactDir,'latest.json'),JSON.stringify(artifact));
  runtime=await handlers.get('local-coding-runtime')(event,{...runtimeArgs,action:'status'});
  assert.equal(runtime.artifacts[0].artifact_id,artifactId);
  const artifactView=await handlers.get('local-coding-runtime')(event,{...runtimeArgs,action:'artifact',artifact_id:artifactId});
  assert.match(artifactView.image_data,/^data:image\/jpeg;base64/);
  job={...job,request:{operation:'repository_v1',action:'browser_snapshot',instruction_digest:''}};
  await handlers.get('local-coding-process')(event,{token:'test-auth-token',operation_id:'00000000-0000-4000-8000-000000000032'});
  assert.equal(requests.at(-1).body.result.error_code,'browser_permission_required');assert.equal(requests.at(-1).body.result.executed,false);
  // Exercise a real managed shell job through compiled IPC, without a browser.
  job={...job,request:{operation:'repository_v1',action:'command_start',instruction_digest:'',command:'printf managed-job',timeout_seconds:600,task:'Run a job fixture',reason:'Check managed command IPC'}};
  const starting=handlers.get('local-coding-process')(event,{token:'test-auth-token',operation_id:'00000000-0000-4000-8000-000000000030'});
  let jobApproval;
  for(let i=0;i<100;i++){jobApproval=(await handlers.get('local-coding-info')(event,{token:'test-auth-token'})).approvals?.[0];if(jobApproval)break;await new Promise(resolve=>setTimeout(resolve,10));}
  assert.ok(jobApproval);assert.equal(jobApproval.reason,'Check managed command IPC');
  await handlers.get('local-coding-command-decision')(event,{token:'test-auth-token',request_id:jobApproval.id,decision:'once'});await starting;
  const managed=requests.at(-1).body.result;assert.ok(managed.job_id);assert.equal(managed.state,'running');
  job={...job,request:{operation:'repository_v1',action:'command_status',instruction_digest:'',job_id:managed.job_id,wait_seconds:2}};
  await handlers.get('local-coding-process')(event,{token:'test-auth-token',operation_id:'00000000-0000-4000-8000-000000000031'});
  assert.equal(requests.at(-1).body.result.exit_code,0);assert.equal(requests.at(-1).body.result.stdout,'managed-job');
  assert.equal(requests.at(-1).body.result.revision_before,requests.at(-1).body.result.revision_after);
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

  // Stub picker/consent responses; exercise compiled connection and setup
  // without launching or automating any native UI.
  const plain = path.join(temporary, 'ordinary-project');
  await fs.mkdir(plain); await fs.writeFile(path.join(plain, 'notes.txt'), 'keep ordinary files');
  electron.dialog.showOpenDialog = async () => ({canceled: false, filePaths: [plain]});
  electron.dialog.showMessageBox = async () => ({response: 1});
  await handlers.get('local-coding-connect')(event, {token: 'test-auth-token', project_id: '00000000-0000-4000-8000-000000000020', agent_slug: 'coder'});
  const connection = requests.at(-1).body;
  assert.equal(connection.git_status, 'none'); assert.equal(connection.commit, ''); assert.equal(connection.branch, '');
  await assert.rejects(fs.access(path.join(plain, '.git')));
  const plainWorkspace = '00000000-0000-4000-8000-000000000021';
  activeWorkspaceIds = [workspaceId, plainWorkspace];
  job = {workspace_id: plainWorkspace, conversation_id: 'plain-chat', grant_id: connection.grant_id, claim_token: 'plain-claim', request: {operation: 'initialize'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000022'});
  assert.equal(requests.at(-1).body.result.status, 'ready');
  assert.equal(requests.at(-1).body.result.git_status, 'none');
  assert.equal(await fs.readFile(path.join(plain, 'notes.txt'), 'utf8'), 'keep ordinary files');
  await assert.rejects(fs.access(path.join(plain, '.git')));
  job = {...job, request: {operation: 'handoff_check'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000026'});
  assert.equal(requests.at(-1).body.result.status, 'idle');
  assert.ok(JSON.parse(await fs.readFile(stateFile, 'utf8')).workspaces[plainWorkspace]);
  assert.equal(await fs.readFile(path.join(plain, 'notes.txt'), 'utf8'), 'keep ordinary files');
  job = {...job, request: {operation: 'repository_v1', action: 'search', instruction_digest: '', path: 'notes.txt', query: 'keep'}};
  await handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000023'});
  assert.equal(requests.at(-1).body.result.error_code, 'invalid_scope', JSON.stringify(requests.at(-1).body.result));
  assert.equal(requests.at(-1).body.result.executed, false);
  assert.equal(requests.at(-1).body.result.repository_instructions, undefined);
  job = {...job, request: {operation: 'command', command: 'printf fixture > relay-auth-marker.txt',
    task: 'Exercise relay interruption', reason: 'Verify a failed connection cannot execute an unapproved command'}};
  const interrupted = handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: '00000000-0000-4000-8000-000000000024'});
  for (let attempt = 0; attempt < 100; attempt++) {
    if ((await handlers.get('local-coding-info')(event, {token: 'test-auth-token'})).approvals?.length) break;
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  statusFailure = 503;
  monitorCallbacks.at(-1)();
  await assert.rejects(interrupted, /HTTP 503/);
  statusFailure = 0;
  assert.ok(requests.at(-1).url.endsWith('/complete'));
  assert.equal(requests.at(-1).body.result.execution_unknown, true);
  assert.match(requests.at(-1).body.result.error, /HTTP 503/);
  await assert.rejects(fs.access(path.join(plain, 'relay-auth-marker.txt')));
  const deniedOperation = '00000000-0000-4000-8000-000000000025';
  const unauthorized = handlers.get('local-coding-process')(event, {token: 'test-auth-token', operation_id: deniedOperation});
  for (let attempt = 0; attempt < 100; attempt++) {
    if ((await handlers.get('local-coding-info')(event, {token: 'test-auth-token'})).approvals?.length) break;
    await new Promise(resolve => setTimeout(resolve, 10));
  }
  statusFailure = completionFailure = 401;
  monitorCallbacks.at(-1)();
  await assert.rejects(unauthorized, /HTTP 401/);
  statusFailure = completionFailure = 0;
  assert.equal(requests.filter(row => row.url.endsWith(`/${deniedOperation}/claim`)).length, 1);
  assert.equal(requests.filter(row => row.url.endsWith(`/${deniedOperation}/complete`)).length, 2);
  await assert.rejects(fs.access(path.join(plain, 'relay-auth-marker.txt')));
});
