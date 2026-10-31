/** User-visible artifact storage contract; no Electron or network. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const {ArtifactStore} = require('../.test-build/artifacts.js');

const workspace = '00000000-0000-4000-8000-000000000001';

test('artifacts are saved per workspace under Documents/Sovren with a typed index', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-artifacts-'));
  t.after(() => fs.rm(root, {recursive: true, force: true}));
  const base = path.join(root, 'Documents', 'Sovren');
  const store = new ArtifactStore(base);
  const bytes = Buffer.from([255, 216, 255, 224, 0, 1]);
  const artifact = await store.saveScreenshot(workspace, root, bytes, {
    url: 'http://127.0.0.1:8081/', title: 'Morrow', width: 320, height: 800,
    conversationId: 'conversation-1', shared: false,
  });
  assert.match(artifact.artifact_id, /^\d{4}-\d\d-\d\dT.*-[\da-f]{8}\.jpg$/);
  assert.equal(artifact.kind, 'screenshot');
  assert.equal(artifact.mime, 'image/jpeg');
  assert.equal(artifact.bytes, bytes.length);
  assert.equal(artifact.sha256.length, 64);
  assert.equal(artifact.shared, false);
  const sessionDir = path.join(base, 'sessions', workspace);
  assert.equal(store.sessionPathFor(workspace), sessionDir);
  const session = JSON.parse(await fs.readFile(path.join(sessionDir, 'session.json'), 'utf8'));
  assert.equal(session.schema_version, 1);
  assert.deepEqual(session.conversation_ids, ['conversation-1']);
  assert.equal(session.repository, path.basename(root));
  const latest = JSON.parse(await fs.readFile(path.join(sessionDir, 'latest.json'), 'utf8'));
  assert.equal(latest.artifact_id, artifact.artifact_id);
  assert.deepEqual(await store.list(workspace), [artifact]);
  const read = await store.read(workspace, artifact.artifact_id);
  assert.equal(read.image_data, 'data:image/jpeg;base64,/9j/4AAB');
  assert.equal(await store.pathFor(workspace, artifact.artifact_id), path.join(sessionDir, 'artifacts', 'screenshots', artifact.artifact_id));
  await assert.rejects(fs.access(path.join(root, '.sovren')), /ENOENT/);
});

test('generic artifacts keep a type and MIME and cannot escape the workspace', async t => {
  const root = await fs.mkdtemp(path.join(os.tmpdir(), 'sovren-artifacts-'));
  t.after(() => fs.rm(root, {recursive: true, force: true}));
  const store = new ArtifactStore(path.join(root, 'Sovren'));
  await assert.rejects(store.read(workspace, '../latest.jpg'), /Invalid artifact ID/);
  await assert.rejects(store.read(workspace, 'missing.jpg'), /Artifact not found/);
  const pdf = await store.saveArtifact(workspace, root, Buffer.from('%PDF-1.4'), {
    kind: 'document', mime: 'application/pdf', extension: 'pdf', title: 'Audit report',
  });
  assert.equal(pdf.artifact_id.endsWith('.pdf'), true);
  assert.equal(pdf.kind, 'document');
  assert.equal((await store.read(workspace, pdf.artifact_id)).image_data, 'data:application/pdf;base64,JVBERi0xLjQ=');
  const screenshot = await store.saveScreenshot(workspace, root, Buffer.from([1, 2, 3]), {shared: true});
  await fs.writeFile(path.join(root, 'Sovren', 'sessions', workspace, 'artifacts', 'screenshots', screenshot.artifact_id), Buffer.from([9, 9, 9]));
  await assert.rejects(store.read(workspace, screenshot.artifact_id), /checksum mismatch/);
});
