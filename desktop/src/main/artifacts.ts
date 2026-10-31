/** User-visible artifacts stored under Documents/Sovren/sessions/<workspace>. */
import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';

export type ArtifactKind = 'screenshot' | 'document' | 'file' | string;

export type ArtifactInfo = {
  artifact_id: string;
  kind: ArtifactKind;
  mime: string;
  bytes: number;
  sha256: string;
  created_at: string;
  url: string;
  title: string;
  width?: number;
  height?: number;
  shared: boolean;
};

export type ArtifactInput = {
  kind?: ArtifactKind;
  mime?: string;
  extension?: string;
  url?: string;
  title?: string;
  width?: number;
  height?: number;
  conversationId?: string;
  shared?: boolean;
};

const artifactIdPattern = /^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$/;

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

function extensionFor(kind: ArtifactKind, mime: string, explicit?: string) {
  if (explicit && /^[a-z0-9]{1,10}$/i.test(explicit)) return explicit.toLowerCase();
  if (mime === 'image/jpeg') return 'jpg';
  if (mime === 'image/png') return 'png';
  if (mime === 'application/pdf') return 'pdf';
  if (kind === 'screenshot') return 'jpg';
  return 'bin';
}

export class ArtifactStore {
  constructor(private base: string) {}

  private sessionPath(workspace: string) {
    return path.join(this.base, 'sessions', workspace);
  }

  async saveArtifact(
    workspace: string,
    repositoryRoot: string,
    bytes: Buffer,
    input: ArtifactInput = {},
  ): Promise<ArtifactInfo> {
    if (!/^[a-f\d-]{36}$/i.test(workspace)) throw new Error('Invalid artifact workspace.');
    if (!bytes.length || bytes.length > 10_000_000) throw new Error('Artifact is empty or too large.');
    const base = this.sessionPath(workspace);
    const kind = input.kind || 'file';
    const mime = input.mime || 'application/octet-stream';
    const category = kind === 'screenshot' ? 'screenshots' : 'documents';
    const artifacts = path.join(base, 'artifacts', category);
    await fs.mkdir(artifacts, { recursive: true, mode: 0o700 });
    const sha256 = createHash('sha256').update(bytes).digest('hex');
    const createdAt = new Date();
    const stamp = createdAt.toISOString().replace(/[:.]/g, '-');
    const extension = extensionFor(kind, mime, input.extension);
    const artifactId = `${stamp}-${sha256.slice(0, 8)}.${extension}`;
    const file = path.join(artifacts, artifactId);
    await fs.writeFile(file, bytes, { mode: 0o600, flag: 'wx' });
    const artifact: ArtifactInfo = {
      artifact_id: artifactId,
      kind,
      mime,
      bytes: bytes.length,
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
    const rows = [artifact, ...(existing?.artifacts || [])].slice(0, 100);
    await writeJson(indexFile, { artifacts: rows });
    await writeJson(path.join(base, 'latest.json'), artifact);

    const sessionFile = path.join(base, 'session.json');
    const previous = await readJson<{
      workspace_id?: string; repository?: string; created_at?: string;
      updated_at?: string; conversation_ids?: string[]; schema_version?: number;
    }>(sessionFile);
    const conversationId = typeof input.conversationId === 'string' ? input.conversationId : '';
    const conversationIds = [...new Set([...(previous?.conversation_ids || []), ...(conversationId ? [conversationId] : [])])];
    await writeJson(sessionFile, {
      schema_version: 1,
      workspace_id: workspace,
      repository: path.basename(repositoryRoot),
      created_at: previous?.created_at || createdAt.toISOString(),
      updated_at: createdAt.toISOString(),
      conversation_ids: conversationIds,
    });
    return artifact;
  }

  async saveScreenshot(workspace: string, repositoryRoot: string, bytes: Buffer, input: ArtifactInput = {}): Promise<ArtifactInfo> {
    return this.saveArtifact(workspace, repositoryRoot, bytes, {
      ...input, kind: 'screenshot', mime: 'image/jpeg', extension: 'jpg',
    });
  }

  async list(workspace: string): Promise<ArtifactInfo[]> {
    safeArtifactId(workspace);
    const index = await readJson<{ artifacts?: ArtifactInfo[] }>(path.join(this.sessionPath(workspace), 'index.json'));
    return (index?.artifacts || [])
      .filter(item => artifactIdPattern.test(item.artifact_id))
      .map(item => {
        const {kind, mime, bytes, ...rest} = item;
        return {...rest, kind: kind || 'screenshot', mime: mime || 'image/jpeg', bytes: bytes || 0};
      });
  }

  async latest(workspace: string): Promise<ArtifactInfo | null> {
    safeArtifactId(workspace);
    return readJson<ArtifactInfo>(path.join(this.sessionPath(workspace), 'latest.json'));
  }

  async read(workspace: string, artifactId: string): Promise<{ artifact: ArtifactInfo; image_data: string }> {
    safeArtifactId(workspace);
    const id = safeArtifactId(artifactId);
    const base = this.sessionPath(workspace);
    const artifact = (await this.list(workspace)).find(item => item.artifact_id === id);
    if (!artifact) throw new Error('Artifact not found.');
    const category = artifact.kind === 'screenshot' ? 'screenshots' : 'documents';
    const bytes = await fs.readFile(path.join(base, 'artifacts', category, id));
    if (createHash('sha256').update(bytes).digest('hex') !== artifact.sha256) throw new Error('Artifact checksum mismatch.');
    return { artifact, image_data: `data:${artifact.mime || 'application/octet-stream'};base64,${bytes.toString('base64')}` };
  }

  sessionPathFor(workspace: string): string {
    safeArtifactId(workspace);
    return this.sessionPath(workspace);
  }

  async pathFor(workspace: string, artifactId: string): Promise<string> {
    safeArtifactId(workspace);
    const id = safeArtifactId(artifactId);
    const artifact = (await this.list(workspace)).find(item => item.artifact_id === id);
    if (!artifact) throw new Error('Artifact not found.');
    return path.join(this.sessionPath(workspace), 'artifacts', artifact.kind === 'screenshot' ? 'screenshots' : 'documents', id);
  }
}
