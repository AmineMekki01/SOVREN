/** Isolated checkouts from an explicitly granted Git root; never initializes Git. */
import {execFile} from 'node:child_process';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import {promisify} from 'node:util';
import {randomUUID} from 'node:crypto';

const exec = promisify(execFile);
async function git(root:string,args:string[]) {
 return (await exec('git',['-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false','-C',root,...args],{timeout:120000,maxBuffer:512000,env:{...process.env,GIT_TERMINAL_PROMPT:'0'}})).stdout.trim();
}
export async function createGitWorktree(root:string,privateDirectory:string) {
 root=await fs.realpath(root);
 const top=await git(root,['rev-parse','--show-toplevel']);
 if(await fs.realpath(top)!==root)throw new Error('Connect the Git repository root before creating an isolated worktree.');
 const commit=await git(root,['rev-parse','--verify','HEAD^{commit}']);
 if(!/^[a-f0-9]{40,64}$/.test(commit))throw new Error('An isolated worktree requires an existing Git commit.');
 await fs.mkdir(privateDirectory,{recursive:true,mode:0o700});
 const target=path.join(await fs.realpath(privateDirectory),randomUUID());
 await git(root,['worktree','add','--detach',target,commit]);
 return {root:await fs.realpath(target),commit};
}
