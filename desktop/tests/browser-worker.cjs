/** Policy and worker contract tests. Fake Playwright objects: no browser launch. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const {EventEmitter} = require('node:events');
const {BrowserWorker} = require('../.test-build/browser/worker.js');
const {origins,allowedURL,startProxy}=require('../.test-build/browser/policy.js');
const workspace='00000000-0000-4000-8000-000000000001';

test('local browser origins reject external hosts, credentials, non-HTTP and undeclared ports',()=>{
 assert.deepEqual(origins(['http://localhost:8081/path','http://localhost:8081']),['http://localhost:8081']);
 for(const url of ['https://example.com:8081','http://localhost.evil.test:8081','http://169.254.169.254:8081','file:///tmp/a','http://a:b@localhost:8081','http://localhost','http://localhost:8081\n']) assert.throws(()=>origins([url]));
 assert.throws(()=>allowedURL('http://localhost:8000',['http://localhost:8081']));
});
test('real loopback proxy allows only approved origins and checks every redirect destination',async t=>{
 const upstream=http.createServer((req,res)=>{if(req.url==='/redirect'){res.writeHead(302,{location:'http://example.com:8081'});res.end();}else{res.end('local only');}});
 await new Promise(resolve=>upstream.listen(0,'127.0.0.1',resolve));t.after(()=>new Promise(resolve=>upstream.close(resolve)));
 const origin=`http://127.0.0.1:${upstream.address().port}`;
 const proxy=await startProxy([origin]);t.after(()=>proxy.close());
 const request=url=>new Promise((resolve,reject)=>{http.get(proxy.server,{path:url},res=>{let body='';res.on('data',data=>body+=data);res.on('end',()=>resolve({status:res.statusCode,body,location:res.headers.location}));}).on('error',reject);});
 assert.deepEqual(await request(origin+'/'),{status:200,body:'local only',location:undefined});
 const redirect=await request(origin+'/redirect');assert.equal(redirect.status,302);
 assert.equal((await request(redirect.location)).status,403);
 assert.equal((await request('http://127.0.0.1:1')).status,403);
 assert.equal((await request('http://localhost.evil.test:8081')).status,403);
});
async function fixture(t,launchReady=Promise.resolve()){
 const cache=await fs.mkdtemp(path.join(os.tmpdir(),'sovren-browser-test-'));
 const context=new EventEmitter(),page=new EventEmitter(),browser=new EventEmitter();let options,contextOptions,current='about:blank',route,wsRoute,launches=0;
 const locator={ariaSnapshot:async()=>'- button "Save"',click:async()=>{},fill:async()=>{},isVisible:async()=>true,count:async()=>1,innerText:async()=>'Saved',inputValue:async()=>'note'};
 Object.assign(page,{setDefaultTimeout:()=>{},setDefaultNavigationTimeout:()=>{},goto:async url=>current=url,url:()=>current,title:async()=>'Notes',locator:()=>locator,setViewportSize:async()=>{},viewportSize:()=>({width:320,height:800}),screenshot:async()=>Buffer.from([255,216,255,224,0,1])});
 Object.assign(context,{route:async(_,handler)=>route=handler,routeWebSocket:async(_,handler)=>wsRoute=handler,clearPermissions:async()=>{},newPage:async()=>page});
 Object.assign(browser,{newContext:async value=>{contextOptions=value;return context;},close:async()=>{browser.emit('disconnected');}});
 const worker=new BrowserWorker(cache,async value=>{launches++;options=value;await launchReady;return browser;});
 t.after(async()=>{await worker.close();await fs.rm(cache,{recursive:true,force:true});});
 return {worker,locator,route:()=>route,ws:()=>wsRoute,options:()=>options,contextOptions:()=>contextOptions,launches:()=>launches};
}
test('isolated worker requires per-workspace grant and refuses unapproved page and WebSocket routes',async t=>{
 const f=await fixture(t);
 await assert.rejects(f.worker.operate(workspace,{operation:'browser_snapshot'}),/Enable local browser/);assert.equal(f.launches(),0);
 f.worker.configure(workspace,['http://localhost:8081'],false);
 await assert.rejects(f.worker.operate(workspace,{operation:'browser_open',url:'https://example.com:8081'}));assert.equal(f.launches(),0);
 await f.worker.operate(workspace,{operation:'browser_open',url:'http://localhost:8081'},undefined,'rev1');
 assert.equal(f.options().headless,true);assert.equal(f.options().chromiumSandbox,true);assert.equal(f.options().proxy.bypass,'<-loopback>');
 assert.equal(f.contextOptions().acceptDownloads,false);assert.equal(f.contextOptions().serviceWorkers,'block');assert.deepEqual(f.contextOptions().permissions,[]);
 let denied=false;await f.route()({request:()=>({url:()=> 'https://example.com:8081'}),abort:async()=>denied=true,continue:async()=>assert.fail('external traffic')});assert.equal(denied,true);
 let closed=false;f.ws()({url:()=> 'ws://localhost:8000',close:()=>closed=true,connectToServer:()=>assert.fail('undeclared websocket')});assert.equal(closed,true);
 await f.worker.revoke(workspace);assert.equal(f.worker.info(workspace).enabled,false);
});
test('revoking permission during browser startup cannot leave an authorized session',async t=>{
 let release;const ready=new Promise(resolve=>release=resolve),f=await fixture(t,ready);
 f.worker.configure(workspace,['http://localhost:8081'],true);
 const opening=f.worker.operate(workspace,{operation:'browser_open',url:'http://localhost:8081'});
 for(let i=0;i<100&&!f.launches();i++) await new Promise(resolve=>setTimeout(resolve,5));
 assert.equal(f.launches(),1);await f.worker.revoke(workspace);release();
 await assert.rejects(opening,/permission changed/);assert.equal(f.worker.info(workspace).running,false);
});
test('workspace auto-detected origins are merged without allowing unrelated hosts',async t=>{
 const f=await fixture(t);
 f.worker.configure(workspace,[],false);
 const grant=f.worker.addOrigins(workspace,['http://127.0.0.1:8081','http://localhost:8081']);
 assert.deepEqual(grant.origins,['http://127.0.0.1:8081','http://localhost:8081']);
 assert.deepEqual(f.worker.info(workspace).origins,['http://127.0.0.1:8081','http://localhost:8081']);
 assert.throws(()=>f.worker.addOrigins(workspace,['https://example.com:8081']),/localhost/);
 assert.equal(f.worker.addOrigins('00000000-0000-4000-8000-000000000099',['http://127.0.0.1:8081']),null);
});
test('screenshots stay private until image sharing is enabled; source changes invalidate assertions',async t=>{
 const {worker}=await fixture(t);worker.configure(workspace,['http://localhost:8081'],false);
 await worker.operate(workspace,{operation:'browser_open',url:'http://localhost:8081'},undefined,'rev1');
 const privateShot=await worker.operate(workspace,{operation:'browser_screenshot'});assert.equal(privateShot.image_data,undefined);assert.equal(privateShot.screenshot_local_only,true);
 assert.match(await worker.capture(workspace),/^data:image\/jpeg/);
 const check=await worker.operate(workspace,{operation:'browser_assert',selector:'text=Saved',assertion:'text',value:'Saved'},undefined,'rev1');assert.equal(check.exit_code,0);
 await assert.rejects(worker.operate(workspace,{operation:'browser_assert',selector:'button',assertion:'visible'},undefined,'rev2'),/Open the application again/);
 await worker.close(workspace);worker.configure(workspace,['http://localhost:8081'],true);
 await worker.operate(workspace,{operation:'browser_open',url:'http://localhost:8081'},undefined,'rev2');
 const shared=await worker.operate(workspace,{operation:'browser_screenshot'});assert.match(shared.image_data,/^data:image\/jpeg/);assert.equal(shared.observed_revision,'rev2');
 await worker.revoke(workspace);await assert.rejects(worker.capture(workspace));await assert.rejects(worker.capture('../secrets'));
});
