/** Desktop-owned command processes. No shell process outlives its supervisor. */
import { spawn, type ChildProcess } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import { commandDirectory, commandCwd, type Operation, type LocalFiles } from './local-files';

export const MAX_JOB_SECONDS = Math.floor(Math.min(86400, Math.max(120, Number(process.env.SOVREN_JOB_MAX_SECONDS) || 14400)));
const LIMIT = 24000;
const supervisor = `
 const {spawn}=require('node:child_process');
 const input=JSON.parse(process.argv[1]);
 const env={...process.env};delete env.ELECTRON_RUN_AS_NODE;
 const child=spawn('/bin/sh',['-c',input.command],{env,detached:true,stdio:['ignore','pipe','pipe']});
 let stopping=false,force;
 function stop(){if(stopping)return;stopping=true;if(child.pid){try{process.kill(-child.pid,'SIGTERM')}catch{};force=setTimeout(()=>{try{process.kill(-child.pid,'SIGKILL')}catch{}},1500);}}
 child.stdout.pipe(process.stdout);child.stderr.pipe(process.stderr);
 process.stdin.resume();process.stdin.on('end',stop);process.on('SIGTERM',stop);process.on('SIGINT',stop);
 const timer=setTimeout(stop,input.timeout);
 child.on('error',e=>{process.stderr.write(e.message);clearTimeout(timer);process.exitCode=1;process.stdin.destroy();});
 child.on('close',code=>{clearTimeout(timer);if(force)clearTimeout(force);if(child.pid){try{process.kill(-child.pid,'SIGKILL')}catch{}};process.exitCode=stopping?130:(code??1);process.stdin.destroy();});
`;
type Job = {
 id: string; workspace: string; command: string; cwd: string; kind: 'command' | 'server';
 state: 'running' | 'completed' | 'failed' | 'cancelled'; stdout: string; output_truncated: boolean;
 revision_before?: string; revision_after?: string; exit_code?: number; started_at: string;
 last_touch: number; child: ChildProcess; done: Promise<void>; stop: () => void; timed_out: boolean; stop_requested: boolean;
};
export class ManagedJobs {
 private jobs = new Map<string, Job>();
 constructor(private node = process.execPath, private maxSeconds = MAX_JOB_SECONDS) {}
 active(workspace: string, kind?: 'command' | 'server') {
  return [...this.jobs.values()].filter(j => j.workspace === workspace && j.state === 'running' && (!kind || j.kind === kind));
 }
 async start(workspace: string, files: LocalFiles, root: string, body: Operation, approve: (command: string, directory: string) => Promise<boolean>, signal?: AbortSignal) {
  const command = body.command || '', cwd = commandCwd({...body, path: ''});
  if (!command.trim() || command.length > 8000) throw new Error('A command of 1–8000 characters is required.');
  if (process.platform === 'win32') throw new Error('Local commands currently require macOS or Linux.');
  const kind = body.operation === 'server_start' ? 'server' : 'command';
  if (this.active(workspace, kind).length || [...this.jobs.values()].filter(j => j.state === 'running').length >= 4) throw new Error('A managed job is already running. Inspect or cancel it before starting another.');
  const seconds = body.timeout_seconds ?? (kind === 'server' ? this.maxSeconds : Math.min(1800, this.maxSeconds));
  if (!Number.isInteger(seconds) || seconds < 1 || seconds > this.maxSeconds) throw new Error(`Job timeout must be between 1 and ${this.maxSeconds} seconds. It is a maximum, not a wait interval.`);
  const directory = await commandDirectory(root, cwd);
  if (!await approve(command, directory)) return {error: 'This local command was not approved.', exit_code: 126, approval_source: 'denied'};
  if (signal?.aborted) throw new Error('Cancelled before starting the job.');
  await commandDirectory(root, cwd);
  const before = await files.review(false).then(v => v.revision).catch(() => undefined);
  await commandDirectory(root, cwd);
  if (signal?.aborted) throw new Error('Cancelled before starting the job.');
  const child = spawn(this.node, ['-e', supervisor, JSON.stringify({command, timeout: seconds * 1000})], {
   cwd: directory, env: {...process.env, ELECTRON_RUN_AS_NODE: '1'}, stdio: ['pipe', 'pipe', 'pipe'],
  });
  let finish!: () => void;
  const job: Job = {id: randomUUID(), workspace, command, cwd, kind, state: 'running', stdout: '', output_truncated: false,
   revision_before: before, started_at: new Date().toISOString(), last_touch: Date.now(), child, done: new Promise(resolve => {finish = resolve;}),
   stop: () => {if (job.state === 'running' && !job.stop_requested) {job.stop_requested = true; child.stdin?.end();}}, timed_out: false, stop_requested: false};
  this.jobs.set(job.id, job);
  const append = (data: Buffer) => {const next = job.stdout + data.toString('utf8'); job.output_truncated ||= next.length > LIMIT; job.stdout = next.slice(-LIMIT);};
  child.stdout?.on('data', append);child.stderr?.on('data', append);
  const timer = setTimeout(() => {job.timed_out = true; job.stop();}, seconds * 1000);
  const lease = setInterval(() => {if (Date.now() - job.last_touch > 120000) job.stop();}, 10000);
  let finalized = false;
  const close = async (code: number | null, error?: Error) => {
   if (finalized) return; finalized = true; clearTimeout(timer);clearInterval(lease);
   const exitCode = error ? 1 : code ?? 130;
   if (error) append(Buffer.from(error.message));
   job.revision_after = await files.review(false).then(v => v.revision).catch(() => undefined);
   job.exit_code = exitCode;
   job.state = job.stop_requested ? 'cancelled' : exitCode === 0 ? 'completed' : 'failed';
   finish();
   const finished = [...this.jobs.values()].filter(j => j.state !== 'running');
   for (const old of finished.slice(0, Math.max(0, finished.length - 20))) this.jobs.delete(old.id);
  };
  child.once('error', error => {void close(null, error);});child.once('close', code => {void close(code);});
  return this.view(job);
 }
 private view(job: Job) {
  return {job_id: job.id, job_kind: job.kind, state: job.state, command: job.command, cwd: job.cwd,
   stdout: job.stdout, output_truncated: job.output_truncated, started_at: job.started_at,
   ...(job.exit_code !== undefined ? {exit_code: job.exit_code} : {}),
   ...(job.state !== 'running' && job.kind === 'command' ? {revision_before: job.revision_before, revision_after: job.revision_after} : {}),
   ...(job.timed_out ? {error: 'Managed job reached its configured timeout. Inspect changes before retrying.'} : {}),
   ...(job.stop_requested && !job.timed_out ? {error: 'Managed job is stopping or cancelled. Changes may be partial.'} : {}),
  };
 }
 async status(workspace: string, id: string, wait = 0) {
  const job = this.jobs.get(id);
  if (!job || job.workspace !== workspace) return {job_id: id, state: 'unknown', error: 'Managed job is unavailable for this workspace. Do not assume it completed after a desktop restart.'};
  if (wait > 0 && job.state === 'running') {
   let timer: ReturnType<typeof setTimeout>;
   await Promise.race([job.done, new Promise(resolve => {timer = setTimeout(resolve, Math.min(20, wait) * 1000);})]);
   clearTimeout(timer!);
  }
  return this.view(job);
 }
 touch(workspace: string) {for (const job of this.active(workspace)) job.last_touch = Date.now();}
 list(workspace: string) {return [...this.jobs.values()].filter(j => j.workspace === workspace).map(j => this.view(j));}
 async cancel(workspace: string, id: string) {
  const job = this.jobs.get(id);
  if (!job || job.workspace !== workspace) throw new Error('Job not found for this workspace.');
  job.stop(); await job.done; return this.view(job);
 }
 async close(workspace?: string) {
  // A checkout lease cannot be released while a terminating child can still
  // write into it. Wait for process exit and the final source receipt.
  await Promise.all([...this.jobs.values()].filter(job=>job.state==='running'&&(!workspace||job.workspace===workspace))
   .map(job=>this.cancel(job.workspace,job.id)));
 }
}
