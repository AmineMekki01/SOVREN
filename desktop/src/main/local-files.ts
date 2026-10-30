import { constants } from "node:fs";
import * as fs from "node:fs/promises";
import path from "node:path";
import { createHash, randomUUID } from "node:crypto";
import { execFile, spawn } from "node:child_process";
import { promisify } from "node:util";
import { contextualDiff } from './review-diff';
import { toolingFiles } from './tooling-files';
import {discover, scopedPath, repositoryInstructions} from './repository-context';

const exec = promisify(execFile);
const LIMIT = 128_000;
const MAX_FILE = 5_000_000;
const ignored = new Set([".git", ".sovren", "node_modules", ".venv", "__pycache__", ".pytest_cache", "dist", "build", ".ssh", ".aws"]);
const hash = (value: Buffer | string) => createHash("sha256").update(value).digest("hex");
const missingFile = (name: string) => ({error: 'File does not exist: ' + name + '. Use operation=create to add a new file; a prior read is not required.', error_code: 'file_not_found', path: name, next_operation: 'create'});
const existingFile = (name: string) => ({error: 'File already exists: ' + name + '. Read it and use write with the returned SHA256 to edit it.', error_code: 'file_exists', path: name, next_operation: 'read'});
const changedFile = (name: string) => ({error: 'File changed while editing: ' + name + '. Read its current content and SHA256 before retrying.', error_code: 'file_changed', path: name, next_operation: 'read'});
export type Operation = {
  operation: string; task?: string; reason?: string; path?: string; query?: string; content?: string;
  expected_sha256?: string; command?: string; cwd?: string; start_line?: number;
  old_text?: string; new_text?: string;
  line_count?: number; timeout_seconds?: number;
  glob?: string; cursor?: string; page_size?: number;
  action?: string; instruction_digest?: string;
  job_id?: string; wait_seconds?: number;
  url?: string; selector?: string; value?: string; assertion?: string; width?: number; height?: number;
};
type Snapshot = Record<string, { content: string; mode: string }>;
type ApproveCommand = (command: string, directory: string) => Promise<boolean>;

export function commandCwd(body: Operation): string {
  const normalize = (value: string) => {
    if (typeof value !== 'string' || value.length > 1000 || /[\x00-\x1f\x7f]/.test(value)) throw new Error('cwd must be a repository-relative directory of up to 1000 characters.');
    const portable = value.replaceAll('\\', '/'), parts = portable.split('/');
    if (portable.startsWith('/') || /^[a-zA-Z]:/.test(portable) || parts.some(p => ['..', '.git', '.sovren', '.ssh', '.aws'].includes(p))) throw new Error('cwd must stay inside the repository, outside private directories.');
    return parts.filter(p => p && p !== '.').join('/') || '.';
  };
  if (body.operation === 'command_in_directory' && (!body.cwd || body.cwd === '.')) throw new Error('This command requires explicit cwd support. Update the desktop and retry.');
  let cwd = normalize(body.cwd ?? '.');
  if (body.path) {
    const alias = normalize(body.path);
    if (cwd !== '.' && cwd !== alias) throw new Error('Conflicting command directories; use cwd only.');
    cwd = alias;
  }
  return cwd;
}

export async function commandDirectory(root: string, cwd: string): Promise<string> {
  if (await fs.realpath(root) !== root || (await fs.lstat(root)).isSymbolicLink()) throw new Error('Repository folder changed. Reconnect it.');
  let directory = root;
  for (const piece of cwd === '.' ? [] : cwd.split('/')) {
    directory = path.join(directory, piece);
    let stat;
    try { stat = await fs.lstat(directory); }
    catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
      throw new Error('Command directory does not exist: ' + cwd);
    }
    if (stat.isSymbolicLink() || !stat.isDirectory()) throw new Error('Command cwd must be an existing directory without symlinks: ' + cwd);
  }
  if (directory !== root && !directory.startsWith(root + path.sep)) throw new Error('Command cwd is outside the repository.');
  return directory;
}

export function allowedName(name: string): boolean {
  const parts = name.split(/[\\/]/);
  return !!name && !path.isAbsolute(name) && !parts.some(p =>
    p === ".." || ignored.has(p) || p === ".env" || (p.startsWith(".env.") && ![".env.example", ".env.sample", ".env.template"].includes(p))
    || /^id_(rsa|ed25519)(\.pub)?$/.test(p) || /\.(pem|key)$/i.test(p));
}

export async function git(root: string, args: string[]) {
  const result = await exec("git", ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-C", root, ...args], {
    timeout: 10_000, maxBuffer: 4_000_000, env: {...process.env, GIT_TERMINAL_PROMPT: "0"},
  });
  return result.stdout;
}

/** Read selected-root Git state without initialization or parent-repository discovery. */
export async function repositoryMetadata(root: string) {
  if (await fs.realpath(root) !== root || !(await fs.lstat(root)).isDirectory()) throw new Error('Project folder changed. Choose the folder again.');
  // Do not discover or grant an enclosing repository when the user selected
  // an ordinary subfolder. The selected folder remains the access boundary.
  try { await fs.lstat(path.join(root, '.git')); }
  catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw new Error('Cannot inspect this folder’s Git metadata. Check its permissions.');
    return {name: path.basename(root), git_status: 'none' as const, branch: '', commit: ''};
  }
  try {
    const top = (await git(root, ['rev-parse', '--show-toplevel'])).trim();
    if (await fs.realpath(top) !== root) throw new Error('Git metadata points to another project folder.');
    let commit = '', branch = '';
    try { commit = (await git(root, ['rev-parse', '--verify', '--quiet', 'HEAD'])).trim(); }
    catch (error) { if ((error as {code?: number}).code !== 1) throw error; }
    if (commit && !/^[a-f\d]{40,64}$/i.test(commit)) throw new Error('Invalid Git revision.');
    try { branch = (await git(root, ['symbolic-ref', '--quiet', '--short', 'HEAD'])).trim(); }
    catch (error) { if ((error as {code?: number}).code !== 1 || !commit) throw error; branch = 'HEAD'; }
    if (!branch || branch.length > 200) throw new Error('Invalid Git branch.');
    return {name: path.basename(root), git_status: commit ? 'ready' as const : 'unborn' as const, branch, commit};
  } catch {
    throw new Error('This folder contains Git metadata that could not be read. Check its permissions or repair the repository, then reconnect. Existing files have not been changed.');
  }
}

export class LocalFiles {
  constructor(readonly root: string, readonly baselineFile: string) {}

  async resolve(name: string, creating = false): Promise<string> {
    if (!allowedName(name)) throw new Error("Path is unavailable or outside the authorized repository.");
    if (await fs.realpath(this.root) !== this.root || (await fs.lstat(this.root)).isSymbolicLink()) throw new Error("Repository folder changed. Reconnect it.");
    const pieces = name.split(/[\\/]/).filter(p => p && p !== ".");
    let current = this.root;
    for (let index = 0; index < pieces.length; index++) {
      current = path.join(current, pieces[index]);
      try {
        const stat = await fs.lstat(current);
        if (stat.isSymbolicLink() || (stat.isFile() && stat.nlink > 1)) throw new Error("Symlinks and hard-linked files are unavailable.");
        if (!stat.isFile() && !stat.isDirectory()) throw new Error("Special files are unavailable.");
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
        if (!creating) throw error;
        if (index < pieces.length - 1) await fs.mkdir(current);
      }
    }
    if (!current.startsWith(this.root + path.sep)) throw new Error("Select a file inside the repository.");
    return current;
  }

  async readFile(name: string): Promise<Buffer> {
    const target = await this.resolve(name);
    const handle = await fs.open(target, constants.O_RDONLY | constants.O_NOFOLLOW);
    try {
      const stat = await handle.stat();
      if (!stat.isFile() || stat.nlink > 1 || stat.size > MAX_FILE) throw new Error("File is unavailable or exceeds 5 MB.");
      return await handle.readFile();
    } finally { await handle.close(); }
  }

  async names() {
    const metadata = await repositoryMetadata(this.root);
    let location: string[] = [];
    if (metadata.git_status === 'none') {
      // Reuse Git's ignore semantics without creating .git in the selected
      // folder. This private, empty index tracks nothing and makes no commits.
      const visibility = path.join(path.dirname(this.baselineFile), 'visibility.git');
      await fs.mkdir(path.dirname(visibility), {recursive: true, mode: 0o700});
      try { await fs.access(path.join(visibility, 'HEAD')); }
      catch { await git(this.root, ['init', '--bare', '--template=', visibility]); }
      location = ['--git-dir=' + visibility, '--work-tree=' + this.root];
    }
    const names = (await git(this.root, [...location, "ls-files", "--cached", "--others", "--exclude-standard", "-z"])).split("\0").filter(allowedName);
    if (names.length > 10_000) throw new Error("Repository exceeds the 10,000-file local workspace limit.");
    return [...new Set(names)].sort();
  }

  async snapshot(extra: string[] = []): Promise<Snapshot> {
  const result: Snapshot = Object.create(null);
    let bytes = 0;
    for (const name of [...new Set([...(await this.names()), ...extra])].sort()) {
      if (!allowedName(name)) continue;
      try {
        const content = await this.readFile(name);
        bytes += content.length;
        if (bytes > 64_000_000) throw new Error("Repository exceeds the 64 MB local review limit.");
        const stat = await fs.stat(await this.resolve(name));
        result[name] = {content: content.toString("base64"), mode: stat.mode & 0o111 ? "100755" : "100644"};
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
      }
    }
    return result;
  }

  async initialize() {
    const metadata = await repositoryMetadata(this.root);
    await fs.mkdir(path.dirname(this.baselineFile), {recursive: true, mode: 0o700});
    try {
      await fs.access(this.baselineFile);
    } catch {
      await fs.writeFile(this.baselineFile, JSON.stringify(await this.snapshot()), {mode: 0o600, flag: "wx"});
    }
    return {status: "ready", ...metadata};
  }

  async review(includeDiff = true) {
    const before: Snapshot = JSON.parse(await fs.readFile(this.baselineFile, "utf8"));
    const touched: string[] = JSON.parse(await fs.readFile(this.baselineFile + ".touched", "utf8").catch(() => "[]"));
    const after = await this.snapshot([...Object.keys(before), ...touched]);
    const files: {path: string; status: string; binary: boolean; mode: string}[] = [];
    const digest = createHash("sha256");
    let diff = "";
    let truncated = false;
    for (const name of [...new Set([...Object.keys(before), ...Object.keys(after)])].sort()) {
      const old = before[name], current = after[name];
      if (old?.content === current?.content && old?.mode === current?.mode) continue;
      const a = Buffer.from(old?.content || "", "base64"), b = Buffer.from(current?.content || "", "base64");
      const binary = a.includes(0) || b.includes(0);
      files.push({path: name, status: !old ? "added" : !current ? "deleted" : "modified", binary, mode: current?.mode || old.mode});
      digest.update(name + "\0" + (current?.mode || "deleted") + "\0" + (current?.content || ""));
      if (includeDiff && !binary) {
        if (diff.length >= LIMIT) truncated = true;
        else {
          const patch = await contextualDiff(path.dirname(this.baselineFile), name, old ? a : null, current ? b : null,
            old?.mode || '100644', current?.mode || '100644', LIMIT - diff.length);
          diff += patch.diff;
          truncated ||= patch.truncated;
        }
      }
    }
    return {revision: digest.digest("hex"), files, diff: diff.slice(0, LIMIT), truncated};
  }

  async operate(body: Operation, approve: ApproveCommand, signal?: AbortSignal): Promise<Record<string, unknown>> {
    const result = await this.perform(body, approve, signal);
    try { return {...result, ...await repositoryMetadata(this.root)}; }
    catch { return {...result, git_metadata_error: 'Git status could not be refreshed. Inspect the folder before using version-control commands.'}; }
  }

  private async perform(body: Operation, approve: ApproveCommand, signal?: AbortSignal): Promise<Record<string, unknown>> {
    if (body.operation === 'repository_v1') {
      const action = body.action;
      if (!action || !['list', 'search', 'read', 'instructions', 'tooling', 'create', 'patch', 'write', 'delete', 'command', 'command_in_directory'].includes(action)
        || typeof body.instruction_digest !== 'string') throw new Error('Repository instruction protocol unavailable. Update the desktop/backend and retry.');
      const inner = {...body, operation: action};
      const scope = ['command', 'command_in_directory', 'tooling'].includes(action) ? commandCwd(inner)
        : ['read', 'create', 'patch', 'write', 'delete'].includes(action) ? path.posix.dirname(scopedPath(body.path)) : scopedPath(body.path);
      if (['list', 'search', 'instructions'].includes(action)) {
        try { await commandDirectory(this.root, scope); }
        catch {
          return {error: 'Discovery path must be an existing directory without symlinks, not a file. To search one file, use its parent directory as path and its filename as glob.',
            error_code: 'invalid_scope', executed: false, path: scope,
            suggested_arguments: {path: path.posix.dirname(scope), glob: path.posix.basename(scope)}};
        }
      }
      const visible = new Set(await this.names());
      const loadInstructions = () => repositoryInstructions(scope, async name => {
        try {
          const target = await this.resolve(name);
          if (!visible.has(name)) throw new Error('Instructions are excluded by repository visibility rules.');
          if ((await fs.stat(target)).size > 16_000) return Buffer.alloc(16_001);
          return await this.readFile(name);
        } catch (error) { if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null; throw error; }
      });
      const instructions = await loadInstructions();
      const protectedAction = ['create', 'patch', 'write', 'delete', 'command', 'command_in_directory'].includes(action);
      if (protectedAction && (!instructions.complete || (instructions.digest !== body.instruction_digest && (instructions.files.length || body.instruction_digest)))) {
        return {error: instructions.complete ? 'Applicable repository instructions are new or changed. Read the returned root-to-directory AGENTS.md rules, then retry this action.' : 'Applicable repository instructions are incomplete. Resolve the reported issues before editing or running commands.',
          error_code: instructions.complete ? 'instructions_changed' : 'instructions_incomplete', executed: false, repository_instructions: instructions};
      }
      if (action === 'instructions') return {repository_instructions: instructions};
      let currentInstructions = instructions;
      try {
        const result = await this.perform(inner, async (command, directory) => {
          if (!await approve(command, directory)) return false;
          // Approval can be open while the user edits AGENTS.md. Recheck
          // before starting a process, including when a saved rule matched.
          currentInstructions = await loadInstructions();
          if (!currentInstructions.complete || currentInstructions.digest !== instructions.digest) throw new Error('Repository instructions changed while awaiting command approval. Read the updated rules and retry.');
          return true;
        }, signal);
        return {...result, repository_instructions: instructions};
      } catch (error) {
        const instructionChanged = currentInstructions.digest !== instructions.digest;
        return {error: (error as Error).message, repository_instructions: currentInstructions,
          ...(instructionChanged ? {error_code: 'instructions_changed', executed: false}
            : ['command', 'command_in_directory'].includes(action) ? {execution_unknown: true} : {})};
      }
    }
    if (body.operation === "initialize") return this.initialize();
    if (body.operation === "review") return this.review();
    if (body.operation === 'tooling') {
      const cwd = commandCwd(body);
      await commandDirectory(this.root, cwd);
      return toolingFiles(cwd, name => this.resolve(name), name => this.readFile(name), new Set(await this.names()));
    }
    if (body.operation === 'list' || body.operation === 'search') {
      const scope = scopedPath(body.path);
      await commandDirectory(this.root, scope);
      return discover(body, await this.names(), async name => fs.stat(await this.resolve(name)), name => this.readFile(name));
    }
    if (body.operation === "read") {
      const name = body.path || '';
      let raw: Buffer;
      try {
        const target = await this.resolve(name);
        if (!(await fs.stat(target)).isFile()) return {error: 'Path is not a file: ' + name, error_code: 'not_a_file', path: name};
        const normalized = name.replaceAll('\\', '/').split('/').filter(piece => piece && piece !== '.').join('/');
        if (!(await this.names()).includes(normalized)) return {error: 'Existing file is excluded by Git ignore rules: ' + name + '. Do not change ignore rules to bypass this restriction.', error_code: 'file_ignored', path: name};
        raw = await this.readFile(name);
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code === 'ENOENT') return missingFile(name);
        throw error;
      }
      const lines = new TextDecoder("utf-8", {fatal: true}).decode(raw).split("\n");
      const start = Math.max(1, body.start_line || 1), count = Math.min(500, Math.max(1, body.line_count || 200));
      const selected = lines.slice(start - 1, start - 1 + count).map((line, i) => `${start + i}: ${line}`).join("\n");
      return {content: selected.slice(0, LIMIT), sha256: hash(raw), total_lines: lines.length, truncated: selected.length > LIMIT};
    }
    if (['create', 'patch', 'write', 'delete'].includes(body.operation)) {
      const name = body.path || "";
      let original: Buffer | null = null;
      try { original = await this.readFile(name); }
      catch (error) { if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error; }
      if (body.operation === 'create' && original !== null) return existingFile(name);
      if (body.operation !== 'create') {
        if (original === null && (body.operation !== 'write' || body.expected_sha256 !== 'new')) return missingFile(name);
        if (original !== null && body.expected_sha256 === 'new') return existingFile(name);
        if ((original ? hash(original) : 'new') !== body.expected_sha256) throw new Error('File changed or its current SHA256 was not supplied. Read the existing file and use its returned SHA256 before editing.');
      }
      let updatedHash: string | null = null;
      if (body.operation !== 'delete') {
        let content = Buffer.from(body.content || '');
        if (body.operation === 'patch') {
          const oldText = body.old_text ?? '', newText = body.new_text ?? '';
          if (!oldText || Buffer.byteLength(oldText) > 64_000 || Buffer.byteLength(newText) > 64_000) return {error: 'Patch requires nonempty old_text and old_text/new_text of up to 64 KB each.', error_code: 'invalid_patch', path: name};
          if (oldText === newText) return {error: 'Patch would not change the file.', error_code: 'patch_no_change', path: name};
          const source = new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(original!);
          if (source.includes('\0')) throw new Error('Patch supports UTF-8 text files without NUL bytes.');
          const first = source.indexOf(oldText);
          if (first < 0 || source.indexOf(oldText, first + 1) !== -1) return {error: first < 0 ? 'Patch text was not found. Read the current file and use exact text.' : 'Patch text matches more than once. Include more surrounding text to identify one occurrence.', error_code: first < 0 ? 'patch_not_found' : 'patch_ambiguous', path: name, next_operation: 'read'};
          content = Buffer.from(source.slice(0, first) + newText + source.slice(first + oldText.length));
        }
        const limit = body.operation === 'patch' ? MAX_FILE : 256_000;
        if (content.length > limit) throw new Error(body.operation === 'patch' ? 'Patched file exceeds 5 MB.' : 'Edit exceeds 256 KB.');
        const target = await this.resolve(name, true);
        const temporary = path.join(path.dirname(target), ".sovren-" + randomUUID());
        try {
          const mode = original ? (await fs.stat(target)).mode & 0o777 : 0o644;
          await fs.writeFile(temporary, content, {flag: "wx", mode});
          await this.resolve(name, true);
          // Linking the complete temporary file is atomic and never replaces
          // a target created by the user between our inspection and this step.
          if (original === null) {
            try { await fs.link(temporary, target); }
            catch (error) {
              if ((error as NodeJS.ErrnoException).code === 'EEXIST') return existingFile(name);
              throw error;
            }
          } else {
            // The file may change while the complete replacement is prepared.
            // Recheck after the async work instead of applying an old read.
            let latest: Buffer;
            try { latest = await this.readFile(name); }
            catch (error) {
              if ((error as NodeJS.ErrnoException).code === 'ENOENT') return changedFile(name);
              throw error;
            }
            if (hash(latest) !== hash(original)) return changedFile(name);
            await fs.rename(temporary, target);
          }
          updatedHash = hash(content);
        } finally { await fs.unlink(temporary).catch(() => {}); }
      } else await fs.unlink(await this.resolve(name));
      const touched = JSON.parse(await fs.readFile(this.baselineFile + ".touched", "utf8").catch(() => "[]")) as string[];
      await fs.writeFile(this.baselineFile + ".touched", JSON.stringify([...new Set([...touched, name])]), {mode: 0o600});
      return {path: name, status: body.operation, sha256: updatedHash};
    }
    if (body.operation === "command" || body.operation === 'command_in_directory') {
      let before: string | undefined;
      const revision = async () => {
        // Unsupported deliverables must not prevent a corrective command,
        // but missing evidence can never substantiate passed verification.
        try { return (await this.review(false)).revision; } catch { return undefined; }
      };
      const result = await runCommand(this.root, body, async (command, directory) => {
        if (!await approve(command, directory)) return false;
        before = await revision(); // after approval: disk may change while waiting
        return true;
      }, signal);
      const after = before === undefined && result.exit_code === 126 ? undefined : await revision();
      return {...result, ...(before ? {revision_before: before} : {}), ...(after ? {revision_after: after} : {}),
        ...(!before || !after ? {revision_error: 'Workspace revision unavailable; do not claim verification on the final code.'} : {})};
    }
    throw new Error("Unsupported local workspace operation.");
  }
}

export async function runCommand(root: string, body: Operation, approve: ApproveCommand, signal?: AbortSignal): Promise<Record<string, unknown>> {
  const command = body.command || "";
  if (!command || command.length > 8000) throw new Error("Command must contain 1–8000 characters.");
  if (process.platform === "win32") throw new Error("Local terminal execution currently supports macOS and Linux.");
  const cwd = commandCwd(body);
  const directory = await commandDirectory(root, cwd);
  if (!(await approve(command, directory))) return {error: "This local command was not approved. Do not retry it without a new user request.", exit_code: 126, cwd};
  if (signal?.aborted) return {error: "Local operation interrupted before execution.", exit_code: 130};
  await commandDirectory(root, cwd); // revalidate after the approval wait
  if (signal?.aborted) return {error: "Local operation interrupted before execution.", exit_code: 130};
  return new Promise((resolve, reject) => {
    // An independent supervisor enforces timeout and stops the command group
    // when the desktop's stdin pipe closes, including an unexpected app exit.
    const supervisor = `
      const {spawn} = require("node:child_process");
      const input = JSON.parse(process.argv[1]);
      const env = {...process.env}; delete env.ELECTRON_RUN_AS_NODE;
      const command = spawn("/bin/sh", ["-c", input.command], {env, detached:true, stdio:["ignore","pipe","pipe"]});
      let stopped=false, force;
      const stop=()=>{if(stopped)return; stopped=true;
        if(command.pid){try{process.kill(-command.pid,"SIGTERM")}catch{}
          force=setTimeout(()=>{try{process.kill(-command.pid,"SIGKILL")}catch{}},1000);}};
      process.stdin.resume(); process.stdin.on("end",stop);
      process.stdout.on("error",stop); process.stderr.on("error",stop);
      command.stdout.pipe(process.stdout); command.stderr.pipe(process.stderr);
      const timer=setTimeout(stop,input.timeout);
      command.on("error",()=>{clearTimeout(timer);process.exit(1)});
      command.on("close",code=>{clearTimeout(timer);if(force)clearTimeout(force);process.exit(stopped?130:code??1)});
    `;
    const child = spawn(process.execPath, ["-e", supervisor, JSON.stringify({command, timeout: Math.min(120, Math.max(1, body.timeout_seconds || 120)) * 1000})], {
      cwd: directory, env: {...process.env, ELECTRON_RUN_AS_NODE: "1"}, detached: true, stdio: ["pipe", "pipe", "pipe"],
    });
    let output = Buffer.alloc(0), truncated = false, stopped = false;
    let force: ReturnType<typeof setTimeout> | undefined;
    const collect = (data: Buffer) => {
      if (output.length + data.length > LIMIT) truncated = true;
      output = Buffer.concat([output, data.subarray(0, Math.max(0, LIMIT - output.length))]);
    };
    child.stdout.on("data", collect);
    child.stderr.on("data", collect);
    child.stdin.on("error", () => {});
    const stop = () => {
      if (stopped) return;
      stopped = true;
      child.stdin.end();
      if (child.pid) {
        force = setTimeout(() => { try { process.kill(-child.pid!, "SIGKILL"); } catch {} }, 3000);
        force.unref();
      }
    };
    const timer = setTimeout(stop, Math.min(120, Math.max(1, body.timeout_seconds || 120)) * 1000);
    signal?.addEventListener("abort", stop, {once: true});
    const cleanup = () => { clearTimeout(timer); if (force) clearTimeout(force); signal?.removeEventListener("abort", stop); };
    child.once("error", error => {cleanup(); reject(error);});
    child.once("close", code => {
      cleanup();
      resolve({stdout: output.toString("utf8"), cwd, exit_code: stopped ? 130 : code ?? 1,
        output_truncated: truncated, ...(stopped ? {error: "Local command stopped or timed out. Inspect local changes before retrying."} : {})});
    });
  });
}
