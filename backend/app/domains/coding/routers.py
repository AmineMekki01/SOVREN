"""User-facing coding setup and review. No endpoint executes a user command."""
import asyncio
import uuid
from datetime import datetime, timezone, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Path, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from sqlalchemy import func, select
import httpx

from app.api.deps import CurrentUser, DbSession
from app.core.tenant_settings_cache import get_tenant_runtime
from app.domains.agents.runtime.catalogue import models_for_profile
from app.domains.coding import service
from app.domains.coding.git_provider import GitProvider
from app.domains.connectors.services.credentials import encrypt_credentials
from app.models import AgentSettings, ChatAttachment, Connector
from app.models.coding_workspace import CodingArtifact, CodingOperation, CodingProjectRepository, CodingWorkspace, PersonalCodingRepository

router = APIRouter(prefix='/coding', tags=['coding'])


class StartWorkspace(BaseModel):
    model_config = ConfigDict(extra='forbid')
    agent_slug: str = Field(min_length=1, max_length=100)
    connector_id: uuid.UUID | None = None
    personal_repository_id: uuid.UUID | None = None

    @model_validator(mode='after')
    def single_connection(self):
        if (self.connector_id is None) == (self.personal_repository_id is None):
            raise ValueError('Choose exactly one repository connection.')
        return self


async def available_agents(db, user):
    rows = list(await db.scalars(select(AgentSettings).where(
        AgentSettings.agent_type == 'coding', AgentSettings.is_published.is_(True),
        AgentSettings.tenant_id == user.tenant_id,
    )))
    result = []
    for row in rows:
        try:
            result.append(await service.agent_access(db, user, row.slug))
        except HTTPException:
            continue
    return result


@router.get('/agents')
async def agents(user: CurrentUser, db: DbSession):
    return [{'slug': row.slug, 'name': row.name, 'model_id': row.llm_model}
            for row in await available_agents(db, user)]


@router.get('/models')
async def models(user: CurrentUser, db: DbSession):
    """Models the current tenant may pick for a coding session."""
    runtime = await get_tenant_runtime(db, user.tenant_id)
    return [
        {
            'id': entry.id, 'label': entry.label,
            'provider': entry.litellm_model.split('/', 1)[0],
            'context_window': entry.context_window,
            'reasoning_efforts': list(entry.reasoning_efforts),
            'default_reasoning_effort': entry.default_reasoning_effort,
        }
        for entry in models_for_profile(
            runtime.sovereignty_profile, only_available=True,
            include_sovereign=runtime.include_sovereign_models,
        )
    ]


@router.get('/repositories')
async def repositories(user: CurrentUser, db: DbSession):
    agents = await available_agents(db, user)
    connectors = list(await db.scalars(select(Connector).where(Connector.connector_type == 'git', Connector.tenant_id == user.tenant_id)))
    personal = list(await db.scalars(select(PersonalCodingRepository).where(
        PersonalCodingRepository.user_id == user.id, PersonalCodingRepository.tenant_id == user.tenant_id,
        PersonalCodingRepository.enabled.is_(True),
    )))
    result = []
    for agent in agents:
        for connector in connectors:
            if connector.slug in (agent.connected_connectors or []):
                try:
                    await service.connector_access(db, user, agent, connector.id)
                    result.append(service.describe_repository(connector, agent))
                except HTTPException:
                    continue
        result.extend(service.describe_repository(row, agent) for row in personal)
    active = (await db.scalars(select(CodingWorkspace).where(CodingWorkspace.user_id == user.id,
              CodingWorkspace.tenant_id == user.tenant_id, CodingWorkspace.execution_kind == 'local',
              CodingWorkspace.status.in_(['ready', 'provisioning', 'publishing', 'transferring'])))).all()
    owners = {str(row.personal_repository_id): str(row.conversation_id) for row in active}
    return [{**row, 'active_conversation_id': owners.get(str(row['id']))} for row in result]


@router.put('/conversations/{conversation_id}/workspace')
async def start(conversation_id: uuid.UUID, body: StartWorkspace, user: CurrentUser, db: DbSession):
    return await service.create_workspace(db, user, conversation_id, body.agent_slug, body.connector_id, body.personal_repository_id)


@router.get('/conversations/{conversation_id}/workspace')
async def workspace(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row, _ = await service.workspace_access(db, user, conversation_id, statuses=('provisioning', 'ready', 'publishing', 'failed', 'closed', 'transferring'))
    operations = list(await db.scalars(select(CodingOperation).where(CodingOperation.workspace_id == row.id, CodingOperation.tenant_id == user.tenant_id).order_by(CodingOperation.created_at.desc()).limit(30)))
    return {**service.describe(row), **await service.local_git_state(db, row), 'operations': [{'id': str(op.id), 'operation': op.operation, 'detail': op.detail, 'status': op.status, 'result': op.result, 'created_at': op.created_at} for op in operations]}


@router.get('/conversations/{conversation_id}/messages/{message_id}/actions/{call_id}')
async def action_evidence(conversation_id: uuid.UUID, message_id: uuid.UUID,
                          user: CurrentUser, db: DbSession,
                          call_id: str = Path(min_length=1, max_length=200),
                          start_char: int = Query(0, ge=0, le=2_000_000),
                          max_chars: int = Query(24000, ge=1000, le=32000)):
    from app.domains.coding.evidence import read_action_evidence
    return await read_action_evidence(db, user, conversation_id, message_id, call_id, start_char, max_chars)


@router.get('/conversations/{conversation_id}/review')
async def review(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row, _ = await service.workspace_access(db, user, conversation_id)
    return await service.operate(user.id, user.tenant_id, conversation_id, row.agent_slug, {'operation': 'review'})


@router.get('/conversations/{conversation_id}/usage')
async def usage(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    await service.owned_conversation(db, user, conversation_id)
    from app.domains.usage.services.conversation_usage import conversation_usage
    return await conversation_usage(db, user.tenant_id, conversation_id, staff=bool(user.is_platform_staff))


@router.get('/conversations/{conversation_id}/artifacts')
async def artifacts(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    await service.owned_conversation(db, user, conversation_id)
    uploads = list(await db.scalars(select(ChatAttachment).where(
        ChatAttachment.tenant_id == user.tenant_id,
        ChatAttachment.conversation_id == conversation_id,
        ChatAttachment.user_id == user.id,
    ).order_by(ChatAttachment.created_at.desc()).limit(100)))
    generated = list(await db.scalars(select(CodingArtifact).where(
        CodingArtifact.tenant_id == user.tenant_id,
        CodingArtifact.conversation_id == conversation_id,
        CodingArtifact.user_id == user.id,
        CodingArtifact.deleted_at.is_(None),
    ).order_by(CodingArtifact.created_at.desc()).limit(100)))
    return {
        'uploads': [{
            'id': str(row.id), 'origin': 'user', 'filename': row.filename,
            'mime_type': row.mime_type, 'file_size': row.file_size,
            'extraction_status': row.extraction_status, 'created_at': row.created_at,
        } for row in uploads],
        'generated': [{
            'id': str(row.id), 'artifact_id': row.artifact_id, 'origin': 'agent',
            'kind': row.kind, 'mime_type': row.mime_type, 'file_size': row.file_size,
            'sha256': row.sha256, 'shared': row.shared, 'created_at': row.created_at,
            'content_url': f'/api/coding/artifacts/{row.id}/content',
        } for row in generated],
    }


@router.get('/artifacts/{artifact_id}/content')
async def artifact_content(artifact_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row = await db.scalar(select(CodingArtifact).where(
        CodingArtifact.id == artifact_id,
        CodingArtifact.tenant_id == user.tenant_id,
        CodingArtifact.user_id == user.id,
        CodingArtifact.shared.is_(True),
        CodingArtifact.deleted_at.is_(None),
    ))
    if row is None:
        raise HTTPException(404, 'Shared artifact not found.')
    await service.owned_conversation(db, user, row.conversation_id)
    from app.clients.s3 import presigned_get_url
    from app.domains.connectors.services.s3_client import build_s3_client
    client = await build_s3_client(db)
    if client is None:
        raise HTTPException(503, 'Artifact storage is not configured.')
    url = await asyncio.to_thread(presigned_get_url, client, row.s3_bucket, row.s3_key, 300)
    return RedirectResponse(url, status_code=307)


class HandoffWorkspace(BaseModel):
    expected_workspace_id: uuid.UUID
    expected_generation: int = Field(ge=1)


@router.post('/conversations/{conversation_id}/workspace/handoff')
async def handoff_workspace(conversation_id: uuid.UUID, body: HandoffWorkspace, user: CurrentUser, db: DbSession):
    from app.domains.coding.ownership import handoff
    return await handoff(db, user, conversation_id, body.expected_workspace_id, body.expected_generation)


@router.get('/local-repositories/{repository_id}/worktree-source')
async def worktree_source(repository_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row = await db.scalar(select(PersonalCodingRepository).where(PersonalCodingRepository.id == repository_id,
                          PersonalCodingRepository.tenant_id == user.tenant_id, PersonalCodingRepository.user_id == user.id,
                          PersonalCodingRepository.enabled.is_(True)))
    if row is None or row.config.get('provider') != 'local':
        raise HTTPException(404, 'Local repository not found')
    return {'grant_id': row.config['grant_id']}


@router.get('/conversations/{conversation_id}/jobs')
async def command_jobs(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row, _ = await service.workspace_access(db, user, conversation_id)
    if row.execution_kind == 'local':
        raise HTTPException(422, 'Use the connected desktop to inspect local jobs.')
    result = await service.executor('GET', f'/workspaces/{row.id}/jobs')
    await db.refresh(user)
    if not user.is_active:
        raise HTTPException(403, 'Access was revoked.')
    await service.workspace_access(db, user, conversation_id)
    return result


@router.post('/conversations/{conversation_id}/jobs/{job_id}/cancel')
async def cancel_job(conversation_id: uuid.UUID, job_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row, _ = await service.workspace_access(db, user, conversation_id)
    if row.execution_kind == 'local':
        raise HTTPException(422, 'Use the connected desktop to stop local jobs.')
    return await service.operate(user.id, user.tenant_id, conversation_id, row.agent_slug,
                                 {'operation': 'command_cancel', 'job_id': str(job_id)})


@router.delete('/conversations/{conversation_id}/workspace')
async def close(conversation_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row, repo = await service.workspace_access(db, user, conversation_id)
    if repo.config.get('provider') == 'local':
        from app.domains.coding.local import dispatch
        result = await dispatch(db, row, {'operation': 'close'})
        if result.get('error'):
            raise HTTPException(422, result['error'])
    else:
        await service.executor('DELETE', f'/workspaces/{row.id}')
    row.status = 'closed'
    await db.commit()
    return {'status': 'closed'}


class PublishReview(BaseModel):
    revision: str
    title: str
    description: str = ''
    confirm: bool = False


@router.post('/conversations/{conversation_id}/review-requests')
async def publish(conversation_id: uuid.UUID, body: PublishReview, user: CurrentUser, db: DbSession):
    from sqlalchemy import update
    from app.models.coding_workspace import CodingWorkspace
    from app.domains.coding.git_provider import GitProvider
    if not body.confirm or not body.title.strip() or len(body.title) > 200 or len(body.description) > 12_000:
        raise HTTPException(422, 'Confirm the reviewed changes and supply a title up to 200 characters.')
    row, connector = await service.workspace_access(db, user, conversation_id, statuses=('ready', 'publishing'))
    if connector.config.get('provider') == 'local':
        raise HTTPException(409, 'Local changes stay in your checkout. Review them in your editor; remote publication is not supported for local folders.')
    now = datetime.now(timezone.utc)
    if row.status == 'publishing':
        began = row.publication_started_at
        if began is not None and began.tzinfo is None:
            began = began.replace(tzinfo=timezone.utc)
        if began and now - began < timedelta(minutes=10):
            raise HTTPException(409, 'Publication is in progress. Refresh to inspect the outcome.')
        if row.publication_revision != body.revision:
            raise HTTPException(409, 'An earlier publication outcome is unknown. Retry that exact reviewed revision first.')
        row.status = 'ready'
        await db.commit()
    if row.review_url:
        if row.publication_revision != body.revision:
            raise HTTPException(409, 'A review request already exists for another revision. Start a new coding session for additional changes.')
        return {'url': row.review_url}
    claimed = await db.execute(update(CodingWorkspace).where(CodingWorkspace.id == row.id, CodingWorkspace.status == 'ready').values(status='publishing', publication_started_at=now, publication_revision=body.revision))
    if claimed.rowcount != 1:
        raise HTTPException(409, 'Workspace is busy.')
    await db.commit()
    try:
        changes = await service.executor('POST', f'/workspaces/{row.id}/operations', {'operation': 'export'})
        if changes.get('error'):
            raise HTTPException(422, changes['error'])
        if changes['revision'] != body.revision or not changes['files']:
            raise HTTPException(409, 'Changes differ from the reviewed revision. Refresh the diff and review again.')
        await db.refresh(user)
        if not user.is_active:
            raise HTTPException(403, 'Access was revoked.')
        row, connector = await service.workspace_access(db, user, conversation_id, statuses=('publishing',))
        provider = GitProvider(connector.config, service.repository_credentials(connector))
        row.review_url = await provider.publish(row, changes, body.title.strip(), body.description)
        await db.commit()
        return {'url': row.review_url}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        row.status = 'ready'
        await db.commit()


@router.get('/projects/{project_id}/repositories')
async def project_repositories(project_id: uuid.UUID, user: CurrentUser, db: DbSession):
    from app.domains.chat.services.projects import get_owned_project
    from app.models.coding_workspace import CodingProjectRepository
    await get_owned_project(db, project_id, user.id, user.tenant_id)
    links = await db.scalars(select(CodingProjectRepository).where(CodingProjectRepository.project_id == project_id, CodingProjectRepository.user_id == user.id, CodingProjectRepository.tenant_id == user.tenant_id))
    result = []
    for link in links:
        try:
            agent = await service.agent_access(db, user, link.agent_slug)
            connector = await service.repository_access(db, user, agent, link.connector_id, link.personal_repository_id)
        except HTTPException:
            continue
        result.append(service.describe_repository(connector, agent))
    return result


@router.put('/projects/{project_id}/repositories')
async def connect_project(project_id: uuid.UUID, body: StartWorkspace, user: CurrentUser, db: DbSession):
    from app.domains.chat.services.projects import get_owned_project
    from app.models.coding_workspace import CodingProjectRepository
    await get_owned_project(db, project_id, user.id, user.tenant_id)
    agent = await service.agent_access(db, user, body.agent_slug)
    await service.repository_access(db, user, agent, body.connector_id, body.personal_repository_id)
    existing = await db.scalar(select(CodingProjectRepository).where(CodingProjectRepository.project_id == project_id, CodingProjectRepository.connector_id == body.connector_id, CodingProjectRepository.personal_repository_id == body.personal_repository_id, CodingProjectRepository.agent_slug == body.agent_slug, CodingProjectRepository.tenant_id == user.tenant_id, CodingProjectRepository.user_id == user.id))
    if not existing:
        db.add(CodingProjectRepository(tenant_id=user.tenant_id, user_id=user.id, project_id=project_id, connector_id=body.connector_id, personal_repository_id=body.personal_repository_id, agent_slug=body.agent_slug))
        await db.commit()
    return {'status': 'connected'}


class PersonalRepositoryCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    agent_slug: str = Field(min_length=1, max_length=100)
    name: str = Field(default='', max_length=200)
    provider: Literal['github', 'gitlab']
    repository: str = Field(min_length=1, max_length=300)
    default_branch: str = Field(default='main', min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=300)
    token: SecretStr = SecretStr('')


@router.post('/projects/{project_id}/personal-repositories', status_code=201)
async def create_personal_repository(project_id: uuid.UUID, body: PersonalRepositoryCreate, user: CurrentUser, db: DbSession):
    from app.domains.chat.services.projects import get_owned_project
    from app.domains.coding.git_provider import normalize_git_config
    await get_owned_project(db, project_id, user.id, user.tenant_id)
    agent = await service.agent_access(db, user, body.agent_slug)
    count = await db.scalar(select(func.count()).select_from(PersonalCodingRepository).where(
        PersonalCodingRepository.user_id == user.id, PersonalCodingRepository.tenant_id == user.tenant_id,
        PersonalCodingRepository.enabled.is_(True),
    ))
    if count >= 50:
        raise HTTPException(409, 'You have reached the limit of 50 personal repository connections.')
    value = {'provider': body.provider, 'repository': body.repository.strip(), 'default_branch': body.default_branch.strip()}
    if body.base_url:
        value['base_url'] = body.base_url.strip()
    try:
        config = normalize_git_config(value)
        credentials = {'token': body.token.get_secret_value()}
        provider = GitProvider(config, credentials)
        await provider.resolve_commit(config['default_branch'])
    except (ValueError, httpx.HTTPError) as exc:
        # Never return remote responses, signed locations, tokens or request URLs.
        raise HTTPException(422, 'Could not verify repository access. Check the Git host, repository path, branch and token permissions.') from exc
    row = PersonalCodingRepository(
        id=uuid.uuid4(), tenant_id=user.tenant_id, user_id=user.id,
        name=body.name.strip() or config['repository'], config=config,
        credentials_encrypted=encrypt_credentials(credentials),
    )
    db.add(row)
    await db.flush()
    db.add(CodingProjectRepository(
        tenant_id=user.tenant_id, user_id=user.id, project_id=project_id,
        personal_repository_id=row.id, agent_slug=agent.slug,
    ))
    await db.commit()
    return service.describe_repository(row, agent)


@router.delete('/personal-repositories/{repository_id}')
async def revoke_personal_repository(repository_id: uuid.UUID, user: CurrentUser, db: DbSession):
    row = await db.scalar(select(PersonalCodingRepository).where(
        PersonalCodingRepository.id == repository_id, PersonalCodingRepository.user_id == user.id,
        PersonalCodingRepository.tenant_id == user.tenant_id,
    ))
    if row is None:
        raise HTTPException(404, 'Personal repository connection not found.')
    row.enabled = False
    row.credentials_encrypted = encrypt_credentials({})
    await db.commit()
    return {'status': 'disconnected'}


class LocalRepositoryCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    agent_slug: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    branch: str = Field(default='', max_length=200)
    commit: str = Field(default='', max_length=64)
    git_status: Literal['none', 'unborn', 'ready'] = 'ready'
    grant_id: uuid.UUID
    device_id: uuid.UUID
    device_key: SecretStr

    @model_validator(mode='after')
    def valid_git_metadata(self):
        """Reject inconsistent Git metadata before saving a local folder grant."""
        if not service.local_git_metadata(self.model_dump()):
            raise ValueError('Git status must match the actual branch/commit metadata. Plain folders have neither; repositories without commits have a branch only.')
        return self


@router.post('/projects/{project_id}/local-repositories', status_code=201)
async def create_local_repository(project_id: uuid.UUID, body: LocalRepositoryCreate, user: CurrentUser, db: DbSession):
    from app.domains.chat.services.projects import get_owned_project
    from app.domains.coding.local import digest
    await get_owned_project(db, project_id, user.id, user.tenant_id)
    agent = await service.agent_access(db, user, body.agent_slug)
    if not 32 <= len(body.device_key.get_secret_value()) <= 200:
        raise HTTPException(422, 'Invalid desktop device proof.')
    count = await db.scalar(select(func.count()).select_from(PersonalCodingRepository).where(
        PersonalCodingRepository.user_id == user.id, PersonalCodingRepository.tenant_id == user.tenant_id,
        PersonalCodingRepository.enabled.is_(True),
    ))
    if count >= 50:
        raise HTTPException(409, 'You have reached the limit of 50 personal repository connections.')
    row = PersonalCodingRepository(
        id=uuid.uuid4(), tenant_id=user.tenant_id, user_id=user.id, name=body.name,
        config={'provider': 'local', 'repository': body.name, 'default_branch': body.branch,
                'commit': body.commit, 'git_status': body.git_status, 'grant_id': str(body.grant_id), 'device_id': str(body.device_id),
                'device_key_hash': digest(body.device_key.get_secret_value())},
        credentials_encrypted=encrypt_credentials({}),
    )
    db.add(row)
    await db.flush()
    db.add(CodingProjectRepository(tenant_id=user.tenant_id, user_id=user.id, project_id=project_id,
                                  personal_repository_id=row.id, agent_slug=agent.slug))
    await db.commit()
    return service.describe_repository(row, agent)
