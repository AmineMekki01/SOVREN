const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {ManagedJobs} = require('../.test-build/managed-jobs.js');
const {LocalFiles} = require('../.test-build/local-files.js');

async function fixture(t) {
 const root = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-job-')));
 const files = new LocalFiles(root,path.join(root,'../',path.basename(root)+'.baseline.json'));
 await files.initialize();
 const jobs = new ManagedJobs(process.execPath, 600);
 t.after(async()=>{jobs.close();for(const job of jobs.list('workspace')) await jobs.cancel('workspace',job.job_id);await fs.rm(root,{recursive:true,force:true});await fs.rm(files.baselineFile,{force:true});});
 return {root,files,jobs};
}
test('long commands return immediately, stream output and finish with actual revision evidence', async t=>{
 const {root,files,jobs}=await fixture(t);
 await fs.mkdir(path.join(root,'app'));
 const before=Date.now();
 const started=await jobs.start('workspace',files,root,{operation:'command_start',command:'echo started; sleep 0.3; echo finished',cwd:'app',timeout_seconds:600},async(command,directory)=>{assert.equal(directory,path.join(root,'app'));return true;});
 assert.equal(started.state,'running');assert.equal(started.exit_code,undefined);assert.ok(Date.now()-before<1500);
 const result=await jobs.status('workspace',started.job_id,2);
 assert.equal(result.state,'completed');assert.equal(result.exit_code,0);assert.match(result.stdout,/started\nfinished/);
 assert.equal(result.cwd,'app');assert.equal(result.revision_before,result.revision_after);assert.ok(result.revision_after);
 const foreign=await jobs.status('other',started.job_id);assert.equal(foreign.state,'unknown');assert.equal(foreign.command,undefined);
});
test('cancel stops the command and child process group; server jobs never provide check revisions',async t=>{
 const {root,files,jobs}=await fixture(t);
 const started=await jobs.start('workspace',files,root,{operation:'server_start',command:'echo ready > ready.txt; (sleep 0.4; echo BAD > escaped.txt) & wait',timeout_seconds:600},async()=>true);
 for(let i=0;i<100;i++){if(await fs.access(path.join(root,'ready.txt')).then(()=>true,()=>false))break;await new Promise(resolve=>setTimeout(resolve,5));}
 assert.equal(await fs.readFile(path.join(root,'ready.txt'),'utf8'),'ready\n');
 await assert.rejects(jobs.start('workspace',files,root,{operation:'server_start',command:'echo duplicate'},async()=>true),/already running/);
 const result=await jobs.cancel('workspace',started.job_id);
 assert.equal(result.state,'cancelled');assert.notEqual(result.exit_code,0);assert.equal(result.revision_after,undefined);
 await new Promise(resolve=>setTimeout(resolve,500));
 await assert.rejects(fs.access(path.join(root,'escaped.txt')));
});
test('approval, symlink cwd and timeout limits prevent command execution',async t=>{
 const {root,files,jobs}=await fixture(t);
 let denied=await jobs.start('workspace',files,root,{operation:'command_start',command:'echo BAD > denied.txt'},async()=>false);
 assert.equal(denied.exit_code,126);assert.equal(jobs.list('workspace').length,0);
 await assert.rejects(fs.access(path.join(root,'denied.txt')));
 await assert.rejects(jobs.start('workspace',files,root,{operation:'command_start',command:'true',cwd:'../'},async()=>true));
 await assert.rejects(jobs.start('workspace',files,root,{operation:'command_start',command:'true',timeout_seconds:601},async()=>true),/timeout/);
});
test('configured timeouts stop commands and failed checks retain actual output',async t=>{
 const {root,files,jobs}=await fixture(t);
 const failed=await jobs.start('workspace',files,root,{operation:'command_start',command:'echo failure; exit 7'},async()=>true);
 const outcome=await jobs.status('workspace',failed.job_id,2);assert.equal(outcome.exit_code,7);assert.equal(outcome.state,'failed');assert.match(outcome.stdout,/failure/);
 const timed=await jobs.start('workspace',files,root,{operation:'command_start',command:'sleep 30',timeout_seconds:1},async()=>true);
 const result=await jobs.status('workspace',timed.job_id,3);assert.notEqual(result.exit_code,0);assert.ok(['cancelled','failed'].includes(result.state));
});
test('terminal status is not published until the final source revision is ready',async t=>{
 const {root,files,jobs}=await fixture(t),review=files.review.bind(files);let calls=0;
 files.review=async(...args)=>{if(++calls===2) await new Promise(resolve=>setTimeout(resolve,250));return review(...args);};
 const started=await jobs.start('workspace',files,root,{operation:'command_start',command:'true'},async()=>true);
 await new Promise(resolve=>setTimeout(resolve,100));
 const during=await jobs.status('workspace',started.job_id);assert.equal(during.state,'running');assert.equal(during.exit_code,undefined);
 const final=await jobs.status('workspace',started.job_id,2);assert.equal(final.state,'completed');assert.equal(final.revision_before,final.revision_after);assert.ok(final.revision_after);
});
test('cancellation while reading source revisions cannot start a managed command',async t=>{
 const {root,files,jobs}=await fixture(t),review=files.review.bind(files),controller=new AbortController();
 files.review=async(...args)=>{controller.abort();return review(...args);};
 await assert.rejects(jobs.start('workspace',files,root,{operation:'command_start',command:'echo BAD > cancelled.txt'},async()=>true,controller.signal),/Cancelled/);
 assert.equal(jobs.list('workspace').length,0);await assert.rejects(fs.access(path.join(root,'cancelled.txt')));
});
test('releasing a workspace waits for command termination and the final source receipt',async t=>{
 const {root,files,jobs}=await fixture(t),review=files.review.bind(files);let calls=0;
 files.review=async(...args)=>{if(++calls===2)await new Promise(resolve=>setTimeout(resolve,150));return review(...args);};
 const started=await jobs.start('workspace',files,root,{operation:'command_start',command:'sleep 30'},async()=>true);
 await jobs.close('workspace');
 const terminal=await jobs.status('workspace',started.job_id);
 assert.equal(terminal.state,'cancelled');assert.ok(terminal.revision_after);
 assert.equal(jobs.active('workspace').length,0);
});
