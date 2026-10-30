/** Per-workspace artifact storage contract; no Electron or network. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {ArtifactStore} = require('../.test-build/artifacts.js');

const workspace = '00000000-0000-4000-8000-000000000001';

test('screenshots are saved per workspace, indexed, and ignored by Git', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-artifacts-'));
  t.after(() => fs.rm(root, {recursive: true, force: true}));
  const store = new ArtifactStore();
  const bytes = Buffer.from([255, 216, 255, 224, 0, 1]);
  const artifact = await store.saveScreenshot(workspace, root, bytes, {
    url: 'http://127.0.0.1:8081/', title: 'Morrow', width: 320, height: 800,
    conversationId: 'conversation-1', shared: false,
  });
  assert.match(artifact.artifact_id, /^\d{4}-\d\d-\d\dT.*-[\da-f]{8}\.jpg$/);
  assert.equal(artifact.sha256.length, 64);
  assert.equal(artifact.shared, false);
  assert.equal(await fs.readFile(path.join(root, '.sovren', '.gitignore'), 'utf8'), '*\n');
  const session = JSON.parse(await fs.readFile(path.join(root, '.sovren', 'artifacts', workspace, 'session.json'), 'utf8'));
  assert.deepEqual(session.conversation_ids, ['conversation-1']);
  assert.equal(session.repository, path.basename(root));
  const latest = JSON.parse(await fs.readFile(path.join(root, '.sovren', 'artifacts', workspace, 'latest.json'), 'utf8'));
  assert.equal(latest.artifact_id, artifact.artifact_id);
  assert.deepEqual(await store.list(workspace, root), [artifact]);
  const read = await store.read(workspace, root, artifact.artifact_id);
  assert.equal(read.image_data, 'data:image/jpeg;base64,/9j/4AAB');
  assert.equal(await store.pathFor(workspace, root, artifact.artifact_id), path.join(root, '.sovren', 'artifacts', workspace, 'screenshots', artifact.artifact_id));
});

test('artifact IDs cannot escape the workspace and checksums are verified', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-artifacts-'));
  t.after(() => fs.rm(root, {recursive: true, force: true}));
  const store = new ArtifactStore();
  await assert.rejects(store.read(workspace, root, '../latest.jpg'), /Invalid artifact ID/);
  await assert.rejects(store.read(workspace, root, 'missing.jpg'), /Artifact not found/);
  const artifact = await store.saveScreenshot(workspace, root, Buffer.from([1, 2, 3]), {shared: true});
  await fs.writeFile(path.join(root, '.sovren', 'artifacts', workspace, 'screenshots', artifact.artifact_id), Buffer.from([9, 9, 9]));
  await assert.rejects(store.read(workspace, root, artifact.artifact_id), /checksum mismatch/);
});
