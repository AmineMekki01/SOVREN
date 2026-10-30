const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');
const {execFile}=require('node:child_process');
const {promisify}=require('node:util');
const {createGitWorktree}=require('../.test-build/git-worktrees.js');
const exec=promisify(execFile);

test('isolated worktrees preserve the original dirty checkout and start at its committed snapshot',async t=>{
 const temp=await fs.mkdtemp(path.join(os.tmpdir(),'sovren-worktree-'));
 t.after(()=>fs.rm(temp,{recursive:true,force:true}));
 const root=path.join(temp,'repo');await fs.mkdir(root);
 const git=(...args)=>exec('git',['-C',root,...args]);
 await git('init');await git('config','user.name','Worktree Fixture');await git('config','user.email','fixture@example.test');
 await fs.writeFile(path.join(root,'file.txt'),'committed\n');await git('add','file.txt');await git('commit','-m','fixture');
 await fs.writeFile(path.join(root,'file.txt'),'uncommitted owner work\n');
 const first=await createGitWorktree(root,path.join(temp,'private'));
 const second=await createGitWorktree(root,path.join(temp,'private'));
 assert.notEqual(first.root,second.root);
 assert.equal(await fs.readFile(path.join(first.root,'file.txt'),'utf8'),'committed\n');
 await fs.writeFile(path.join(first.root,'file.txt'),'parallel change\n');
 assert.equal(await fs.readFile(path.join(second.root,'file.txt'),'utf8'),'committed\n');
 assert.equal(await fs.readFile(path.join(root,'file.txt'),'utf8'),'uncommitted owner work\n');
 assert.equal((await git('rev-parse','HEAD')).stdout.trim(),first.commit);
 await fs.mkdir(path.join(root,'nested'));
 await assert.rejects(createGitWorktree(path.join(root,'nested'),path.join(temp,'private')),/repository root/);
});

test('plain and unborn folders cannot be silently initialized by worktree creation',async t=>{
 const root=await fs.mkdtemp(path.join(os.tmpdir(),'sovren-worktree-plain-'));
 t.after(()=>fs.rm(root,{recursive:true,force:true}));
 await assert.rejects(createGitWorktree(root,path.join(root,'private')));
 await assert.rejects(fs.access(path.join(root,'.git')));
 await exec('git',['-C',root,'init']);
 await assert.rejects(createGitWorktree(root,path.join(root,'private')));
 assert.deepEqual((await fs.readdir(root)).filter(name=>name!=='.git'),[]);
});
