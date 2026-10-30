/** Per-workspace, user-visible artifacts kept outside the application cache. */
import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

export type ArtifactInfo = {
  artifact_id: string;
  sha256: string;
  created_at: string;
  url: string;
  title: string;
  width?: number;
  height?: number;
  shared: boolean;
};

export type ScreenshotInput = {
  url?: string;
  title?: string;
  width?: number;
  height?: number;
  conversationId?: string;
  shared?: boolean;
};

const artifactIdPattern = /^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$/;

function sessionPath(root: string, workspace: string) {
  return path.join(root, '.sovren', 'artifacts', workspace);
}

function safeArtifactId(value: string) {
  if (!artifactIdPattern.test(value) || value.includes('..')) throw new Error('Invalid artifact ID.');
  return value;
}

async function writeJson(file: string, value: unknown) {
  const temporary = file + '.' + randomUUID();
  await fs.writeFile(temporary, JSON.stringify(value, null, 2), { mode: 0o600, flag: 'wx' });
  await fs.rename(temporary, file);
}

async function readJson<T>(file: string): Promise<T | null> {
  try {
    return JSON.parse(await fs.readFile(file, 'utf8')) as T;
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null;
    throw error;
  }
}

async function ensureArtifactRoot(root: string) {
  const sovren = path.join(root, '.sovren');
  await fs.mkdir(sovren, { recursive: true, mode: 0o700 });
  const ignore = path.join(sovren, '.gitignore');
  try {
    await fs.writeFile(ignore, '*\n', { mode: 0o600, flag: 'wx' });
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'EEXIST') throw error;
  }
}

export class ArtifactStore {
  async saveScreenshot(workspace: string, root: string, bytes: Buffer, input: ScreenshotInput = {}): Promise<ArtifactInfo> {
    if (!/^[a-f\d-]{36}$/i.test(workspace)) throw new Error('Invalid artifact workspace.');
    if (!bytes.length || bytes.length > 240_000) throw new Error('Screenshot artifact is empty or too large.');
    await ensureArtifactRoot(root);
    const base = sessionPath(root, workspace);
    const screenshots = path.join(base, 'screenshots');
    await fs.mkdir(screenshots, { recursive: true, mode: 0o700 });
    const sha256 = createHash('sha256').update(bytes).digest('hex');
    const createdAt = new Date();
    const stamp = createdAt.toISOString().replace(/[:.]/g, '-');
    const artifactId = `${stamp}-${sha256.slice(0, 8)}.jpg`;
    const file = path.join(screenshots, artifactId);
    await fs.writeFile(file, bytes, { mode: 0o600, flag: 'wx' });
    const artifact: ArtifactInfo = {
      artifact_id: artifactId,
      sha256,
      created_at: createdAt.toISOString(),
      url: input.url || '',
      title: input.title || '',
      ...(Number.isInteger(input.width) ? { width: input.width } : {}),
      ...(Number.isInteger(input.height) ? { height: input.height } : {}),
      shared: input.shared === true,
    };
    const indexFile = path.join(base, 'index.json');
    const existing = await readJson<{ artifacts?: ArtifactInfo[] }>(indexFile);
    const artifacts = [artifact, ...(existing?.artifacts || [])].slice(0, 50);
    await writeJson(indexFile, { artifacts });
    await writeJson(path.join(base, 'latest.json'), artifact);

    const sessionFile = path.join(base, 'session.json');
    const previous = await readJson<{
      workspace_id?: string; repository?: string; created_at?: string;
      updated_at?: string; conversation_ids?: string[];
    }>(sessionFile);
    const conversationId = typeof input.conversationId === 'string' ? input.conversationId : '';
    const conversationIds = [...new Set([...(previous?.conversation_ids || []), ...(conversationId ? [conversationId] : [])])];
    await writeJson(sessionFile, {
      workspace_id: workspace,
      repository: path.basename(root),
      created_at: previous?.created_at || createdAt.toISOString(),
      updated_at: createdAt.toISOString(),
      conversation_ids: conversationIds,
    });
    return artifact;
  }

  async list(workspace: string, root: string): Promise<ArtifactInfo[]> {
    safeArtifactId(workspace);
    const index = await readJson<{ artifacts?: ArtifactInfo[] }>(path.join(sessionPath(root, workspace), 'index.json'));
    return (index?.artifacts || []).filter(item => artifactIdPattern.test(item.artifact_id));
  }

  async latest(workspace: string, root: string): Promise<ArtifactInfo | null> {
    safeArtifactId(workspace);
    return readJson<ArtifactInfo>(path.join(sessionPath(root, workspace), 'latest.json'));
  }

  async read(workspace: string, root: string, artifactId: string): Promise<{ artifact: ArtifactInfo; image_data: string }> {
    safeArtifactId(workspace);
    const id = safeArtifactId(artifactId);
    const base = sessionPath(root, workspace);
    const artifact = (await this.list(workspace, root)).find(item => item.artifact_id === id);
    if (!artifact) throw new Error('Artifact not found.');
    const bytes = await fs.readFile(path.join(base, 'screenshots', id));
    if (createHash('sha256').update(bytes).digest('hex') !== artifact.sha256) throw new Error('Artifact checksum mismatch.');
    return { artifact, image_data: `data:image/jpeg;base64,${bytes.toString('base64')}` };
  }

  async pathFor(workspace: string, root: string, artifactId: string): Promise<string> {
    safeArtifactId(workspace);
    const id = safeArtifactId(artifactId);
    const artifact = (await this.list(workspace, root)).find(item => item.artifact_id === id);
    if (!artifact) throw new Error('Artifact not found.');
    return path.join(sessionPath(root, workspace), 'screenshots', id);
  }
}
