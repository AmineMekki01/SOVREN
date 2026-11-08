"""Authoritative owner/tenant/agent checks for every repository operation."""
import asyncio
import base64
import uuid
import re

import httpx
from fastapi import HTTPException
from sqlalchemy import or_, select

from app.core.config import settings
from app.core.errors import CodedHTTPException, ErrorCode
from app.db.session import tenant_scoped_session
from app.domains.coding.git_provider import GitProvider, binding_hash, normalize_git_config
from app.domains.connectors.services.credentials import decrypt_credentials, get_connector_credentials
from app.models import AgentSettings, Connector, Conversation, User, ToolDefinition
from app.models.coding_workspace import CodingOperation, CodingWorkspace, PersonalCodingRepository
from app.domains.coding.paths import execution_request


async def executor(method, path, payload=None):
    if not settings.coding_token:
        message = 'Coding workspaces are not configured. Contact your administrator.'
        raise CodedHTTPException(ErrorCode.CODING_EXECUTOR_UNAVAILABLE, message, public_detail=message, retryable=False)
    try:
        async with httpx.AsyncClient(timeout=150, trust_env=False) as client:
            response = await client.request(method, settings.coding_runner_url + path, json=payload, headers={'X-Coding-Token': settings.coding_token})
        if not response.is_success:
            detail = response.json().get('detail', 'Coding operation failed.')
            if response.status_code >= 500:
                # Runner crash text is private; agent tools still receive it via detail.
                raise CodedHTTPException(ErrorCode.CODING_EXECUTOR_UNAVAILABLE, str(detail))
            raise HTTPException(response.status_code, detail)
        return response.json()
    except httpx.HTTPError as exc:
        raise CodedHTTPException(ErrorCode.CODING_EXECUTOR_UNAVAILABLE, 'Coding executor is unavailable. Existing workspace changes are retained; retry when it is available.') from exc


async def agent_access(db, user, slug):
    from app.domains.agents.services.visibility import agent_visible
    row = await db.scalar(select(AgentSettings).where(AgentSettings.tenant_id == user.tenant_id, AgentSettings.slug == slug).execution_options(populate_existing=True))
    tools = row.tools or [] if row else []
    if row and row.extensions:
        from app.models import AgentExtension
        from app.domains.agents.services.extensions import effective_extensions
        catalogue = {item.slug + '@' + item.version: {'enabled': item.enabled, 'digest': item.digest, 'manifest': item.manifest}
                     for item in (await db.scalars(select(AgentExtension))).all()}
        definitions = {item.slug: {'handler_key': item.handler_key} for item in (await db.scalars(select(ToolDefinition).where(
            ToolDefinition.tenant_id == user.tenant_id, ToolDefinition.is_enabled.is_(True)))).all()}
        tools, _ = effective_extensions(row.extensions, catalogue, definitions, tools)
    if not row or not agent_visible(row, user) or not row.is_published or row.agent_type != 'coding' or 'coding_workspace' not in tools:
        raise HTTPException(403, 'A published Coding Agent with workspace tools is required.')
    tool = await db.scalar(select(ToolDefinition).where(ToolDefinition.tenant_id == user.tenant_id, ToolDefinition.slug == 'coding_workspace').execution_options(populate_existing=True))
    if tool is not None and (not tool.is_enabled or tool.handler_key != 'coding_workspace'):
        raise HTTPException(403, 'Coding workspace tools are disabled.')
    return row


async def connector_access(db, user, agent, connector_id):
    connector = await db.scalar(select(Connector).where(Connector.id == connector_id, Connector.tenant_id == user.tenant_id, Connector.connector_type == 'git').execution_options(populate_existing=True))
    if not connector or connector.slug not in (agent.connected_connectors or []):
        raise HTTPException(403, 'This repository is not assigned to your Coding Agent.')
    try:
        config = normalize_git_config(connector.config)
        if not config['enabled'] or not connector.secret or connector.secret.tenant_id != user.tenant_id or connector.secret.secret_type != 'git':
            raise ValueError('Repository connection is disabled or has no matching credential.')
    except ValueError as exc:
        raise HTTPException(403, str(exc)) from exc
    return connector


async def repository_access(db, user, agent, connector_id=None, personal_repository_id=None):
    if (connector_id is None) == (personal_repository_id is None):
        raise HTTPException(422, 'Choose exactly one repository connection.')
    if personal_repository_id is None:
        return await connector_access(db, user, agent, connector_id)
    # User-owned connections never become tenant connectors or agent-wide grants.
    row = await db.scalar(select(PersonalCodingRepository).where(
        PersonalCodingRepository.id == personal_repository_id,
        PersonalCodingRepository.tenant_id == user.tenant_id,
        PersonalCodingRepository.user_id == user.id,
        PersonalCodingRepository.enabled.is_(True),
    ).execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(404, 'Personal repository connection not found.')
    return row


def repository_credentials(row):
    if isinstance(row, PersonalCodingRepository):
        return decrypt_credentials(row.credentials_encrypted)
    return get_connector_credentials(row)


def describe_repository(row, agent):
    local = row.config.get('provider') == 'local'
    config = row.config if local else normalize_git_config(row.config)
    return {
        'id': str(row.id), 'name': row.name, 'repository': config['repository'],
        'default_branch': config['default_branch'], 'provider': config['provider'],
        'agent_slug': agent.slug, 'agent_name': agent.name,
        'connection_type': 'local' if local else 'personal' if isinstance(row, PersonalCodingRepository) else 'organization',
        **({'git_status': config.get('git_status', 'ready')} if local else {}),
    }


def local_git_metadata(value):
    """Do not invent branch/commit values for folder or unborn-repo mode."""
    status, branch, commit = value.get('git_status', 'ready'), value.get('branch'), value.get('commit')
    if not isinstance(branch, str) or len(branch) > 200 or not isinstance(commit, str):
        return None
    valid = (status == 'none' and not branch and not commit
             or status == 'unborn' and bool(branch.strip()) and not commit
             or status == 'ready' and bool(branch.strip()) and re.fullmatch(r'[a-fA-F0-9]{40,64}', commit))
    return {'git_status': status, 'git_branch': branch, 'git_commit': commit} if valid else None


async def local_git_state(db, workspace):
    """Return the latest observed Git state without reviving stale metadata."""
    if workspace.execution_kind != 'local':
        return {}
    result = CodingOperation.result
    row = (await db.execute(select(result['git_status'].as_string(), result['branch'].as_string(),
                                   result['commit'].as_string(), result['git_metadata_error'].as_string()).where(
        CodingOperation.workspace_id == workspace.id, CodingOperation.tenant_id == workspace.tenant_id,
        or_(result['git_status'].as_string().is_not(None), result['git_metadata_error'].as_string().is_not(None)),
    ).order_by(CodingOperation.created_at.desc()).limit(1))).first()
    if row:
        metadata = local_git_metadata(dict(zip(['git_status', 'branch', 'commit'], row[:3])))
        if metadata and not row[3]:
            return metadata
        return {'git_status': 'unknown', 'git_branch': '', 'git_commit': '',
                'git_metadata_error': 'Git status could not be refreshed. Inspect the folder before using version-control commands.'}
    return {'git_status': 'ready' if workspace.base_commit else 'unborn' if workspace.working_branch else 'none',
            'git_branch': workspace.working_branch, 'git_commit': workspace.base_commit}


async def owned_conversation(db, user, conversation_id):
    row = await db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.tenant_id == user.tenant_id, Conversation.user_id == user.id))
    if row is None:
        raise HTTPException(404, 'Conversation not found.')
    return row


async def workspace_access(db, user, conversation_id, agent_slug=None, *, statuses=('ready',), lock=False):
    await owned_conversation(db, user, conversation_id)
    query = select(CodingWorkspace).where(CodingWorkspace.conversation_id == conversation_id, CodingWorkspace.tenant_id == user.tenant_id, CodingWorkspace.user_id == user.id).execution_options(populate_existing=True)
    workspace = await db.scalar(query.with_for_update() if lock else query)
    if not workspace:
        raise HTTPException(404, 'Start a coding workspace for this conversation first.')
    if agent_slug is not None and agent_slug != workspace.agent_slug:
        raise HTTPException(403, 'This workspace belongs to a different Coding Agent.')
    agent = await agent_access(db, user, workspace.agent_slug)
    connector = await repository_access(db, user, agent, workspace.connector_id, workspace.personal_repository_id)
    if binding_hash(connector) != workspace.binding_hash:
        raise HTTPException(409, 'The repository binding changed. Start a new coding session.')
    if workspace.status not in statuses:
        raise HTTPException(409, f'Workspace is {workspace.status}.')
    return workspace, connector


def describe(workspace):
    return {key: str(value) if isinstance(value, uuid.UUID) else value for key, value in {
        'id': workspace.id, 'conversation_id': workspace.conversation_id, 'agent_slug': workspace.agent_slug,
        'repository': workspace.repository, 'base_branch': workspace.base_branch, 'base_commit': workspace.base_commit,
        'working_branch': workspace.working_branch, 'status': workspace.status, 'review_url': workspace.review_url,
        'execution_kind': workspace.execution_kind,
        'ownership_generation': workspace.ownership_generation,
        'connector_id': workspace.connector_id, 'personal_repository_id': workspace.personal_repository_id,
    }.items()}


async def create_workspace(db, user, conversation_id, agent_slug, connector_id=None, personal_repository_id=None):
    conversation = await owned_conversation(db, user, conversation_id)
    agent = await agent_access(db, user, agent_slug)
    connector = await repository_access(db, user, agent, connector_id, personal_repository_id)
    existing = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.conversation_id == conversation_id))
    if existing:
        if existing.connector_id != connector_id or existing.personal_repository_id != personal_repository_id or existing.agent_slug != agent_slug:
            raise HTTPException(409, 'This session already has a workspace. Create a new session for another repository.')
        if existing.status == 'ready':
            return {**describe(existing), **await local_git_state(db, existing)}
        if existing.status != 'failed':
            raise HTTPException(409, 'This workspace is closed or still preparing. Start a new coding conversation.')
        # Explicit setup retry. Initialization cannot contain model edits, and
        # failed desktop leases are reconciled before the next initialization.
        from sqlalchemy import delete
        await db.execute(delete(CodingOperation).where(CodingOperation.workspace_id == existing.id))
        await db.delete(existing)
        await db.flush()
    local = connector.config.get('provider') == 'local'
    if local:
        await db.scalar(select(PersonalCodingRepository).where(PersonalCodingRepository.id == personal_repository_id).with_for_update())
        owner = await db.scalar(select(CodingWorkspace).where(CodingWorkspace.personal_repository_id == personal_repository_id,
                               CodingWorkspace.execution_kind == 'local', CodingWorkspace.status.in_(['ready', 'provisioning', 'publishing', 'transferring'])))
        if owner:
            raise HTTPException(409, {'code': 'checkout_owned', 'conversation_id': str(owner.conversation_id),
                                      'detail': 'This checkout has an active session. Open it and use Continue in a new chat, or create an isolated worktree.'})
    config = connector.config if local else normalize_git_config(connector.config)
    if local:
        sha, archive = config['commit'], None
    else:
        provider = GitProvider(config, repository_credentials(connector))
        try:
            sha, archive = await provider.snapshot(config['default_branch'])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    workspace = CodingWorkspace(id=uuid.uuid4(), tenant_id=user.tenant_id, user_id=user.id, conversation_id=conversation_id, connector_id=connector_id, personal_repository_id=personal_repository_id, agent_slug=agent_slug, repository=config['repository'], base_branch=config['default_branch'], base_commit=sha, working_branch='', binding_hash=binding_hash(connector), status='provisioning')
    workspace.working_branch = config['default_branch'] if local else f'sovren/{workspace.id.hex[:16]}'
    workspace.execution_kind = 'local' if local else 'server'
    conversation.entry_agent = agent_slug
    db.add(workspace)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise HTTPException(409, 'Workspace creation is already in progress. Refresh this session.')
    try:
        if local:
            from app.domains.coding.local import dispatch
            result = await dispatch(db, workspace, {'operation': 'initialize'})
            if result.get('error'):
                raise HTTPException(422, result['error'])
            if not local_git_metadata(result):
                raise HTTPException(422, 'The desktop did not return verified repository metadata.')
            workspace.base_commit = result['commit']
            workspace.base_branch = workspace.working_branch = result['branch']
        else:
            await executor('PUT', f'/workspaces/{workspace.id}', {'archive': base64.b64encode(archive).decode(), 'branch': workspace.working_branch})
        workspace.status = 'ready'
    except Exception:
        workspace.status = 'failed'
        await db.commit()
        raise
    await db.commit()
    return {**describe(workspace), **await local_git_state(db, workspace)}


async def operate(user_id, tenant_id, conversation_id, agent_slug, body):
    async with tenant_scoped_session() as db:
        user = await db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id, User.is_active.is_(True)))
        if user is None:
            raise HTTPException(403, 'The user is no longer active.')
        workspace, repo = await workspace_access(db, user, conversation_id, agent_slug, lock=True)
        if str(body.get('operation', '')).startswith('browser_') or body.get('operation') == 'server_start':
            if repo.config.get('provider') != 'local':
                return {'error': 'Browser testing and local development servers require Sovren desktop and an enabled local workspace.', 'error_code': 'local_runtime_required', 'executed': False}
        if repo.config.get('provider') == 'local':
            from app.domains.coding.local import dispatch
            result = await dispatch(db, workspace, body)
            if body.get('operation') == 'browser_screenshot' and result.get('image_data'):
                from app.domains.coding.artifacts import ArtifactStorageUnavailable, store_shared_artifact
                try:
                    if not result.get('artifact_shared'):
                        raise ArtifactStorageUnavailable('Screenshot sharing was not enabled for this capture.')
                    artifact, url = await store_shared_artifact(db, user, workspace, result)
                    result = {key: value for key, value in result.items() if key != 'image_data'}
                    result.update(artifact_record_id=str(artifact.id), artifact_url=url)
                except (ArtifactStorageUnavailable, ValueError) as exc:
                    result = {key: value for key, value in result.items() if key != 'image_data'}
                    result['artifact_share_error'] = str(exc)[:1000]
                operation_id = result.get('operation_record_id')
                if operation_id:
                    operation = await db.get(CodingOperation, uuid.UUID(str(operation_id)))
                    if operation is not None:
                        operation.result = {key: value for key, value in result.items() if key != 'image_data'}
                        await db.commit()
            await db.refresh(user)
            if not user.is_active:
                raise HTTPException(403, 'Access was revoked during this operation.')
            await workspace_access(db, user, conversation_id, agent_slug)
            from app.domains.usage.services.token_tracker import record_unpriced_operation
            await record_unpriced_operation(operation='coding_' + body['operation'], provider='desktop', model='local-executor', resource_unit='execution')
            return result
        operation = CodingOperation(tenant_id=tenant_id, workspace_id=workspace.id, operation=body['operation'], detail=(body.get('command') or body.get('path') or body.get('query') or '')[:8000])
        db.add(operation)
        await db.commit()
        try:
            result = await executor('POST', f'/workspaces/{workspace.id}/operations', execution_request(body))
            # Revocation while a command runs prevents returning its contents.
            await db.refresh(user)
            if not user.is_active:
                raise HTTPException(403, 'Access was revoked during this operation.')
            await workspace_access(db, user, conversation_id, agent_slug)
            from app.domains.usage.services.token_tracker import record_unpriced_operation
            await record_unpriced_operation(operation='coding_' + body['operation'], provider='coding_runner', model='coding-runner', resource_unit='execution')
            operation.result = result
            operation.status = 'failed' if result.get('error') or result.get('exit_code', 0) != 0 else 'completed'
            return {**result, 'operation_record_id': str(operation.id)}
        except BaseException as exc:
            operation.status = 'interrupted' if isinstance(exc, asyncio.CancelledError) else 'failed'
            operation.result = {'error': 'Operation did not return a verified result. Inspect the workspace before retrying a command.'}
            raise
        finally:
            await db.commit()


async def read_output(user_id, tenant_id, conversation_id, agent_slug, operation_id, start_line, line_count):
    """Retrieve saved output only; never create new execution/check evidence."""
    async with tenant_scoped_session() as db:
        user = await db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id, User.is_active.is_(True)))
        if user is None:
            raise HTTPException(403, 'User unavailable.')
        workspace, _ = await workspace_access(db, user, conversation_id, agent_slug)
        operation = await db.scalar(select(CodingOperation).where(
            CodingOperation.id == operation_id, CodingOperation.workspace_id == workspace.id, CodingOperation.tenant_id == tenant_id,
        ))
        if operation is None:
            raise HTTPException(404, 'Saved output not found for this workspace.')
        if not 1 <= start_line or not 1 <= line_count <= 200:
            raise ValueError('Use start_line >= 1 and line_count between 1 and 200.')
        lines = str((operation.result or {}).get('stdout', '')).splitlines()
        text = '\n'.join(lines[start_line - 1:start_line - 1 + line_count])
        return {'historical_output': True, 'operation_record_id': str(operation.id), 'created_at': operation.created_at.isoformat(),
                'start_line': start_line, 'total_lines': len(lines), 'content': text[:16000],
                'truncated': len(text) > 16000 or bool((operation.result or {}).get('output_truncated')),
                'note': 'Saved output from an earlier operation. No command or current-code verification was executed.'}


async def operation_status(user_id, tenant_id, conversation_id, agent_slug, operation_id):
    """Owner-visible operation state for reconciling an interrupted relay."""
    async with tenant_scoped_session() as db:
        user = await db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id, User.is_active.is_(True)))
        if user is None:
            raise HTTPException(403, 'User unavailable.')
        workspace, _ = await workspace_access(db, user, conversation_id, agent_slug)
        operation = await db.scalar(select(CodingOperation).where(
            CodingOperation.id == operation_id,
            CodingOperation.workspace_id == workspace.id,
            CodingOperation.tenant_id == tenant_id,
        ))
        if operation is None:
            raise HTTPException(404, 'Operation not found for this workspace.')
        return {
            'operation_record_id': str(operation.id),
            'operation': operation.operation,
            'status': operation.status,
            'result': operation.result or {},
            'executed': operation.status not in {'pending'},
            'historical': True,
        }
