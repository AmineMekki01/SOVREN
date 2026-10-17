const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const os = require('node:os');
const {execFile} = require('node:child_process');
const {promisify} = require('node:util');
const {LocalFiles} = require('../.test-build/local-files.js');
const exec = promisify(execFile);
const project = require('../../coding-runner/tests/fixtures/tooling-project.json');

async function fixture(t) {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-tooling-'));
  t.after(() => fs.rm(temporary, {recursive: true, force: true}));
  const root = await fs.realpath(temporary);
  for (const [name, content] of Object.entries(project)) {
    await fs.mkdir(path.dirname(path.join(root, name)), {recursive: true});
    await fs.writeFile(path.join(root, name), content);
  }
  await exec('git', ['init', '-q', root]);
  return {root, files: new LocalFiles(root, path.join(root, '.baseline'))};
}

test('native tooling inventories only selected and ancestor metadata without running project code', async t => {
  const {root, files} = await fixture(t);
  await fs.writeFile(path.join(root, 'frontend/.npmrc'), '//registry.example/:_authToken=not-for-the-model');
  await fs.mkdir(path.join(root, 'other'));
  await fs.writeFile(path.join(root, 'other/package.json'), '{"name":"other"}');
  const result = await files.operate({operation: 'tooling', cwd: 'frontend'}, async () => {throw new Error('No commands allowed');});
  assert.equal(result.cwd, 'frontend');
  assert.deepEqual(result.issues, []);
  const inventory = Object.fromEntries(result.files.map(file => [file.path, file]));
  assert.equal(inventory['frontend/package.json'].content, project['frontend/package.json']);
  assert.match(inventory['frontend/package.json'].sha256, /^[a-f0-9]{64}$/);
  assert.equal(inventory['frontend/package-lock.json'].content, undefined);
  assert.equal(inventory['package.json'].content, project['package.json']);
  assert.equal(inventory['pyproject.toml'].content, project['pyproject.toml']);
  assert.equal(inventory['uv.lock'].content, undefined);
  assert.equal(inventory['frontend/.npmrc'], undefined);
  assert.equal(inventory['other/package.json'], undefined);
  await assert.rejects(fs.access(path.join(root, 'frontend/should-not-exist')));
  assert.equal(await fs.readFile(path.join(root, 'frontend/package.json'), 'utf8'), project['frontend/package.json']);
});

test('tooling rejects unsafe directories and reports unavailable or oversized metadata', async t => {
  const {root, files} = await fixture(t);
  for (const cwd of ['../outside', '/tmp', '.git', 'missing']) {
    await assert.rejects(files.operate({operation: 'tooling', cwd}, async () => true));
  }
  await fs.unlink(path.join(root, 'frontend/package.json'));
  await fs.symlink(path.join(root, 'package.json'), path.join(root, 'frontend/package.json'));
  const linked = await files.operate({operation: 'tooling', cwd: 'frontend'}, async () => true);
  assert.ok(linked.issues.some(issue => issue.path === 'frontend/package.json' && issue.code === 'metadata_unavailable'));
  assert.equal(linked.files.some(file => file.path === 'frontend/package.json'), false);
  await fs.unlink(path.join(root, 'frontend/package.json'));
  await fs.writeFile(path.join(root, 'frontend/package.json'), 'x'.repeat(64001));
  const large = await files.operate({operation: 'tooling', cwd: 'frontend'}, async () => true);
  assert.equal(large.truncated, true);
  assert.ok(large.issues.some(issue => issue.path === 'frontend/package.json' && issue.code === 'metadata_limit'));
});

test('tooling distinguishes existing ignored metadata and enforces the aggregate read bound', async t => {
  const {root, files} = await fixture(t);
  await fs.writeFile(path.join(root, '.gitignore'), 'frontend/package.json\n');
  const ignored = await files.operate({operation: 'tooling', cwd: 'frontend'}, async () => true);
  assert.ok(ignored.issues.some(issue => issue.code === 'file_ignored'));
  await fs.unlink(path.join(root, '.gitignore'));
  await fs.mkdir(path.join(root, 'frontend/src'));
  for (const name of ['package.json', 'frontend/package.json', 'frontend/src/package.json']) {
    await fs.writeFile(path.join(root, name), 'x'.repeat(63000));
  }
  const bounded = await files.operate({operation: 'tooling', cwd: 'frontend/src'}, async () => true);
  assert.equal(bounded.truncated, true);
  assert.ok(bounded.files.reduce((size, file) => size + Buffer.byteLength(file.content || ''), 0) <= 128000);
});

test('the real npm resolver rejects peer and engine conflicts without installing or running scripts', async t => {
  const temporary = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-resolution-'));
  t.after(() => fs.rm(temporary, {recursive: true, force: true}));
  const env = {...process.env, npm_config_cache: path.join(temporary, 'cache'),
    npm_config_userconfig: path.join(temporary, 'user.npmrc'), npm_config_globalconfig: path.join(temporary, 'global.npmrc'),
    npm_config_legacy_peer_deps: 'false', npm_config_force: 'false'};
  await fs.writeFile(env.npm_config_userconfig, '');
  await fs.writeFile(env.npm_config_globalconfig, '');
  async function pack(folder, manifest) {
    const cwd = path.join(temporary, folder);
    await fs.mkdir(cwd);
    await fs.writeFile(path.join(cwd, 'package.json'), JSON.stringify(manifest));
    const packed = await exec('npm', ['pack', '--offline', '--ignore-scripts', '--json'], {cwd, env, timeout: 20000});
    return 'file:' + path.join(cwd, JSON.parse(packed.stdout)[0].filename);
  }
  const bundler = await pack('bundler', {name: 'sovren-fixture-bundler', version: '5.0.0'});
  const incompatible = await pack('incompatible', {name: 'sovren-fixture-runner', version: '1.0.0', peerDependencies: {'sovren-fixture-bundler': '^6.0.0'}});
  const compatible = await pack('compatible', {name: 'sovren-fixture-runner', version: '1.0.1', peerDependencies: {'sovren-fixture-bundler': '^5.0.0'}});
  const cwd = path.join(temporary, 'app');
  await fs.mkdir(cwd);
  const args = ['install', '--dry-run', '--ignore-scripts', '--engine-strict', '--offline', '--audit=false', '--fund=false', '--package-lock=false'];
  async function write(runner, engines) {
    const manifest = JSON.stringify({name: 'sovren-fixture-app', version: '1.0.0', engines,
      scripts: {postinstall: 'touch should-not-run'}, dependencies: {'sovren-fixture-bundler': bundler, 'sovren-fixture-runner': runner}});
    await fs.writeFile(path.join(cwd, 'package.json'), manifest);
    return manifest;
  }
  await write(incompatible);
  await assert.rejects(exec('npm', args, {cwd, env, timeout: 20000}), error => /ERESOLVE/.test(error.stderr));
  await write(compatible, {node: '>=999.0.0'});
  await assert.rejects(exec('npm', args, {cwd, env, timeout: 20000}), error => /EBADENGINE/.test(error.stderr));
  const before = await write(compatible);
  await exec('npm', args, {cwd, env, timeout: 20000});
  assert.equal(await fs.readFile(path.join(cwd, 'package.json'), 'utf8'), before);
  for (const name of ['package-lock.json', 'node_modules', 'should-not-run']) await assert.rejects(fs.access(path.join(cwd, name)));
});
