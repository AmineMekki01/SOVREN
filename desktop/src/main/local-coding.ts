/** Narrow IPC bridge; directory grants originate in a native folder picker. */
import { app, BrowserWindow, dialog, ipcMain, shell, type IpcMainInvokeEvent } from "electron";
import * as fs from "node:fs/promises";
import path from "node:path";
import { randomBytes, randomUUID, createHash } from "node:crypto";
import { CommandApprovals, type CommandDecision, type CommandRule } from "./command-approvals.js";
import { LocalFiles, repositoryMetadata, type Operation, commandCwd } from "./local-files.js";
import { ManagedJobs } from "./managed-jobs.js";
import { BrowserWorker } from "./browser/worker.js";
import { ArtifactStore } from "./artifacts.js";
import { workspaceOrigins } from "./browser/detect.js";
import { allowedURL } from "./browser/policy.js";
import {createGitWorktree} from './git-worktrees.js';

type Grant = {root: string; origin: string; user_id: string};
type State = {
  device_id: string; device_key: string; grants: Record<string, Grant>; command_rules?: CommandRule[];
  workspaces: Record<string, {grant_id: string}>;
};
const uuid = /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i;

export function registerLocalCoding(getWindow: () => BrowserWindow | null, serverUrl: string) {
  const server = new URL(serverUrl);
  if (server.protocol !== "https:" && !(server.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(server.hostname))) {
    throw new Error("Desktop coding requires HTTPS or a loopback development server.");
  }
  const stateFile = path.join(app.getPath("userData"), "local-coding", "state.json");
  let statePromise: Promise<State> | undefined;
  let processing = false;
  const jobs = new ManagedJobs();
  const browser = new BrowserWorker(path.join(app.getPath('userData'), 'local-coding', 'browser-cache'));
  const artifacts = new ArtifactStore(path.join(app.getPath('documents'), 'Sovren'));
  const runtimeKinds = new Set(['command_start', 'command_status', 'command_cancel', 'server_start', 'server_status', 'server_stop']);
  const controllers = new Set<AbortController>();
  const state = () => statePromise ||= (async () => {
    try {
      const current = JSON.parse(await fs.readFile(stateFile, "utf8")) as State;
      // Historical commands always ran at the grant root. Bind their saved
      // permissions there, never to newly supported subdirectories.
      for (const rule of current.command_rules || []) {
        const grant = current.grants[rule.grant_id];
        if (!rule.directory && grant?.user_id === rule.user_id) rule.directory = grant.root;
      }
      return current;
    }
    catch (e) {
      if ((e as NodeJS.ErrnoException).code !== "ENOENT") throw e;
      return {device_id: randomUUID(), device_key: randomBytes(32).toString("hex"), grants: {}, workspaces: {}};
    }
  })();
  async function save(value: State) {
    await fs.mkdir(path.dirname(stateFile), {recursive: true, mode: 0o700});
    const temporary = stateFile + "." + randomUUID();
    await fs.writeFile(temporary, JSON.stringify(value), {mode: 0o600, flag: "wx"});
    await fs.rename(temporary, stateFile);
  }
  const approvals = new CommandApprovals(
    () => cachedRules,
    async rule => { const current = await state(); current.command_rules = [...(current.command_rules || []).filter(existing => !(existing.grant_id === rule.grant_id && existing.user_id === rule.user_id && existing.directory === rule.directory && existing.kind === rule.kind && JSON.stringify(existing.value) === JSON.stringify(rule.value))), rule]; cachedRules = current.command_rules; await save(current); },
    () => getWindow()?.webContents.send("local-coding-approvals-changed"),
  );
  let cachedRules: CommandRule[] = [];
  let activeUser: string | undefined;
  const authCache = new Map<string, {user_id: string; expires: number}>();
  const AUTH_CACHE_MS = 30_000;
  const RECONCILE_MS = 30_000;
  let lastReconcile = 0;

  async function currentUser(token: string, fresh = false) {
    if (typeof token !== "string" || !token || token.length > 4000) throw new Error("Sign in again before using a local folder.");
    const key = createHash("sha256").update(token).digest("hex");
    const cached = authCache.get(key);
    if (!fresh && cached && cached.expires > Date.now()) return cached.user_id;
    const user = await remote(token, "/auth/me");
    if (authCache.size >= 16) authCache.clear();
    authCache.set(key, {user_id: user.id, expires: Date.now() + AUTH_CACHE_MS});
    return user.id;
  }

  function trusted(event: IpcMainInvokeEvent) {
    const win = getWindow();
    const frame = event.senderFrame;
    if (!win || !frame || event.sender.id !== win.webContents.id
        || frame.routingId !== event.sender.mainFrame.routingId || frame.processId !== event.sender.mainFrame.processId
        || new URL(frame.url).origin !== server.origin) throw new Error("Untrusted desktop coding request.");
    return win;
  }
  async function remote(token: string, route: string, body?: unknown) {
    if (typeof token !== "string" || !token || token.length > 4000) throw new Error("Sign in again before using a local folder.");
    const response = await fetch(server.origin + "/api" + route, {
      method: body === undefined ? "GET" : "POST", redirect: "error",
      headers: {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
      ...(body === undefined ? {} : {body: JSON.stringify(body)}),
      signal: AbortSignal.timeout(20_000),
    });
    if (!response.ok) throw new Error(`Desktop connection request failed (HTTP ${response.status}). Check your account and connection; do not blindly retry a command.`);
    return response.json();
  }

  async function reconcileSessions(token: string, userId: string, current: State) {
    if (activeUser && activeUser !== userId) {await jobs.close();for (const id of Object.keys(current.workspaces)) await browser.revoke(id);}
    activeUser = userId;
    const ids = Object.entries(current.workspaces).filter(([, workspace]) => {
      const grant = current.grants[workspace.grant_id];
      return grant?.origin === server.origin && grant.user_id === userId;
    }).map(([id]) => id);
    if (!ids.length) return;
    const response = await remote(token, "/coding/local/sessions/reconcile", {
      device_id: current.device_id, device_key: current.device_key, workspace_ids: ids,
    });
    if (!Array.isArray(response.active_workspace_ids)) throw new Error("Invalid local session reconciliation response.");
    const active = new Set(response.active_workspace_ids);
    let changed = false;
    for (const id of ids) {
      if (active.has(id)) jobs.touch(id);
      if (!active.has(id)) { await jobs.close(id); await browser.revoke(id); delete current.workspaces[id]; changed = true; }
    }
    // Release only capabilities/leases. Never remove the user's checkout or
    // generated changes as a side effect of deleting a conversation.
    if (changed) await save(current);
  }

  async function reconcileIfDue(token: string, userId: string, current: State) {
    // Session status polling must not reconcile every few seconds. A user
    // change still runs immediately so the previous account's jobs close.
    if (activeUser === userId && Date.now() - lastReconcile < RECONCILE_MS) return;
    lastReconcile = Date.now();
    await reconcileSessions(token, userId, current);
  }

  ipcMain.handle("local-coding-info", async (event, args?: {token?: string}) => {
    trusted(event);
    const current = await state();
    if (args?.token) {
      const userId = await currentUser(args.token);
      if (!processing) {
        processing = true;
        try { await reconcileIfDue(args.token, userId, current); }
        finally { processing = false; }
      }
      return {device_id: current.device_id, runtime_ui: true, command_approval_ui: true, worktree_support: true, handoff_support: true, approvals: approvals.list(userId)};
    }
    return {device_id: current.device_id};
  });
  ipcMain.handle("local-coding-command-decision", async (event, args: {token: string; request_id: string; decision: CommandDecision}) => {
    trusted(event);
    const user = {id: await currentUser(args.token, true)};
    const request = approvals.get(args.request_id, user.id);
    const current = await state();
    const status = await remote(args.token, `/coding/local/operations/${request.operation_id}/status`, {device_id: current.device_id, device_key: current.device_key});
    if (status.status !== "running") throw new Error("This operation is no longer waiting for approval.");
    await approvals.decide(args.request_id, user.id, args.decision);
    return {accepted: true};
  });
  ipcMain.handle("local-coding-clear-command-rules", async (event, args: {token: string; workspace_id: string}) => {
    trusted(event);
    const user = {id: await currentUser(args.token, true)};
    const current = await state();
    const workspace = current.workspaces[args.workspace_id];
    const grant = workspace && current.grants[workspace.grant_id];
    if (!grant || grant.user_id !== user.id || grant.origin !== server.origin) throw new Error("Local session is not authorized.");
    current.command_rules = (current.command_rules || []).filter(rule => rule.grant_id !== workspace.grant_id || rule.user_id !== user.id);
    cachedRules = current.command_rules;
    await save(current);
    return {cleared: true};
  });
  async function runtimeScope(token: string, workspaceId: string, conversationId: string, statusOnly = false) {
    if (!uuid.test(workspaceId) || !uuid.test(conversationId)) throw new Error('Invalid workspace.');
    const user = {id: await currentUser(token, !statusOnly)};
    const current = await state();
    if (statusOnly) await reconcileIfDue(token, user.id, current);
    else await reconcileSessions(token, user.id, current);
    const workspace = current.workspaces[workspaceId], grant = workspace && current.grants[workspace.grant_id];
    const actual = await remote(token, `/coding/conversations/${conversationId}/workspace`);
    if (!grant || grant.user_id !== user.id || grant.origin !== server.origin || actual.id !== workspaceId || actual.execution_kind !== 'local' || actual.status !== 'ready') throw new Error('Local workspace access is unavailable.');
    return {current, grant};
  }
  ipcMain.handle('local-coding-runtime', async (event, args: {token:string; workspace_id:string; conversation_id:string; action:string; origins?:string[]; share_images?:boolean; job_id?:string; artifact_id?:string}) => {
    trusted(event);
    const scope = await runtimeScope(args.token, args.workspace_id, args.conversation_id, args.action !== 'configure' && args.action !== 'revoke');
    if (args.action === 'status' && !browser.info(args.workspace_id).enabled) {
      browser.configure(args.workspace_id, [], false);
    }
    if (args.action === 'configure') {
      browser.configure(args.workspace_id, args.origins || [], args.share_images === true);
    } else if (args.action === 'revoke') {
      await browser.revoke(args.workspace_id);
    } else if (args.action === 'cancel_job') {
      if (!args.job_id || !uuid.test(args.job_id)) throw new Error('Invalid job ID.');
      await jobs.cancel(args.workspace_id, args.job_id);
    } else if (args.action === 'capture') {
      const latest = await artifacts.latest(args.workspace_id);
      if (latest) return await artifacts.read(args.workspace_id, latest.artifact_id);
      return {image_data: await browser.capture(args.workspace_id)};
    } else if (args.action === 'artifact') {
      if (!args.artifact_id) throw new Error('Choose an artifact.');
      return await artifacts.read(args.workspace_id, args.artifact_id);
    } else if (args.action === 'reveal_artifact') {
      if (!args.artifact_id) throw new Error('Choose an artifact.');
      shell.showItemInFolder(await artifacts.pathFor(args.workspace_id, args.artifact_id));
      return {revealed: true};
    } else if (args.action === 'reveal_session') {
      const failure = await shell.openPath(artifacts.sessionPathFor(args.workspace_id));
      if (failure) throw new Error(failure);
      return {revealed: true};
    } else if (args.action === 'install') {
      await browser.install();
    } else if (args.action !== 'status') throw new Error('Unsupported runtime action.');
    return {
      browser: {...browser.info(args.workspace_id), installed: await browser.available()},
      jobs: jobs.list(args.workspace_id),
      artifacts: await artifacts.list(args.workspace_id),
      detected_origins: await workspaceOrigins(scope.grant.root),
    };
  });
  ipcMain.handle("local-coding-cancel", event => {
    trusted(event);
    for (const controller of controllers) controller.abort();
  });
  ipcMain.handle("local-coding-connect", async (event, args: {token: string; project_id: string; agent_slug: string; worktree_from?:string}) => {
    const win = trusted(event);
    if (processing) throw new Error("Finish or stop the active local operation before connecting another folder.");
    if (!uuid.test(args.project_id) || typeof args.agent_slug !== "string" || args.agent_slug.length > 100) throw new Error("Invalid project or Coding Agent.");
    processing = true;
    try {
      const user = {id: await currentUser(args.token, true)};
      const current = await state();
      let root:string;
      if(args.worktree_from){
        if(!uuid.test(args.worktree_from))throw new Error('Invalid source repository.');
        const source=await remote(args.token,`/coding/local-repositories/${args.worktree_from}/worktree-source`);
        const grant=current.grants[source.grant_id];
        if(!grant||grant.user_id!==user.id||grant.origin!==server.origin)throw new Error('Connect this repository from the current desktop before creating a worktree.');
        const confirmed=await dialog.showMessageBox(win,{type:'question',title:'Create isolated Git worktree?',message:'Create and connect a separate checkout for a parallel coding session?',detail:grant.root+'\n\nThe new checkout starts from HEAD, the latest committed snapshot. Existing uncommitted changes stay in the original folder. Sovren stores the new checkout in its application data folder. It shares Git history but has separate working files. No commit, push or Git initialization is performed. You allow Sovren to read and edit this new checkout. Requested code and tool output are sent to your Sovren server and configured model. Terminal commands still use approvals in chat.',buttons:['Cancel','Create isolated worktree'],defaultId:0,cancelId:0,noLink:true});
        if(confirmed.response!==1)return null;
        root=(await createGitWorktree(grant.root,path.join(app.getPath('userData'),'local-coding','worktrees'))).root;
      }else{
        const picked = await dialog.showOpenDialog(win, {title: "Connect project folder", properties: ["openDirectory"]});
        if (picked.canceled || !picked.filePaths[0]) return null;
        root = await fs.realpath(picked.filePaths[0]);
      }
      const metadata = await repositoryMetadata(root);
      const consent = args.worktree_from ? {response: 1} : await dialog.showMessageBox(win, {
        type: "question", title: "Allow project folder access?",
        message: "Allow Sovren to read and edit this folder?",
        detail: root + "\n\nEdits happen directly in this folder, including existing files. Git is optional and will not be initialized by connecting. Requested code and tool output are sent to your Sovren server and configured model. Terminal commands use the approvals shown in chat; saved permissions can allow matching commands. Commands run with your computer account permissions. This replaces earlier Sovren local connections for this folder.",
        buttons: ["Cancel", "Allow folder"], defaultId: 0, cancelId: 0, noLink: true,
      });
      if (consent.response !== 1) return null;
      const grantId = randomUUID();
      const result = await remote(args.token, `/coding/projects/${args.project_id}/local-repositories`, {
        agent_slug: args.agent_slug, ...metadata, grant_id: grantId,
        device_id: current.device_id, device_key: current.device_key,
      });
      // Reconnecting an existing checkout revokes its old local capability.
      for (const [id, grant] of Object.entries(current.grants)) {
        if (grant.root === root) {
          delete current.grants[id];
          for (const [workspaceId, workspace] of Object.entries(current.workspaces)) {
            if (workspace.grant_id === id) {await jobs.close(workspaceId);await browser.revoke(workspaceId);delete current.workspaces[workspaceId];}
          }
        }
      }
      current.grants[grantId] = {root, origin: server.origin, user_id: user.id};
      await save(current);
      return result;
    } finally { processing = false; }
  });

  ipcMain.handle("local-coding-process", async (event, args: {token: string; operation_id: string}) => {
    const win = trusted(event);
    if (!uuid.test(args.operation_id)) throw new Error("Invalid local operation.");
    if (processing) return {busy: true};
    processing = true;
    const controller = new AbortController();
    controllers.add(controller);
    let monitor: NodeJS.Timeout | undefined;
    let monitoring = true;
    let monitorFailure: string | undefined;
    try {
      const user = {id: await currentUser(args.token, true)};
      const current = await state();
      cachedRules = current.command_rules || [];
      await reconcileSessions(args.token, user.id, current);
      const proof = {device_id: current.device_id, device_key: current.device_key};
      const job = await remote(args.token, `/coding/local/operations/${args.operation_id}/claim`, proof);
      const grant = current.grants[job.grant_id];
      let result: Record<string, unknown>;
      if (!grant || grant.origin !== server.origin || grant.user_id !== user.id || !uuid.test(job.workspace_id)) {
        result = {error: "This local folder is not authorized for the current desktop account. Reconnect it using Add repository."};
      } else {
        let checking = false;
        monitor = setInterval(() => {
          if (checking || !monitoring) return;
          checking = true;
          void remote(args.token, `/coding/local/operations/${args.operation_id}/status`, proof)
            .then(status => { if (monitoring && status.status !== "running") controller.abort(); else if (monitoring) jobs.touch(job.workspace_id); })
            .catch(error => {
              if (!monitoring) return;
              monitorFailure = (error as Error).message;
              controller.abort();
            }).finally(() => {checking = false;});
        }, 1000);
        try {
          const operation = job.request as Operation;
          if (operation.operation === "initialize") {
            const conflict = Object.entries(current.workspaces).some(([id, workspace]) =>
              id !== job.workspace_id && current.grants[workspace.grant_id]?.root === grant.root);
            if (conflict) throw new Error("This checkout already has an active coding session. Close it before starting another.");
          } else if (current.workspaces[job.workspace_id]?.grant_id !== job.grant_id) {
            throw new Error("Local session is not initialized. Start a new coding session.");
          }
          if(operation.operation==='handoff_check'){
            if(jobs.active(job.workspace_id).length)throw new Error('Finish or stop managed commands and development servers before handing off this workspace.');
            await browser.revoke(job.workspace_id);
            result={status:'idle',local_files_retained:true};
          } else if (operation.operation === "close") {
            await jobs.close(job.workspace_id);await browser.revoke(job.workspace_id);
            delete current.workspaces[job.workspace_id];
            await save(current);
            result = {status: "closed", local_files_retained: true};
          } else {
            const files = new LocalFiles(grant.root, path.join(path.dirname(stateFile), "workspaces", job.workspace_id, "baseline.json"));
            let approvalSource = "";
            const approve = async (command: string, directory: string) => {
              const decision = await approvals.request({
                user_id: user.id, grant_id: job.grant_id, workspace_id: job.workspace_id,
                conversation_id: job.conversation_id, operation_id: args.operation_id,
                command, directory, task: operation.task || "Run terminal command",
                reason: operation.reason || "No explanation was supplied for this older request.",
              }, controller.signal);
              approvalSource = decision.source;
              return decision.approved;
            };
            const inner = operation.operation === 'repository_v1' ? {...operation, operation: operation.action!} : operation;
            const runtime = runtimeKinds.has(inner.operation) || inner.operation.startsWith('browser_');
            if (runtime) {
              const scope = commandCwd({...inner, path: ''});
              const rules = async () => files.operate({operation:'repository_v1',action:'instructions',path:scope,instruction_digest:''}, approve, controller.signal);
              const envelope = (await rules()).repository_instructions as {complete:boolean;digest:string;files:unknown[]};
              if (!envelope.complete || (envelope.digest !== operation.instruction_digest && (envelope.files.length || operation.instruction_digest))) {
                result = {error:'Read current repository instructions before running runtime actions.',error_code:envelope.complete?'instructions_changed':'instructions_incomplete',executed:false,repository_instructions:envelope};
              } else {
                const approved = async (command:string,directory:string) => {
                  if (!await approve(command,directory)) return false;
                  const latest = (await rules()).repository_instructions as {complete:boolean;digest:string};
                  if (!latest.complete || latest.digest !== envelope.digest) throw new Error('Repository instructions changed while awaiting approval. Read them and retry.');
                  return true;
                };
                if (inner.operation === 'command_start' || inner.operation === 'server_start') {
                  if (inner.operation === 'server_start') {
                    try { browser.addOrigins(job.workspace_id, [new URL(inner.url || '').origin]); } catch {}
                    allowedURL(inner.url || '', browser.info(job.workspace_id).origins || []);
                  }
                  result = await jobs.start(job.workspace_id, files, grant.root, inner, approved, controller.signal);
                } else if (inner.operation === 'command_status' || inner.operation === 'server_status') result = await jobs.status(job.workspace_id, inner.job_id || '', inner.wait_seconds);
                else if (inner.operation === 'command_cancel' || inner.operation === 'server_stop') result = await jobs.cancel(job.workspace_id, inner.job_id || '');
                else {
                  const before = await files.review(false).then(value => value.revision).catch(() => undefined);
                  try {
                    if (inner.operation !== 'browser_close' && !browser.info(job.workspace_id).enabled) browser.configure(job.workspace_id, [], false);
                    if (inner.operation !== 'browser_close' && !await browser.available()) result = {error:'Download the managed browser using the workspace panel before testing. Continue independent source work and command checks.',error_code:'browser_unavailable',executed:false};
                    else {
                      if (inner.operation === 'browser_open' && browser.info(job.workspace_id).enabled) {
                        const requested = new URL(inner.url || '');
                        const detected = await workspaceOrigins(grant.root);
                        browser.addOrigins(job.workspace_id, detected.filter(value => new URL(value).port === requested.port));
                      }
                      result = await browser.operate(job.workspace_id, inner, controller.signal, before);
                    }
                  }
                  catch (error) {result = {error:(error as Error).message,error_code:'browser_action_failed',...(inner.operation === 'browser_assert'?{exit_code:1}:{})};}
                  const after = await files.review(false).then(value => value.revision).catch(() => undefined);
                  result = {...result,revision_before:before,revision_after:after};
                }
                result = {...result, repository_instructions:envelope};
                if (inner.operation === 'browser_screenshot' && !result.error && typeof result.screenshot_sha256 === 'string') {
                  try {
                    const bytes = await browser.latestScreenshot(job.workspace_id);
                    const viewport = result.viewport as {width?: number; height?: number} | undefined;
                    const artifact = await artifacts.saveScreenshot(job.workspace_id, grant.root, bytes, {
                      url: typeof result.url === 'string' ? result.url : '',
                      title: typeof result.title === 'string' ? result.title : '',
                      width: viewport?.width,
                      height: viewport?.height,
                      conversationId: job.conversation_id,
                      shared: browser.info(job.workspace_id).share_images === true,
                    });
                    result = {...result, artifact_id: artifact.artifact_id, artifact_sha256: artifact.sha256, artifact_shared: artifact.shared};
                  } catch (error) {
                    result = {...result, artifact_error: (error as Error).message.slice(0, 500)};
                  }
                }
              }
            } else {
              if (jobs.active(job.workspace_id, 'command').length && ['write','create','patch','delete','command','command_in_directory'].includes(inner.operation)) throw new Error('A managed command is still running. Poll or cancel its job before editing or starting another command.');
              result = await files.operate(operation, approve, controller.signal);
            }
            if (operation.operation === "command" || operation.operation === 'command_in_directory'
              || (operation.operation === 'repository_v1' && ['command', 'command_in_directory'].includes(operation.action || '') && approvalSource)) result.approval_source = approvalSource;
            if (approvalSource) result.approval_source = approvalSource;
            if (operation.operation === "initialize") {
              current.workspaces[job.workspace_id] = {grant_id: job.grant_id};
              await save(current);
            }
          }
        } catch (e) {
          result = {error: (e as Error).message.replaceAll(grant.root, "[repository]").slice(0, 1000)};
        }
      }
      monitoring = false;
      if (monitor) clearInterval(monitor);
      if (Buffer.byteLength(JSON.stringify(result)) > 550_000) {
        result = {error: "Local result exceeds the response limit. Inspect fewer files or narrower output before continuing."};
      }
      if (controller.signal.aborted) result = {
        ...result,
        error: monitorFailure || "Local operation interrupted. Inspect the workspace before retrying; execution outcome may be unknown.",
        execution_unknown: true,
      };
      const completion = {...proof, claim_token: job.claim_token, result};
      try { await remote(args.token, `/coding/local/operations/${args.operation_id}/complete`, completion); }
      catch { await remote(args.token, `/coding/local/operations/${args.operation_id}/complete`, completion); }
      if (monitorFailure) throw new Error(monitorFailure);
      return controller.signal.aborted ? {cancelled: true} : {completed: true};
    } finally {
      monitoring = false;
      if (monitor) clearInterval(monitor);
      controllers.delete(controller);
      processing = false;
    }
  });
  app.on("before-quit", () => { for (const controller of controllers) controller.abort(); void jobs.close().catch(() => {}); void browser.shutdown().catch(() => {}); });
}
