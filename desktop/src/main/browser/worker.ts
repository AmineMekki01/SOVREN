/** Separate Chromium process/profile; never attaches to the user's browser. */
import fs from 'node:fs/promises';
import path from 'node:path';
import { spawn, type ChildProcess } from 'node:child_process';
import { createHash } from 'node:crypto';
import { chromium, type Browser, type BrowserContext, type Page } from 'playwright-core';
import { allowedURL, origins, startProxy } from './policy';

export type BrowserGrant = {origins: string[]; share_images: boolean};
export type BrowserRequest = {operation: string; url?: string; selector?: string; value?: string; assertion?: string; width?: number; height?: number};
type Session = {browser: Browser; context: BrowserContext; page: Page; proxy: Awaited<ReturnType<typeof startProxy>>; grant: BrowserGrant; console: string[]; network: string[]; loadedRevision?: string; expires: ReturnType<typeof setTimeout>};
export class BrowserWorker {
 private grants = new Map<string, BrowserGrant>();
 private sessions = new Map<string, Session>();
 private installing = false;
 private installer?: ChildProcess;
 private capturesReady: Promise<void>;
 private workspace(value: string) {if (!/^[a-f\d-]{36}$/i.test(value)) throw new Error('Invalid browser workspace.');return value;}
 constructor(private cache: string, private launch: typeof chromium.launch = options => chromium.launch(options)) {
  // Pinned browser binaries are private app data, never project dependencies.
  process.env.PLAYWRIGHT_BROWSERS_PATH = cache;
  this.capturesReady = fs.rm(path.join(cache,'captures'),{recursive:true,force:true});
  void this.capturesReady.catch(() => {}); // Surface cleanup failure at browser use, never as an unhandled startup rejection.
 }
 configure(workspace: string, values: string[], shareImages: boolean) {
  this.workspace(workspace);
  const grant = {origins: origins(values), share_images: shareImages === true};
  this.grants.set(workspace, grant);void this.close(workspace);return grant;
 }
 addOrigins(workspace: string, values: string[]) {
  this.workspace(workspace);
  const grant = this.grants.get(workspace);
  if (!grant) return null;
  const next = origins([...grant.origins, ...values]);
  if (next.length === grant.origins.length) return grant;
  const updated = {...grant, origins: next};
  this.grants.set(workspace, updated);void this.close(workspace);return updated;
 }
 info(workspace: string) {return {enabled: this.grants.has(workspace), ...this.grants.get(workspace), running: this.sessions.has(workspace), installing: this.installing};}
 async available() {
  // executablePath is metadata only: this never launches a browser.
  const executable = chromium.executablePath();
  // A headless-only download can use a different executable; install both to
  // keep this readiness check aligned with the pinned package's normal binary.
  return fs.access(executable).then(() => true, () => false);
 }
 async install() {
  if (this.installing) throw new Error('Browser setup is already running.');
  this.installing = true;
  try {
   await fs.mkdir(this.cache, {recursive: true, mode: 0o700});
   const cli = path.join(path.dirname(require.resolve('playwright-core/package.json')), 'cli.js');
   await new Promise<void>((resolve,reject) => {
    const child = this.installer = spawn(process.execPath, [cli, 'install', 'chromium'], {env: {...process.env, ELECTRON_RUN_AS_NODE: '1', PLAYWRIGHT_BROWSERS_PATH: this.cache}, stdio: ['ignore','ignore','pipe']});
    let error = '';child.stderr.on('data', data => {error = (error + String(data)).slice(-2000);});
    const timer = setTimeout(() => child.kill(), 300000);
    child.on('error', reject);child.on('close', code => {clearTimeout(timer);code === 0 ? resolve() : reject(new Error('Managed browser download failed. ' + error));});
   });
   return {installed: true};
  } finally {this.installing = false;this.installer = undefined;}
 }
 async revoke(workspace: string) {this.workspace(workspace);this.grants.delete(workspace);await this.close(workspace);await fs.rm(path.join(this.cache,'captures',workspace),{recursive:true,force:true});}
 private async session(workspace: string) {
  await this.capturesReady;
  let session = this.sessions.get(workspace);
  if (session) {clearTimeout(session.expires);session.expires = setTimeout(() => {void this.close(workspace);}, 600000);return session;}
  const grant = this.grants.get(workspace);
  if (!grant) throw new Error('Enable local browser testing for this workspace in Sovren before using browser tools.');
  if (this.sessions.size) throw new Error('Another isolated browser session is active. Close it before opening this workspace.');
  const proxy = await startProxy(grant.origins);
  let browser: Browser | undefined;
  try {
   browser = await this.launch({headless: true, chromiumSandbox: true,
    proxy: {server: proxy.server, bypass: '<-loopback>'},
    args: ['--disable-background-networking','--disable-quic','--force-webrtc-ip-handling-policy=disable_non_proxied_udp']});
   const context = await browser.newContext({acceptDownloads: false, serviceWorkers: 'block', permissions: [], viewport: {width: 1280, height: 800}});
   await context.route('**/*', async route => {
    try {allowedURL(route.request().url(), grant.origins);await route.continue();} catch {await route.abort();}
   });
   await context.routeWebSocket('**/*', route => {
    try {allowedURL(route.url().replace(/^ws:/,'http:').replace(/^wss:/,'https:'), grant.origins);route.connectToServer();} catch {route.close();}
   });
   await context.clearPermissions();
   const page = await context.newPage();page.setDefaultTimeout(10000);page.setDefaultNavigationTimeout(15000);
   if (this.grants.get(workspace) !== grant) throw new Error('Browser permission changed while opening the session.');
   session = {browser, context, page, proxy, grant, console: [], network: [], expires: setTimeout(() => {void this.close(workspace);}, 600000)};
   this.sessions.set(workspace, session);
   const bounded = (values: string[], value: string) => {values.push(value.slice(0,1000));if (values.length > 30) values.shift();};
   page.on('console', message => {if (['error','warning'].includes(message.type())) bounded(session!.console, `${message.type()}: ${message.text()}`);});
   page.on('pageerror', error => bounded(session!.console, error.message));
   page.on('requestfailed', request => bounded(session!.network, `${request.method()} ${request.url()} ${request.failure()?.errorText || ''}`));
   page.on('response', response => {if (response.status() >= 400) bounded(session!.network, `${response.status()} ${response.url()}`);});
   page.on('dialog', dialog => {bounded(session!.console, `Page dialog dismissed: ${dialog.type()}`);void dialog.dismiss();});
   context.on('page', popup => {if (popup !== page) void popup.close();});
   browser.on('disconnected', () => {void this.close(workspace);});
   return session;
  } catch (error) {await browser?.close().catch(() => {});await proxy.close();throw error;}
 }
 async operate(workspace: string, body: BrowserRequest, signal?: AbortSignal, revision?: string): Promise<Record<string,unknown>> {
  this.workspace(workspace);
  if (body.operation === 'browser_close') {await this.close(workspace);return {state: 'closed'};}
  if (signal?.aborted) throw new Error('Browser action cancelled.');
  if (body.operation === 'browser_open') allowedURL(body.url || '', this.grants.get(workspace)?.origins || []);
  const session = await this.session(workspace), page = session.page;
  if (signal?.aborted) {await this.close(workspace);throw new Error('Browser action cancelled.');}
  const authorized = () => {if (signal?.aborted || this.grants.get(workspace) !== session.grant) throw new Error('Browser permission changed or the action was cancelled.');};
  authorized();
  const cancel = () => {void this.close(workspace);};signal?.addEventListener('abort', cancel, {once:true});
  try {
   const operation = body.operation;
   if (operation === 'browser_open') {await page.goto(body.url!, {waitUntil: 'domcontentloaded'});session.loadedRevision = revision;}
   else if (operation === 'browser_assert') {
    if (!revision || session.loadedRevision !== revision) throw new Error('Open the application again after source changes before asserting its current behavior.');
    if (!body.selector || body.selector.length > 500 || (body.value?.length || 0) > 5000 || !['visible','text','value','count'].includes(body.assertion || '')) throw new Error('Specify a locator, assertion (visible/text/value/count) and expected value.');
    const locator = page.locator(body.selector), until = Date.now() + 10000;
    let passed = false;
    while (Date.now() < until && !signal?.aborted) {
     const actual = body.assertion === 'visible' ? String(await locator.isVisible()) : body.assertion === 'count' ? String(await locator.count())
      : await (body.assertion === 'value' ? locator.inputValue({timeout:1000}) : locator.innerText({timeout:1000})).catch(() => '__unavailable__');
     passed = actual === (body.assertion === 'visible' ? 'true' : body.value || '');
     if (passed) break;await new Promise(resolve => setTimeout(resolve,100));
    }
    if (!passed) throw new Error('Browser assertion failed: ' + body.assertion + ' at ' + body.selector);
    authorized();return {url: page.url(), exit_code: 0, assertion: body.assertion, selector: body.selector, expected: body.value || '', stdout: 'Browser assertion passed.'};
   } else if (operation === 'browser_click' || operation === 'browser_fill') {
    if (!body.selector || body.selector.length > 500 || (body.value?.length || 0) > 5000) throw new Error('Use a bounded Playwright locator and value.');
    const locator = page.locator(body.selector);
    if (operation === 'browser_click') await locator.click();else await locator.fill(body.value || '');
   } else if (operation === 'browser_viewport') {
    if (!Number.isInteger(body.width) || !Number.isInteger(body.height) || body.width! < 320 || body.width! > 1920 || body.height! < 320 || body.height! > 1200) throw new Error('Viewport must be 320–1920 by 320–1200 pixels.');
    await page.setViewportSize({width: body.width!, height: body.height!});
   } else if (operation === 'browser_screenshot') {
    const bytes = await page.screenshot({type:'jpeg',quality:55,fullPage:false,timeout:10000});
    authorized();
    if (bytes.length > 240000) throw new Error('Screenshot is too large; reduce the viewport.');
    await fs.mkdir(path.join(this.cache, 'captures', workspace), {recursive:true, mode:0o700});
    const sha256 = createHash('sha256').update(bytes).digest('hex');
    await fs.writeFile(path.join(this.cache, 'captures', workspace, 'latest.jpg'), bytes, {mode:0o600});
    const title = await page.title();
    try {authorized();} catch(error) {await fs.rm(path.join(this.cache,'captures',workspace),{recursive:true,force:true});throw error;}
    return {url: page.url(), title, screenshot_sha256: sha256, observed_revision: session.loadedRevision, viewport: page.viewportSize(),
     ...(session.grant.share_images ? {image_data: `data:image/jpeg;base64,${bytes.toString('base64')}`} : {screenshot_local_only: true})};
   } else if (!['browser_snapshot', 'browser_console'].includes(operation)) throw new Error('Unsupported browser action.');
   const title = await page.title(), snapshot = operation !== 'browser_console' ? (await page.locator('body').ariaSnapshot({timeout:10000})).slice(0,16000) : undefined;
   authorized();return {url: page.url(), title,
    ...(snapshot !== undefined ? {snapshot} : {}),
    console: session.console, network: session.network};
  } finally {signal?.removeEventListener('abort', cancel);}
 }
 async latestScreenshot(workspace: string): Promise<Buffer> {this.workspace(workspace);await this.capturesReady;return fs.readFile(path.join(this.cache,'captures',workspace,'latest.jpg'));}
 async capture(workspace: string) {return this.latestScreenshot(workspace).then(bytes => `data:image/jpeg;base64,${bytes.toString('base64')}`);}
 async shutdown() {this.installer?.kill();await this.close();await this.capturesReady;await fs.rm(path.join(this.cache,'captures'),{recursive:true,force:true});}
 async close(workspace?: string) {
  const rows = workspace ? [[workspace, this.sessions.get(workspace)] as const] : [...this.sessions.entries()];
  for (const [id, session] of rows) if (session) {this.sessions.delete(id);clearTimeout(session.expires);await session.browser.close().catch(() => {});await session.proxy.close();}
 }
}
