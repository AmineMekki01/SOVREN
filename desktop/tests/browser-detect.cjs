/** Workspace-owned listener detection; no lsof or browser launch. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {parseListeners, workspaceOrigins} = require('../.test-build/browser/detect.js');

const listing = `COMMAND   PID USER   FD   TYPE DEVICE SIZE/OFF NODE NAME
node      123 amine   22u  IPv6 0x1      0t0  TCP *:8081 (LISTEN)
node      123 amine   23u  IPv4 0x2      0t0  TCP 127.0.0.1:9229 (LISTEN)
postgres  456 amine   7u   IPv6 0x3      0t0  TCP *:5432 (LISTEN)
python    789 amine   4u   IPv4 0x4      0t0  TCP [::1]:3000 (LISTEN)
`;

test('parses loopback listener ports without treating headers as processes', () => {
  assert.deepEqual(parseListeners(listing), [
    {pid: 123, ports: [8081, 9229]},
    {pid: 456, ports: [5432]},
    {pid: 789, ports: [3000]},
  ]);
});

test('only returns origins for listeners whose cwd is inside the workspace', async t => {
  const base = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-detect-'));
  t.after(() => fs.rm(base, {recursive: true, force: true}));
  const root = path.join(base, 'workspace');
  const other = path.join(base, 'other');
  const sibling = `${root}-sibling`;
  await Promise.all([fs.mkdir(root), fs.mkdir(other), fs.mkdir(sibling)]);
  const roots = {'123': root, '456': other, '789': sibling};
  const runner = async (_file, args) => {
    if (args.includes('-iTCP')) return listing;
    const pid = args[args.indexOf('-p') + 1];
    return `p${pid}\nfcwd\nn${roots[pid] || ''}\n`;
  };
  const discovered = await workspaceOrigins(await fs.realpath(root), runner);
  assert.deepEqual(discovered, [
    'http://127.0.0.1:8081',
    'http://127.0.0.1:9229',
    'http://localhost:8081',
    'http://localhost:9229',
  ]);
  assert.ok(!discovered.includes('http://127.0.0.1:5432'));
  assert.ok(!discovered.includes('http://127.0.0.1:3000'));
});

test('detection failure fails closed', async () => {
  assert.deepEqual(await workspaceOrigins('/tmp/workspace', async () => { throw new Error('lsof unavailable'); }), []);
});
